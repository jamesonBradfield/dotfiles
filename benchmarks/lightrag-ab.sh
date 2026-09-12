#!/bin/bash
# LightRAG extraction A/B: Tiel vs gpt-oss-20b vs Nail on the same 2 hard docs.
# Scratch workspace (production index untouched). Metrics: time, failures, warnings, entities/relations.
AB=/home/jamesontb/lightrag-ab
SRC=/home/jamesontb/lightrag-server/inputs/__parsed__
mkdir -p $AB/inputs
cp "$SRC/ParticleProcessMaterial.md" "$SRC/UndoRedo.md" $AB/inputs/ 2>/dev/null
echo "docs: $(ls $AB/inputs | tr '\n' ' ')"

run_candidate() {
  local id="$1" label="$2" timeout_min="$3"
  echo "===== $label ($id)"
  rm -rf $AB/rag_storage
  mkdir -p $AB/rag_storage
  sed -e "s|^PORT=.*|PORT=9622|" -e "s|^LLM_MODEL=.*|LLM_MODEL=$id|" \
      /home/jamesontb/lightrag-server/.env > $AB/.env
  local t0=$(date +%s)
  (cd $AB && /home/jamesontb/.local/bin/lightrag-server --working-dir $AB --input-dir $AB/inputs --port 9622 \
     > /home/jamesontb/benchmarks/ab-$id.log 2>&1) &
  local SRV=$!
  for i in $(seq 1 60); do
    curl -s -m 3 http://127.0.0.1:9622/health >/dev/null 2>&1 && break
    sleep 3
  done
  local track=$(curl -s -m 10 -X POST http://127.0.0.1:9622/documents/scan | python3 -c "import json,sys; print(json.load(sys.stdin).get('track_id',''))" 2>/dev/null)
  echo "  track_id=$track"
  local deadline=$(( $(date +%s) + timeout_min*60 ))
  while [ $(date +%s) -lt $deadline ]; do
    local st=$(curl -s -m 10 "http://127.0.0.1:9622/documents/track_status/$track" 2>/dev/null | python3 -c "import json,sys; print(json.load(sys.stdin).get('status',''))" 2>/dev/null)
    [ "$st" != "processing" ] && { echo "  status=$st"; break; }
    sleep 15
  done
  local dur=$(( ($(date +%s) - t0) / 60 ))
  echo "  duration: ${dur} min"
  curl -s -m 10 http://127.0.0.1:9622/documents/status_counts 2>/dev/null | head -c 300
  echo
  local warn=$(grep -ciE 'warning|truncat|delimiter|failed' /home/jamesontb/benchmarks/ab-$id.log 2>/dev/null)
  echo "  log warning/fail lines: $warn"
  python3 -c "
import json, glob
for f, kind in [('kv_store_full_entities.json','entities'), ('kv_store_full_relations.json','relations')]:
    p = '$AB/rag_storage/' + f
    try:
        d = json.load(open(p)); print('  %s: %d' % (kind, len(d)))
        for k in list(d)[:2]:
            v = d[k]
            desc = (v.get('description') if isinstance(v, dict) else str(v))[:110].replace(chr(10),' ')
            print('     - %s | %s' % (k[:40], desc))
    except Exception as e: print('  %s: n/a (%s)' % (kind, str(e)[:40]))
"
  kill $SRV 2>/dev/null; pkill -f 'working-dir $AB' 2>/dev/null
  sleep 3
  cp -r $AB/rag_storage /home/jamesontb/benchmarks/ab-storage-$label 2>/dev/null
  echo "  (storage copied to benchmarks/ab-storage-$label)"
}

run_candidate "Tiel-Coder-35B-A3B-MTP-IQ3_XXS" "tiel" 45
run_candidate "gpt-oss-20b" "gptoss20b" 45
run_candidate "Nail-Qwen3.6-35B-A3B-UD-Q4_K_XL" "nail" 90
echo "A/B DONE"
