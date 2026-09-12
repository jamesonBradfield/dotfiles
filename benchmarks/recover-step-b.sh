#!/bin/bash
# Step B: resume the 87 failed nvim docs now that embeddings go through the truncating proxy.
set -u
BASE=http://127.0.0.1:9626
LOG=/home/jamesontb/benchmarks

echo "=== preflight ==="
echo "  proxy unit     : $(systemctl --user is-active embed-truncate-proxy)"
echo "  embed health   : $(curl -s -m 5 http://127.0.0.1:8096/health)"
echo "  proxy health   : $(curl -s -m 5 http://127.0.0.1:8097/health)"
echo "  9626 health    : $(curl -s -m 8 $BASE/health | python3 -c 'import json,sys; print(json.load(sys.stdin).get("status"))' 2>/dev/null)"
echo "  9626 embed host: $(grep -E '^EMBEDDING_BINDING_HOST' /home/jamesontb/reindex-work/.env | cut -d= -f2)"
for p in 8095 8098 8099; do printf "  :%s %s\n" $p "$(curl -s -m 4 http://127.0.0.1:$p/health 2>/dev/null | head -c 30)"; done
echo "  counts before  : $(curl -s -m 8 $BASE/documents/status_counts)"

echo
echo "=== reprocess_failed (failed docs get one retry each) ==="
curl -s -m 180 -X POST $BASE/documents/reprocess_failed -H 'Content-Type: application/json' -d '{}' | head -c 200; echo
sleep 40
curl -s -m 10 $BASE/documents/pipeline_status | python3 -c "
import json,sys; d=json.load(sys.stdin)
print('  busy:', d.get('busy'), '| job:', d.get('job_name'), '| cur_batch:', d.get('cur_batch'), '/', d.get('batchs'))
print('  latest:', str(d.get('latest_message'))[:110])"
echo "  counts after   : $(curl -s -m 8 $BASE/documents/status_counts)"

echo
echo "=== monitor (chunk-aware, watches both server logs) ==="
pgrep -f '[n]vim-resume-monitor.py' >/dev/null && { for p in $(pgrep -f '[n]vim-resume-monitor.py'); do kill -TERM $p; done; sleep 2; }
cd $LOG && nohup setsid python3 nvim-resume-monitor.py >> nvim-resume-monitor-run.log 2>&1 &
sleep 8
tail -2 $LOG/nvim-resume-monitor.log

echo
echo "=== is the pipeline actually extracting? (30s later) ==="
sleep 30
for p in 8098 8099; do echo -n "  :$p "; grep -aE 'tg_3s' $LOG/nvim-rig-$p.log | tail -1 | grep -oE 'tg_3s = *[0-9.]+'; done
for c in 1 2; do echo "  card$c busy: $(cat /sys/class/drm/card$c/device/gpu_busy_percent)%"; done
echo "  truncations logged so far: $(grep -ac TRUNCATED $LOG/embed-truncate.log 2>/dev/null || echo 0)"
