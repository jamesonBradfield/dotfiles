#!/bin/bash
# LightRAG extraction leg runner — ONE candidate per invocation, self-contained + detached.
# usage: lr-leg.sh <label> <llm_model_id> <model_path> <devargs> <timeout_min> [extra_llm_args]
LABEL=$1; ID=$2; MODEL=$3; DEVARGS=$4; TMO=$5; EXTRA=$6
SRC=/home/jamesontb/lightrag-server/inputs/__parsed__
RES=/home/jamesontb/benchmarks
AB=/home/jamesontb/lr-legs/$LABEL
PORT=9625; LLMPORT=8098
rm -rf $AB
mkdir -p $AB/inputs $RES
for d in ParticleProcessMaterial.md UndoRedo.md; do
  [ -f "$SRC/$d" ] && cp "$SRC/$d" $AB/inputs/
done

restore_swap() { systemctl --user start llama-swap >/dev/null 2>&1; }
trap restore_swap EXIT

systemctl --user stop llama-swap >/dev/null 2>&1
echo "[$LABEL] llama-swap stopped; starting dedicated LLM"
setsid llama-server --port $LLMPORT --model "$MODEL" --flash-attn on --n-gpu-layers 99 \
  --ctx-size 32768 --parallel 2 --no-webui $DEVARGS --jinja --n-predict 4096 $EXTRA \
  > $RES/leg-$LABEL-llm.log 2>&1 &
LLMPID=$!
for i in $(seq 1 90); do
  grep -q 'model loaded' $RES/leg-$LABEL-llm.log 2>/dev/null && break
  grep -qiE 'failed to load|error loading' $RES/leg-$LABEL-llm.log 2>/dev/null && { echo "[$LABEL] LLM LOAD FAILED"; exit 1; }
  sleep 5
done
echo "[$LABEL] dedicated LLM up"

# dedicated EMBED server on the other card (llama-swap is stopped during legs, so embeddings need their own)
EMBPORT=8096
setsid llama-server --port $EMBPORT --model /home/jamesontb/models/nomic-embed-text-v1.5-q8_0.gguf \
  --embeddings --pooling mean --n-gpu-layers 99 --batch-size 4096 --ubatch-size 4096 -dev Vulkan0 \
  > $RES/leg-$LABEL-embed.log 2>&1 &
EMBPID=$!
for i in $(seq 1 30); do
  grep -q 'model loaded' $RES/leg-$LABEL-embed.log 2>/dev/null && break
  sleep 2
done
echo "[$LABEL] dedicated embed server up on :$EMBPORT"

sed -e "s|^PORT=.*|PORT=$PORT|" -e "s|^LLM_MODEL=.*|LLM_MODEL=$ID|" \
    -e "s|^LLM_BINDING_HOST=.*|LLM_BINDING_HOST=http://127.0.0.1:$LLMPORT/v1|" \
    -e "s|^EMBEDDING_BINDING_HOST=.*|EMBEDDING_BINDING_HOST=http://127.0.0.1:8096/v1|" \
    /home/jamesontb/lightrag-server/.env > $AB/.env
echo "LLM_TIMEOUT=1800" >> $AB/.env
# IMPORTANT: cwd must be the working dir — LightRAG stores relative file_path and resolves it against cwd
(cd $AB && setsid /home/jamesontb/.local/bin/lightrag-server --working-dir $AB --input-dir $AB/inputs --port $PORT \
  > $RES/leg-$LABEL.log 2>&1) &
for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:$PORT/health >/dev/null 2>&1 && break; sleep 3; done
curl -s -m 20 -X POST http://127.0.0.1:$PORT/documents/scan >/dev/null 2>&1
T0=$(date +%s); DONE=0
while [ $(( $(date +%s) - T0 )) -lt $(( TMO * 60 )) ]; do
  read -r proc fail all busy pend <<< "$(curl -s -m 10 http://127.0.0.1:$PORT/documents/status_counts 2>/dev/null | python3 -c "
import json,sys
try:
    c=json.load(sys.stdin)['status_counts']
    print('%s %s %s %s %s' % (c['processed'], c['failed'], c['all'], c['processing']+c['analyzing']+c['parsing'], c['pending']))
except Exception: print('ERR ERR ERR ERR ERR')")"
  if [ "$proc" != "ERR" ] && [ "$all" != "0" ] && [ $(( proc + fail )) -ge "$all" ] && [ "$busy" = "0" ] && [ "$pend" = "0" ]; then
    echo "[$LABEL] COMPLETE processed=$proc failed=$fail of $all"; DONE=1; break
  fi
  echo "[$LABEL] ... processed=$proc failed=$fail busy=$busy pending=$pend"
  sleep 30
done
[ "$DONE" = "0" ] && echo "[$LABEL] TIMEOUT"
sleep 15
echo "[$LABEL] duration $(( ($(date +%s) - T0) / 60 )) min"
python3 - "$AB" "$RES" "$LABEL" <<'PY'
import json, sys, xml.etree.ElementTree as ET, shutil, os
b, res, label = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    ds=json.load(open(b+'/kv_store_doc_status.json'))
    for k,v in ds.items(): print('  doc %s: %s chunks=%s' % (k[:16], v.get('status'), v.get('chunks_count','-')))
except Exception: print('  doc_status n/a')
try:
    ns={'g':'http://graphml.graphdrawing.org/xmlns'}
    r=ET.parse(b+'/graph_chunk_entity_relation.graphml').getroot()
    print('  GRAPH: %d nodes / %d edges' % (len(r.findall('.//g:node',ns)), len(r.findall('.//g:edge',ns))))
except Exception: print('  graph n/a')
out=os.path.join(res,'leg-storage-'+label); os.makedirs(out, exist_ok=True)
for f in ('kv_store_doc_status.json','graph_chunk_entity_relation.graphml','kv_store_full_entities.json','kv_store_full_relations.json'):
    if os.path.exists(b+'/'+f): shutil.copy(b+'/'+f, out)
PY
grep -oE 'TimeoutError[^\n]{0,60}' $RES/leg-$LABEL.log 2>/dev/null | tail -2
echo "[$LABEL] DONE"
# kill children
for p in $(pgrep -f "lightrag-server --working-dir $AB" 2>/dev/null) $(pgrep -f "llama-server --port $LLMPORT" 2>/dev/null) $(pgrep -f "llama-server --port $EMBPORT" 2>/dev/null); do kill -TERM $p 2>/dev/null; done
sleep 3
for p in $(pgrep -f "lightrag-server --working-dir $AB" 2>/dev/null) $(pgrep -f "llama-server --port $LLMPORT" 2>/dev/null) $(pgrep -f "llama-server --port $EMBPORT" 2>/dev/null); do kill -9 $p 2>/dev/null; done
