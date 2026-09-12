#!/bin/bash
# Point the reindex workspace's LightRAG (9626) at the dual-card round-robin proxy, verify the rig,
# then launch the nvim ingestion in the background. Production (:9621) is left untouched.
set -u
WD=/home/jamesontb/reindex-work
LOG=/home/jamesontb/benchmarks

echo "=== rig health"
for p in 8098 8099 8095; do printf "  :%s " $p; curl -s -m 6 "http://127.0.0.1:$p/health" 2>/dev/null | head -c 60 || printf "DOWN"; echo; done
for c in 1 2; do echo "  card$c VRAM: $(awk '{printf "%.1f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done

echo "=== repointing reindex LightRAG at the proxy (:8095)"
cp -a $WD/.env $WD/.env.rig-bak 2>/dev/null || true
sed -i -e "s|^LLM_BINDING_HOST=.*|LLM_BINDING_HOST=http://127.0.0.1:8095/v1|" \
       -e "s|^LLM_MODEL=.*|LLM_MODEL=dual-card-extract|" \
       -e "s|^MAX_ASYNC=.*|MAX_ASYNC=2|" $WD/.env
grep -E '^(LLM_BINDING_HOST|LLM_MODEL|MAX_ASYNC|PORT)=' $WD/.env | sed 's/^/  /'

for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do kill -TERM "$p" 2>/dev/null; done
sleep 6
for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do kill -KILL "$p" 2>/dev/null; done
( cd $WD && setsid lightrag-server --working-dir $WD --input-dir /home/jamesontb/lightrag-server/inputs/__parsed__ --port 9626 > $LOG/nvim-ingest-server.log 2>&1 & )
for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:9626/health >/dev/null 2>&1 && break; sleep 3; done
curl -s -m 8 http://127.0.0.1:9626/health | python3 -c "
import json,sys; d=json.load(sys.stdin)
c=d.get('configuration',{}); print('  9626 llm:', c.get('llm_binding_host'), '| model:', c.get('llm_model'))" 2>/dev/null || echo "  9626 DOWN"

echo "=== launching nvim ingestion (135 files) in the background"
cd $LOG && nohup setsid python3 nvim-ingest.py >> $LOG/nvim-ingest-run.log 2>&1 &
sleep 20
tail -6 $LOG/nvim-ingest.log 2>/dev/null || echo "  (no log yet)"
