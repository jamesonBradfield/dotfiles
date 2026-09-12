#!/bin/bash
# RESUME the interrupted nvim ingestion (135 docs) in the reindex workspace.
# Nothing here touches production: the workspace is a copy, and promotion is a separate step.
#   1. embed server :8096  (dedicated nomic-embed, MI25 / Vulkan1 — the .env points here)
#   2. dual-card extractor rig + round-robin proxy (:8098/:8099/:8095) via nvim-rig-up.sh
#   3. reindex LightRAG :9626 pointed at the proxy
#   4. POST /documents/reprocess_failed -> re-queues the interrupted docs
#   5. start the monitor to completion
# Run: bash /home/jamesontb/benchmarks/nvim-resume.sh
set -u
LOG=/home/jamesontb/benchmarks
WD=/home/jamesontb/reindex-work
EMB=/home/jamesontb/models/nomic-embed-text-v1.5-q8_0.gguf
EMBPORT=8096

echo "=== preflight"
for f in "$EMB" /home/jamesontb/Downloads/Qwen3-30B-A3B-Instruct-2507-UD-IQ2_XXS.gguf \
         /mnt/nvme/models/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-IQ2_M.gguf; do
  [ -f "$f" ] || { echo "  MISSING $f"; exit 1; }
done
echo "  models present"
res=$(pgrep -x llama-server | wc -l)
echo "  resident llama-server: $res (must be 0 - spill hazard)"
for c in 1 2; do echo "  card$c VRAM: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done
python3 - <<'PY'
import json, collections
d = json.load(open('/home/jamesontb/reindex-work/kv_store_doc_status.json'))
print('  doc states:', dict(collections.Counter(v.get('status') for v in d.values())))
PY

echo "=== 1. embed server :$EMBPORT (nomic-embed, Vulkan1/MI25)"
for p in $(pgrep -f "llama-server --port $EMBPORT"); do kill -TERM "$p" 2>/dev/null; done
sleep 2
setsid llama-server --port $EMBPORT --model "$EMB" --embeddings --pooling mean \
  --n-gpu-layers 99 --batch-size 4096 --ubatch-size 4096 -dev Vulkan1 --no-webui \
  > "$LOG/nvim-resume-embed.log" 2>&1 &
for i in $(seq 1 60); do curl -s -m 2 "http://127.0.0.1:$EMBPORT/health" >/dev/null 2>&1 && break; sleep 2; done
printf "  embed health: %s\n" "$(curl -s -m 5 http://127.0.0.1:$EMBPORT/health || echo DOWN)"
for c in 1 2; do echo "  card$c VRAM now: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done

echo "=== 2. dual-card extractor rig + proxy"
bash "$LOG/nvim-rig-up.sh" 2>&1 | tail -12

echo "=== 3. reindex LightRAG :9626 (cwd = workspace: relative file_path resolution)"
cp -a $WD/.env $WD/.env.resume-bak 2>/dev/null || true
for p in $(pgrep -f "lightrag-server --working-dir $WD"); do kill -TERM "$p" 2>/dev/null; done
sleep 5
for p in $(pgrep -f "lightrag-server --working-dir $WD"); do kill -KILL "$p" 2>/dev/null; done
( cd "$WD" && setsid lightrag-server --working-dir "$WD" \
    --input-dir /home/jamesontb/lightrag-server/inputs/__parsed__ --port 9626 \
    > "$LOG/nvim-resume-server.log" 2>&1 & )
for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:9626/health >/dev/null 2>&1 && break; sleep 3; done
curl -s -m 8 http://127.0.0.1:9626/health | python3 -c "
import json,sys
d=json.load(sys.stdin); c=d.get('configuration',{})
print('  9626 llm:', c.get('llm_binding_host'), '| model:', c.get('llm_model'))" 2>/dev/null || echo "  9626 DOWN"

echo "=== 4. reprocess_failed (re-queue the interrupted docs)"
curl -s -m 120 -X POST http://127.0.0.1:9626/documents/reprocess_failed \
  -H 'Content-Type: application/json' -d '{}' | head -c 300; echo
sleep 30
curl -s -m 10 http://127.0.0.1:9626/documents/pipeline_status | python3 -c "
import json,sys; d=json.load(sys.stdin)
print('  busy:', d.get('busy'), '| job:', d.get('job_name'), '|', str(d.get('latest_message'))[:100])"
curl -s -m 10 http://127.0.0.1:9626/documents/status_counts; echo

echo "=== 5. monitor"
cd $LOG && nohup setsid python3 nvim-resume-monitor.py >> $LOG/nvim-resume-monitor-run.log 2>&1 &
sleep 5
tail -3 $LOG/nvim-resume-monitor.log 2>/dev/null || echo "  (monitor starting)"
echo "=== RESUME LAUNCHED"
