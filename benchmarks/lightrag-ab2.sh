#!/bin/bash
# LightRAG extraction A/B v2: robust status_counts polling.
# Tiel vs gpt-oss-20b vs Nail on the same 2 hard docs. Production index untouched.
AB=/home/jamesontb/lightrag-ab
SRC=/home/jamesontb/lightrag-server/inputs/__parsed__
mkdir -p $AB/inputs
for d in ParticleProcessMaterial.md UndoRedo.md; do
  [ -f "$SRC/$d" ] && cp -n "$SRC/$d" $AB/inputs/
done
echo "docs: $(ls $AB/inputs | tr '\n' ' ')"

counts() { curl -s -m 10 http://127.0.0.1:9622/documents/status_counts 2>/dev/null | python3 -c "
import json,sys
try:
    c=json.load(sys.stdin)['status_counts']
    print('%s %s %s %s %s' % (c['processed'], c['failed'], c['all'], c['processing']+c['analyzing']+c['parsing'], c['pending']))
except Exception: print('ERR ERR ERR ERR ERR')
"; }

run_candidate() {
  local id="$1" label="$2" timeout_min="$3"
  echo "===== $label ($id)"
  rm -rf $AB/rag_storage $AB/inputs/*.md.bak 2>/dev/null
  mkdir -p $AB/rag_storage
  sed -e "s|^PORT=.*|PORT=9622|" -e "s|^LLM_MODEL=.*|LLM_MODEL=$id|" \
      /home/jamesontb/lightrag-server/.env > $AB/.env
  local t0=$(date +%s)
  (cd $AB && /home/jamesontb/.local/bin/lightrag-server --working-dir $AB --input-dir $AB/inputs --port 9622 \
     > /home/jamesontb/benchmarks/ab2-$id.log 2>&1) &
  for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:9622/health >/dev/null 2>&1 && break; sleep 3; done
  curl -s -m 15 -X POST http://127.0.0.1:9622/documents/scan >/dev/null 2>&1
  local deadline=$(( $(date +%s) + timeout_min*60 ))
  while [ $(date +%s) -lt $deadline ]; do
    read -r proc fail all busy pend <<< "$(counts)"
    if [ "$proc" != "ERR" ] && [ "$all" != "0" ] && [ $(( proc + fail )) -ge "$all" ] && [ "$busy" = "0" ] && [ "$pend" = "0" ]; then
      echo "  complete: processed=$proc failed=$fail all=$all"
      break
    fi
    echo "  ... processed=$proc failed=$fail busy=$busy pending=$pend"
    sleep 20
  done
  echo "  duration: $(( ($(date +%s) - t0) / 60 )) min"
  local warn=$(grep -ciE 'warning|truncat|delimiter|extraction fail' /home/jamesontb/benchmarks/ab2-$id.log 2>/dev/null)
  echo "  log warning lines: $warn"
  python3 -c "
import json, os
base='$AB/rag_storage/'
for f, kind in [('kv_store_full_entities.json','entities'), ('kv_store_full_relations.json','relations')]:
    try:
        d=json.load(open(base+f)); print('  %s: %d' % (kind, len(d)))
        for k in list(d)[:3]:
            v=d[k]; desc=(v.get('description') if isinstance(v,dict) else str(v))[:100].replace(chr(10),' ')
            print('     - %s :: %s' % (k[:38], desc))
    except Exception as e: print('  %s: n/a' % kind)
"
  cp -r $AB/rag_storage /home/jamesontb/benchmarks/ab2-storage-$label 2>/dev/null
  python3 -c "
import os, signal
for pid in os.listdir('/proc'):
    if not pid.isdigit(): continue
    try: cmd=open(f'/proc/{pid}/cmdline','rb').read().replace(b'\0',b' ').decode()
    except Exception: continue
    if 'lightrag-server' in cmd and '9622' in cmd and 'python3 -c' not in cmd:
        try: os.kill(int(pid), signal.SIGKILL)
        except Exception: pass
"
  sleep 3
}

run_candidate "Tiel-Coder-35B-A3B-MTP-IQ3_XXS" "tiel" 40
run_candidate "gpt-oss-20b" "gptoss20b" 40
run_candidate "Nail-Qwen3.6-35B-A3B-UD-Q4_K_XL" "nail" 90
echo "A/B v2 DONE"
