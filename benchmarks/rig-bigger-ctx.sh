#!/bin/bash
# Give the extractors a 16K window per request instead of 8K, at ZERO VRAM cost.
#   llama.cpp allocates KV for the TOTAL --ctx-size and splits it across --parallel slots,
#   so 16384/2 = 8192 per request; 16384/1 = 16384 per request, same KV footprint.
#   The pipeline sends ~1 request per card (MAX_ASYNC=2 round-robined), so parallel 2 bought nothing.
# Costs one rig restart (~4 min): in-flight docs fail and are re-queued with reprocess_failed.
set -u
LOG=/home/jamesontb/benchmarks
BASE=http://127.0.0.1:9626

echo "=== 1. patch the rig script to parallel 1 (total ctx unchanged) ==="
cp -a $LOG/nvim-rig-up.sh $LOG/nvim-rig-up.sh.before-16k
sed -i 's|--ctx-size 16384 --parallel 2|--ctx-size 16384 --parallel 1|g' $LOG/nvim-rig-up.sh
grep -nE 'ctx-size|parallel' $LOG/nvim-rig-up.sh | sed 's/^/  /'

echo
echo "=== 2. how much did the 8K window actually truncate? (warnings per doc so far) ==="
python3 - <<'PY'
import re, collections
for log, label in (('/home/jamesontb/benchmarks/nvim-resume-server.log', 'run 1 (8K slots)'),
                   ('/home/jamesontb/benchmarks/nvim-rig-8098.log', None),
                   ('/home/jamesontb/benchmarks/nvim-rig-8099.log', None)):
    if not label:
        continue
    t = open(log, errors='ignore').read()
    tr = re.findall(r'Token-limit truncation during initial entity extraction for chunk \S+ in (\S+)', t)
    c = collections.Counter(tr)
    print(f'  {label}: {len(tr)} truncation warnings across {len(c)} docs')
    for doc, n in c.most_common(6):
        print(f'    {n:3}x {doc}')
PY

echo
echo "=== 3. restart the rig (16K per request) ==="
bash $LOG/nvim-rig-up.sh 2>&1 | tail -10

echo
echo "=== 4. verify the new window ==="
for p in 8098 8099; do
  curl -s -m 5 http://127.0.0.1:$p/props 2>/dev/null | python3 -c "
import json,sys
d=json.load(sys.stdin)
print('  :$p slots:', d.get('total_slots'), '| n_ctx per request:', d.get('default_generation_settings',{}).get('n_ctx'))"
done
for c in 1 2; do echo "  card$c VRAM: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done

echo
echo "=== 5. re-queue whatever the restart failed, and resume ==="
curl -s -m 180 -X POST $BASE/documents/reprocess_failed -H 'Content-Type: application/json' -d '{}' | head -c 120; echo
sleep 30
curl -s -m 10 $BASE/documents/pipeline_status | python3 -c "
import json,sys; d=json.load(sys.stdin)
print('  busy:', d.get('busy'), '| job:', d.get('job_name'), '| cur_batch:', d.get('cur_batch'), '/', d.get('batchs'))"
curl -s -m 10 $BASE/documents/status_counts; echo

echo
echo "=== 6. monitor ==="
for p in $(pgrep -f '[n]vim-resume-monitor.py'); do kill -TERM $p; done; sleep 2
cd $LOG && nohup setsid python3 nvim-resume-monitor.py >> nvim-resume-monitor-run.log 2>&1 &
sleep 8
tail -1 $LOG/nvim-resume-monitor.log
