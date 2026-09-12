#!/bin/bash
# LightRAG extraction A/B v4 — DEDICATED llama-server per candidate (bypasses llama-swap entirely,
# so no model eviction can cause 480s worker timeouts). Isolated LightRAG working dirs.
AB=/home/jamesontb/lr-ab4
SRC=/home/jamesontb/lightrag-server/inputs/__parsed__
RES=/home/jamesontb/benchmarks
PORT=9624
LLMPORT=8099
rm -rf $AB; mkdir -p $AB

run_candidate() {
  local id="$1" label="$2" timeout_min="$3" model="$4" devargs="$5"
  local dir=$AB/$label
  mkdir -p $dir/inputs
  echo "===== $label ($id)"
  for d in ParticleProcessMaterial.md UndoRedo.md; do
    [ -f "$SRC/$d" ] && cp "$SRC/$d" $dir/inputs/
  done
  # dedicated llama-server (NOT via llama-swap). --n-predict caps runaway generations:
  # LightRAG's OpenAI binding sets no max_tokens, so Tiel occasionally generates unbounded.
  setsid llama-server --port $LLMPORT --model "$model" --flash-attn on --n-gpu-layers 99 \
    --ctx-size 32768 --parallel 2 --no-webui $devargs --jinja --n-predict 4096 > $RES/lr4-$label-llm.log 2>&1 &
  local LLMPID=$!
  for i in $(seq 1 80); do
    grep -q 'model loaded' $RES/lr4-$label-llm.log 2>/dev/null && break
    grep -qiE 'failed to load|error' $RES/lr4-$label-llm.log 2>/dev/null && break
    sleep 5
  done
  if ! grep -q 'model loaded' $RES/lr4-$label-llm.log 2>/dev/null; then
    echo "  LLM FAILED TO LOAD"; tail -2 $RES/lr4-$label-llm.log; kill -9 $LLMPID 2>/dev/null; return
  fi
  echo "  dedicated llama-server up on :$LLMPORT"
  # LightRAG pointed at the dedicated server
  sed -e "s|^PORT=.*|PORT=$PORT|" -e "s|^LLM_MODEL=.*|LLM_MODEL=$id|" \
      -e "s|^LLM_BINDING_HOST=.*|LLM_BINDING_HOST=http://127.0.0.1:$LLMPORT/v1|" \
      -e "s|^LLM_TIMEOUT=.*||" /home/jamesontb/lightrag-server/.env > $dir/.env
  echo "LLM_TIMEOUT=1800" >> $dir/.env
  local t0=$(date +%s)
  (cd $dir && setsid /home/jamesontb/.local/bin/lightrag-server --working-dir $dir \
      --input-dir $dir/inputs --port $PORT > $RES/lr4-$label.log 2>&1) &
  local LR=$!
  for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:$PORT/health >/dev/null 2>&1 && break; sleep 3; done
  curl -s -m 20 -X POST http://127.0.0.1:$PORT/documents/scan >/dev/null 2>&1
  local deadline=$(( $(date +%s) + timeout_min*60 )) done_ok=0
  while [ $(date +%s) -lt $deadline ]; do
    read -r proc fail all busy pend <<< "$(curl -s -m 10 http://127.0.0.1:$PORT/documents/status_counts 2>/dev/null | python3 -c "
import json,sys
try:
    c=json.load(sys.stdin)['status_counts']
    print('%s %s %s %s %s' % (c['processed'], c['failed'], c['all'], c['processing']+c['analyzing']+c['parsing'], c['pending']))
except Exception: print('ERR ERR ERR ERR ERR')")"
    if [ "$proc" != "ERR" ] && [ "$all" != "0" ] && [ $(( proc + fail )) -ge "$all" ] && [ "$busy" = "0" ] && [ "$pend" = "0" ]; then
      echo "  COMPLETE: processed=$proc failed=$fail of $all"; done_ok=1; break
    fi
    echo "  ... processed=$proc failed=$fail busy=$busy pending=$pend"
    sleep 30
  done
  [ "$done_ok" = "0" ] && echo "  TIMEOUT"
  sleep 20
  echo "  duration: $(( ($(date +%s) - t0) / 60 )) min"
  python3 -c "
import json, xml.etree.ElementTree as ET
b='$dir/'
try:
    ds=json.load(open(b+'kv_store_doc_status.json'))
    for k,v in ds.items(): print('  doc %s: %s chunks=%s' % (k[:16], v.get('status'), v.get('chunks_count','-')))
except Exception: print('  doc_status n/a')
try:
    ns={'g':'http://graphml.graphdrawing.org/xmlns'}
    r=ET.parse(b+'graph_chunk_entity_relation.graphml').getroot()
    print('  GRAPH: %d nodes / %d edges' % (len(r.findall('.//g:node',ns)), len(r.findall('.//g:edge',ns))))
except Exception as e: print('  graph: n/a', str(e)[:50])
"
  echo "  extract failures in log: $(grep -c 'Failed to extract' $RES/lr4-$label.log 2>/dev/null)"
  grep -oE 'TimeoutError.*' $RES/lr4-$label.log 2>/dev/null | tail -2
  mkdir -p $RES/lr4-storage-$label
  cp $dir/kv_store_doc_status.json $dir/graph_chunk_entity_relation.graphml $dir/kv_store_full_entities.json \
     $dir/kv_store_full_relations.json $RES/lr4-storage-$label/ 2>/dev/null
  # real kills, by PID (no self-matching patterns)
  LRPG=$(ps -o pgid= -p $LR 2>/dev/null | tr -d ' ')
  [ -n "$LRPG" ] && [ "$LRPG" != "$(ps -o pgid= -p $$ | tr -d ' ')" ] && kill -TERM -$LRPG 2>/dev/null
  kill -TERM $LLMPID 2>/dev/null; sleep 3
  kill -9 $LRPG $LLMPID 2>/dev/null
  pkill -9 -f "port $LLMPORT" 2>/dev/null
  sleep 3
}

run_candidate "Tiel-Coder-35B-A3B-MTP-IQ3_XXS" "tiel" 45 "/mnt/nvme/models/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf" "-dev Vulkan1 -ctk q8_0 -ctv q8_0"
run_candidate "gpt-oss-20b" "gptoss20b" 45 "/mnt/newvolume/models/gpt-oss-20b-Q4_K_M.gguf" "-dev Vulkan1 -ctk q8_0 -ctv q8_0"
run_candidate "Nail-Qwen3.6-35B-A3B-UD-Q4_K_XL" "nail" 90 "/mnt/newvolume/models/Nail-Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf" "-dev Vulkan0,Vulkan1 -sm layer -ctk q8_0 -ctv q8_0"
echo "A/B v4 DONE"
