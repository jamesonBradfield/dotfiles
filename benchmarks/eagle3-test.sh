#!/bin/bash
# EAGLE3 draft test: does an already-trained draft head (COCO-caption trained) accept on OUR workload?
# Target = Unsloth Qwen3.6-35B-A3B IQ2_XXS on the MI25 (stock format, 12 GB).
# Three configs, same prompt shape and card as the MTP tests so numbers are comparable:
#   E1 draft on the SAME card (MI25)   - raw acceptance for this workload
#   E2 draft on the OTHER card (7700XT) - does offloading the draft help the verify pass?
#   E3 draft off (baseline)             - same file, no speculation, for the delta
# Runs only after the earlier queue (llama-bench, both MTP tests) is clear.
set -u
M=/mnt/newvolume/models/mtp/Qwen3.6-35B-A3B-UD-IQ2_XXS.gguf
D=/mnt/newvolume/models/eagle3/Qwen3.6-35B-A3B-Caption-Eagle3DraftModel.gguf
LOG=/home/jamesontb/benchmarks/eagle3-test
PORT=8103
PROBE=/tmp/eagle3-probe.py

echo "=== waiting for llama-bench + both MTP tests ==="
while pgrep -x llama-bench >/dev/null || pgrep -f '[m]tp-test-genesis' >/dev/null || pgrep -f '[m]tp-test-unsloth' >/dev/null; do sleep 15; done
pkill -f 'port 8101' 2>/dev/null; pkill -f 'port 8102' 2>/dev/null; sleep 4
[ -f "$D" ] || { echo "  draft missing: $D"; exit 1; }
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
  local L="$LOG.$(echo "$label" | tr -dc 'a-zA-Z')"
  echo; echo "=== $label  [$(date '+%H:%M:%S')]"
  pkill -x llama-server 2>/dev/null; sleep 4
  setsid llama-server -m "$M" -dev Vulkan1 -ngl 99 -c 16384 --parallel 1 -fa on --jinja \
    --n-predict 1024 --no-webui --port $PORT "$@" > "$L" 2>&1 &
  for i in $(seq 1 120); do curl -s -m 3 "http://127.0.0.1:$PORT/health" 2>/dev/null | grep -q ok && break; sleep 3; done
  echo "  health: $(curl -s -m 5 http://127.0.0.1:$PORT/health)"
  python3 "$PROBE" "$PORT"
  echo "  --- timings:"; grep -aE 'prompt eval time|eval time =' "$L" | tail -6 | sed 's/^/    /'
  echo "  --- acceptance:"; grep -aiE 'draft acceptance|acceptance rate|mean len|accepted' "$L" | tail -5 | sed 's/^/    /'
  echo "  --- draft load errors (if any):"; grep -aiE 'draft.*(error|fail|mismatch|not supported)' "$L" | tail -3 | sed 's/^/    /'
}

phase "E3 baseline no-draft"
phase "E1 eagle3-draft same-card" -md "$D" --spec-type draft-eagle3 -devd Vulkan1
phase "E2 eagle3-draft other-card" -md "$D" --spec-type draft-eagle3 -devd Vulkan0

pkill -f "port $PORT" 2>/dev/null
echo; echo "=== done $(date '+%H:%M:%S') - compare acceptance against the MTP numbers in mtp-test-*.log ==="
