#!/bin/bash
# A/B the Unsloth native-MTP 35B-A3B (stock format, MI25 solo) WITH and WITHOUT MTP.
# Question it answers: is this a better MI25 extractor than HauhauCS IQ2_M (55.04 t/s at 6144 depth)?
# Stock /usr/bin/llama-server - no fork build needed - i.e. exactly what the rig would run.
# Waits for: any llama-bench, then the Genesis MTP test, then starts fresh.
set -u
M=/mnt/newvolume/models/mtp/Qwen3.6-35B-A3B-UD-IQ2_XXS.gguf
LOG=/home/jamesontb/benchmarks/mtp-test-unsloth.log
PORT=8102
PROBE=/tmp/mtp-probe.py

echo "=== waiting for llama-bench ==="
while pgrep -x llama-bench >/dev/null; do sleep 10; done
echo "=== waiting for the Genesis MTP test to finish ==="
while pgrep -f '[m]tp-test-genesis' >/dev/null; do sleep 10; done
pkill -f 'port 8101' 2>/dev/null; sleep 3
for c in 1 2; do echo "  card$c VRAM: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done

cat > "$PROBE" <<'PY'
import json, sys, time, urllib.request
port = sys.argv[1]
body = ("Extract entities and relationships from the text as JSON. " * 120)
text = ("- **Option 'number'**: when set, enables absolute line numbering. See |'numberwidth'|. " * 260)
prompt = body + "\n\n---\n" + text + "\n\nReturn the JSON now."
for i in range(3):
    payload = json.dumps({"messages": [{"role": "user", "content": prompt}], "max_tokens": 512, "temperature": 0}).encode()
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/v1/chat/completions',
                                                          data=payload, headers={'Content-Type': 'application/json'}), timeout=1800)
        d = json.loads(r.read())
        n = len((d.get('choices') or [{}])[0].get('message', {}).get('content', ''))
        print(f"  probe {i+1}: {time.time()-t:6.1f}s wall, {n} chars out")
    except Exception as e:
        print(f"  probe {i+1}: FAILED {type(e).__name__}: {str(e)[:90]}")
PY

phase() {
  local label="$1"; shift
  echo; echo "=== $label  [$(date '+%H:%M:%S')]"
  pkill -x llama-server 2>/dev/null; sleep 4
  setsid llama-server -m "$M" -dev Vulkan1 -ngl 99 -c 16384 --parallel 1 -fa on --jinja \
    --n-predict 1024 --no-webui --port $PORT "$@" > "$LOG.$(echo "$label" | tr -dc 'a-zA-Z')" 2>&1 &
  for i in $(seq 1 90); do curl -s -m 3 "http://127.0.0.1:$PORT/health" 2>/dev/null | grep -q ok && break; sleep 3; done
  echo "  health: $(curl -s -m 5 http://127.0.0.1:$PORT/health)"
  python3 "$PROBE" "$PORT"
  local L="$LOG.$(echo "$label" | tr -dc 'a-zA-Z')"
  echo "  --- timings:"
  grep -aE 'prompt eval time|^.*eval time =' "$L" | tail -8 | sed 's/^/    /'
  echo "  --- speculation:"
  grep -aiE 'draft acceptance|mean len|accepted|draft' "$L" | tail -4 | sed 's/^/    /'
}

phase "PHASE1 no-MTP baseline" 
phase "PHASE2 with-MTP" --spec-type draft-mtp --spec-draft-n-max 3

echo; echo "=== comparison ==="
echo "  HauhauCS IQ2_M on MI25 (matrix A1, no MTP): tg128 55.04 t/s @ 6144 depth"
echo "  Genesis Q2_0_ROCMFPX on MI25 (matrix B1)  : tg128 34.02 t/s"
pkill -f "port $PORT" 2>/dev/null
echo "=== done $(date '+%H:%M:%S') ==="
