#!/usr/bin/env bash
# stop-ingest.sh - cleanly stop the nvim-corpus reindex ingest, keep production intact.
#
#   bash ~/benchmarks/stop-ingest.sh              # stop ingest, leave LLM lanes up
#   bash ~/benchmarks/stop-ingest.sh --free-gpus  # also stop llama-server lanes + proxies
#   bash ~/benchmarks/stop-ingest.sh --dry-run    # show what WOULD be stopped, change nothing
#
# Never touches the production LightRAG (working-dir ~/lightrag-server, port 9621).
# State lives in ~/reindex-work, so the ingest resumes from persisted doc status.
set -uo pipefail

FREE_GPUS=0
DRY=0
for a in "$@"; do
  case "$a" in
    --free-gpus) FREE_GPUS=1 ;;
    --dry-run)   DRY=1 ;;
    *) echo "unknown arg: $a"; exit 2 ;;
  esac
done

STAMP=$(date +%Y%m%d-%H%M%S)
SNAP="$HOME/benchmarks/ingest-stop-snapshot-$STAMP.txt"

snapshot() {
  {
    echo "=== ingest stop snapshot $STAMP ==="
    date '+%F %T %Z'
    echo
    echo "--- status_counts (reindex 9626)"
    curl -s --max-time 8 http://127.0.0.1:9626/documents/status_counts || echo "  (unreachable)"
    echo
    echo "--- pipeline_status (reindex 9626)"
    curl -s --max-time 8 http://127.0.0.1:9626/documents/pipeline_status || echo "  (unreachable)"
    echo
    echo "--- production 9621 (must stay untouched)"
    curl -s --max-time 8 http://127.0.0.1:9621/documents/pipeline_status || echo "  (unreachable)"
    echo
    echo "--- monitor progress history (last 40 lines)"
    tail -40 "$HOME/benchmarks/nvim-resume-monitor.log" 2>/dev/null
    echo
    echo "--- surviving processes"
    pgrep -af 'lightrag-server|llama-server|nvim-resume|proxy' 2>/dev/null
  } > "$SNAP" 2>&1
  echo "  snapshot -> $SNAP"
  grep -aoE 'docs [0-9]+/[0-9]+, chunks [0-9]+/[0-9]+|status_counts.*' "$SNAP" 2>/dev/null | tail -2 | sed 's/^/  /'
}

echo "=== stop-ingest ($([ $DRY = 1 ] && echo DRY-RUN || echo LIVE)) $(date '+%H:%M:%S') ==="
[ $DRY = 1 ] || snapshot

# --- who are we dealing with -------------------------------------------------
mapfile -t RESUME_PIDS < <(pgrep -f 'bash .*nvim-resume\.sh' 2>/dev/null)
mapfile -t MON_PIDS    < <(pgrep -f 'nvim-resume-monitor\.py' 2>/dev/null)
mapfile -t REIDX_PIDS  < <(pgrep -f 'lightrag-server.*reindex-work' 2>/dev/null)
mapfile -t LANE_PIDS   < <(pgrep -f 'llama-server.*(8096|8098|8099)' 2>/dev/null)
mapfile -t PROXY_PIDS  < <(pgrep -f '(llm-roundrobin-proxy|embed-truncate-proxy)\.py' 2>/dev/null)
mapfile -t PROD_PIDS   < <(pgrep -f 'lightrag-server.*--working-dir /home/jamesontb/lightrag-server' 2>/dev/null)

echo "  ingest runners (nvim-resume.sh) : ${RESUME_PIDS[*]:-none}"
echo "  monitors                        : ${MON_PIDS[*]:-none}"
echo "  reindex lightrag-server (9626)  : ${REIDX_PIDS[*]:-none}"
echo "  production lightrag-server(9621): ${PROD_PIDS[*]:-none}   <- WILL NOT BE TOUCHED"
[ $FREE_GPUS = 1 ] && echo "  llm lanes : ${LANE_PIDS[*]:-none}   proxies: ${PROXY_PIDS[*]:-none}"

if [ $DRY = 1 ]; then
  echo "  dry-run: nothing stopped. Re-run without --dry-run to execute."
  exit 0
fi

# --- 1. stop the monitors + runners first so nothing re-queues behind us -----
for p in "${MON_PIDS[@]}" "${RESUME_PIDS[@]}"; do
  kill -TERM "$p" 2>/dev/null && echo "  TERM $p"
done
sleep 2
for p in "${MON_PIDS[@]}" "${RESUME_PIDS[@]}"; do
  kill -0 "$p" 2>/dev/null && { kill -KILL "$p" 2>/dev/null && echo "  KILL $p (did not exit)"; }
done

# --- 2. stop the reindex server gracefully (it checkpoints doc status) ------
for p in "${REIDX_PIDS[@]}"; do
  echo "  TERM $p (reindex lightrag-server)"
  kill -TERM "$p" 2>/dev/null
done
for i in $(seq 1 30); do
  ss -ltn 2>/dev/null | grep -q ':9626 ' || break
  sleep 1
done
if ss -ltn 2>/dev/null | grep -q ':9626 '; then
  echo "  port 9626 still open after 30s - check manually before forcing"
else
  echo "  port 9626 closed"
fi

# --- 3. optionally free both GPUs -------------------------------------------
if [ $FREE_GPUS = 1 ]; then
  for p in "${PROXY_PIDS[@]}" "${LANE_PIDS[@]}"; do
    kill -TERM "$p" 2>/dev/null && echo "  TERM $p"
  done
  for i in $(seq 1 20); do pgrep -f 'llama-server' >/dev/null || break; sleep 1; done
  sleep 2
  echo "  --- VRAM now:"
  for c in 1 2; do
    used=$(cat /sys/class/drm/card$c/device/mem_info_vram_used 2>/dev/null | awk '{printf "%.2f", $1/1073741824}')
    printf "    card%s used: %s GiB\n" "$c" "${used:-?}"
  done
fi

echo
echo "=== done $(date '+%H:%M:%S') ==="
echo "  still running:"
pgrep -af 'lightrag-server|llama-server|nvim-resume|proxy' 2>/dev/null | cut -c1-120 | sed 's/^/    /'
echo
echo "  snapshot: $SNAP"
echo "  resume ingest later with:  bash ~/benchmarks/nvim-resume.sh"
echo "  production (9621) untouched throughout."
