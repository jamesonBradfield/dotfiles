#!/bin/bash
# LightRAG extraction A/B v3 — isolated working dir per candidate (storage lives in the working dir root).
AB=/home/jamesontb/lr-ab
SRC=/home/jamesontb/lightrag-server/inputs/__parsed__
RES=/home/jamesontb/benchmarks
PORT=9623
rm -rf $AB; mkdir -p $AB

run_candidate() {
  local id="$1" label="$2" timeout_min="$3"
  local dir=$AB/$label
  mkdir -p $dir/inputs
  echo "===== $label ($id)"
  for d in ParticleProcessMaterial.md UndoRedo.md; do
    [ -f "$SRC/$d" ] && cp "$SRC/$d" $dir/inputs/
  done
  sed -e "s|^PORT=.*|PORT=$PORT|" -e "s|^LLM_MODEL=.*|LLM_MODEL=$id|" \
      /home/jamesontb/lightrag-server/.env > $dir/.env
  local t0=$(date +%s)
  (cd $dir && setsid /home/jamesontb/.local/bin/lightrag-server --working-dir $dir \
      --input-dir $dir/inputs --port $PORT > $RES/lr3-$label.log 2>&1) &
  local SRV=$!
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
      echo "  COMPLETE: processed=$proc failed=$fail of $all"
      done_ok=1; break
    fi
    echo "  ... processed=$proc failed=$fail busy=$busy pending=$pend"
    sleep 30
  done
  [ "$done_ok" = "0" ] && echo "  TIMEOUT after ${timeout_min} min"
  sleep 20   # let merge writes flush
  echo "  duration: $(( ($(date +%s) - t0) / 60 )) min"
  echo "  log warnings/failures: $(grep -ciE 'warning|truncat|delimiter|recovery anchor|failed' $RES/lr3-$label.log)"
  python3 -c "
import json
b='$dir/'
try:
    ds=json.load(open(b+'kv_store_doc_status.json'))
    for k,v in ds.items(): print('  doc %s: %s chunks=%s' % (k[:16], v.get('status'), v.get('chunks_count','-')))
except Exception as e: print('  doc_status: n/a')
for f,kind in [('kv_store_full_entities.json','ENTITIES'),('kv_store_full_relations.json','RELATIONS')]:
    try:
        d=json.load(open(b+f))
        # anchor rows are per-doc; real ones have name+description
        real={k:v for k,v in d.items() if isinstance(v,dict) and v.get('description')}
        print('  %s: %d (anchor rows %d)' % (kind, len(real), len(d)-len(real)))
        for k in list(real)[:3]:
            print('     -',k[:32],'::',str(real[k].get('description'))[:90].replace(chr(10),' '))
    except Exception as e: print('  %s: n/a' % kind)
"
  mkdir -p $RES/lr3-storage-$label
  cp $dir/kv_store_full_entities.json $dir/kv_store_full_relations.json $dir/kv_store_doc_status.json \
     $dir/graph_chunk_entity_relation.graphml $RES/lr3-storage-$label/ 2>/dev/null
  # kill the whole process group
  pkill -TERM -g $(ps -o pgid= -p $SRV 2>/dev/null | tr -d ' ') 2>/dev/null
  sleep 4
  python3 - <<'EOF'
import os, signal
for pid in os.listdir('/proc'):
    if not pid.isdigit(): continue
    try: cmd=open(f'/proc/{pid}/cmdline','rb').read().replace(b'\0',b' ').decode()
    except Exception: continue
    if 'lightrag-server' in cmd and '9623' in cmd:
        try: os.kill(int(pid), signal.SIGKILL)
        except Exception: pass
EOF
  sleep 3
}

run_candidate "Tiel-Coder-35B-A3B-MTP-IQ3_XXS" "tiel" 45
run_candidate "gpt-oss-20b" "gptoss20b" 45
run_candidate "Nail-Qwen3.6-35B-A3B-UD-Q4_K_XL" "nail" 90
echo "A/B v3 DONE"
