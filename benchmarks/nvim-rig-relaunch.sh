#!/bin/bash
# Bring the dual-card extraction rig + the reindex ingest back up after the 08:07 OOM
# cascade - durably this time.
#
# Why this exists: on 2026-09-12 08:07 the kernel OOM killer fired, and because every rig
# process was a child of the wezterm app scope, systemd's OOMPolicy=stop took the WHOLE
# scope down with it - lanes, proxy, embed, LightRAG :9626, watchers. Everything below
# runs in transient user units instead, each with its own cgroup:
#
#   systemctl --user status nvim-rig      # embed + both lanes + round-robin proxy
#   systemctl --user status nvim-ingest   # LightRAG :9626 (the reindex workspace)
#   systemctl --user status nvim-watch    # chunk-progress watchdog
#   systemctl --user stop nvim-rig nvim-ingest nvim-watch
#   journalctl --user -u nvim-ingest -f   # live server log
#
# MemoryMax is set on each unit, so a runaway process gets killed INSIDE that unit and
# cannot take the desktop (or another unit) with it.
#
# Production (:9621) is not touched by anything here.
# Run: bash /home/jamesontb/benchmarks/nvim-rig-relaunch.sh

set -u
LOG=/home/jamesontb/benchmarks
WD=/home/jamesontb/reindex-work
IN=/home/jamesontb/lightrag-server/inputs/__parsed__
LR=/home/jamesontb/.local/bin/lightrag-server

say() { printf '%s\n' "$*"; }

say "=================================================================="
say "=== nvim extraction rig + reindex ingest   $(date '+%F %T')"
say "=================================================================="

# ---------------------------------------------------------------- preflight
say "--- preflight"
avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)
say "  MemAvailable : ${avail} GiB"
if [ "$avail" -lt 6 ]; then
  say "  REFUSING: under 6 GiB available. Close firefox/other heavy apps first -"
  say "  the 08:07 crash was a global OOM, and the rig needs ~2-3 GiB of host RAM on top."
  exit 1
fi
df -h / | tail -1 | sed 's/^/  /'
[ -f "$LOG/nvim-lanes-start.sh" ] || { say "  MISSING $LOG/nvim-lanes-start.sh"; exit 1; }
[ -f "$LOG/llm-roundrobin-proxy.py" ] || { say "  MISSING $LOG/llm-roundrobin-proxy.py"; exit 1; }
command -v systemd-run >/dev/null || { say "  MISSING systemd-run"; exit 1; }
[ -x "$LR" ] || { say "  MISSING $LR"; exit 1; }

say "  doc states (the workspace as LightRAG last persisted it):"
python3 - <<'PY'
import json, collections
d = json.load(open('/home/jamesontb/reindex-work/kv_store_doc_status.json'))
print('   ', dict(collections.Counter(v.get('status') for v in d.values())), f'total {len(d)}')
PY
for c in 1 2; do
  say "  card$c VRAM   : $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"
done
say "  old procs    : $(pgrep -c llama-server 2>/dev/null || echo 0) llama-server, $(pgrep -cf 'lightrag-server .*9626' 2>/dev/null || echo 0) reindex LightRAG"

# ---------------------------------------------------------------- units
for u in nvim-rig nvim-ingest nvim-watch; do
  systemctl --user stop "$u" >/dev/null 2>&1
  systemctl --user reset-failed "$u" >/dev/null 2>&1
done

say
say "--- unit 1/3: nvim-rig (embed + lanes + proxy, MemoryMax 10G)"
say "    knobs: PARALLEL_B=${PARALLEL_B:-1} (V320 slots; 2 = overlap prefill/decode, VRAM has room)"
say "           THINK_A=${THINK_A:-off} (lane A was the thinking-looking one: 3000-5000 token answers)"
systemd-run --user --unit=nvim-rig --collect --service-type=simple \
  -p MemoryMax=10G -p MemoryHigh=8G -p OOMPolicy=continue \
  -p Environment=PATH=/usr/local/bin:/usr/bin:/home/jamesontb/.local/bin:/bin \
  -p Environment=PARALLEL_B="${PARALLEL_B:-1}" THINK_A="${THINK_A:-off}" \
  /bin/bash -c "bash $LOG/nvim-lanes-start.sh; exec sleep infinity" 2>&1 | sed 's/^/  /'

say "  waiting for the lanes to answer health (models load from disk)..."
for i in $(seq 1 100); do
  ok=0
  for p in 8095 8096 8098 8099; do curl -s -m 2 "http://127.0.0.1:$p/health" >/dev/null 2>&1 && ok=$((ok+1)); done
  [ "$ok" -eq 4 ] && break
  sleep 6
done
for p in 8095 8096 8098 8099; do
  printf "    %-5s %s\n" "$p" "$(curl -s -m 5 http://127.0.0.1:$p/health 2>/dev/null || echo DOWN)"
done
for c in 1 2; do
  say "    card$c VRAM $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"
done

say
say "--- unit 2/3: nvim-ingest (LightRAG :9626, MemoryMax 8G)"
: > "$LOG/nvim-resume-server.log"
systemd-run --user --unit=nvim-ingest --collect --service-type=simple \
  -p WorkingDirectory="$WD" -p MemoryMax=8G -p OOMPolicy=continue \
  -p Environment=PATH=/home/jamesontb/.local/bin:/usr/local/bin:/usr/bin:/bin \
  -p StandardOutput=append:"$LOG/nvim-resume-server.log" \
  -p StandardError=append:"$LOG/nvim-resume-server.log" \
  /bin/bash -c "exec $LR --working-dir $WD --input-dir $IN --port 9626" 2>&1 | sed 's/^/  /'

for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:9626/health >/dev/null 2>&1 && break; sleep 4; done
curl -s -m 10 http://127.0.0.1:9626/health 2>/dev/null | python3 -c "
import json,sys
c=json.load(sys.stdin).get('configuration',{})
print('    9626 up | llm ->', c.get('llm_binding_host'), '| model:', c.get('llm_model'))
print('    max_async:', c.get('max_async'), '| max_parallel_insert:', c.get('max_parallel_insert'))
" 2>/dev/null || say "    9626 DOWN - journalctl --user -u nvim-ingest -n 40"

say
say "--- re-queue the interrupted docs (LightRAG persists per document)"
curl -s -m 180 -X POST http://127.0.0.1:9626/documents/reprocess_failed \
  -H 'Content-Type: application/json' -d '{}' | head -c 200; say
sleep 20
curl -s -m 15 http://127.0.0.1:9626/documents/pipeline_status 2>/dev/null | python3 -c "
import json,sys
d=json.load(sys.stdin)
print('    busy:', d.get('busy'), '| job:', d.get('job_name'), '|', str(d.get('latest_message'))[:90])
" 2>/dev/null || true
curl -s -m 15 http://127.0.0.1:9626/documents/status_counts 2>/dev/null; say

say
say "--- unit 3/3: nvim-watch (chunk-progress watchdog, 20 min freeze alarm)"
systemd-run --user --unit=nvim-watch --collect --service-type=simple \
  -p WorkingDirectory="$LOG" -p MemoryMax=1G -p OOMPolicy=continue \
  -p StandardOutput=append:"$LOG/reindex-watch.log" \
  -p StandardError=append:"$LOG/reindex-watch.log" \
  /bin/bash -c "exec python3 $LOG/reindex-watch.py 20" 2>&1 | sed 's/^/  /'
sleep 65
tail -2 "$LOG/reindex-watch.log" 2>/dev/null | sed 's/^/    /'

say
say "=================================================================="
say "  rig     : systemctl --user status nvim-rig"
say "  ingest  : systemctl --user status nvim-ingest  (journalctl --user -u nvim-ingest -f)"
say "  watch   : tail -f $LOG/reindex-watch.log"
say "  STOP ALL: systemctl --user stop nvim-rig nvim-ingest nvim-watch"
say "  production :9621 was not touched by this script."
say "=================================================================="
