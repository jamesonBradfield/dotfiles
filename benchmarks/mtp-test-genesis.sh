#!/bin/bash
# MTP test on a model we ALREADY have: Genesis-V7-Q2_0_ROCMFPX (11 GB, MI25 solo, complete MTP head).
# Baseline to beat = the same file without MTP, measured in the matrix at the real extraction depth
# (cell B1: Genesis Q2_0_ROCMFPX on MI25, -p 6144). This run adds --spec-type draft-mtp.
# Waits for any running llama-bench to exit (never overlap two loads on one card).
set -u
FORK=/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server
M=/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-Genesis-V7-Q2_0_ROCMFPX.gguf
LOG=/home/jamesontb/benchmarks/mtp-test-genesis.log
NMAX=${1:-3}
PORT=8101

echo "=== waiting for the bench to finish ==="
while pgrep -x llama-bench >/dev/null; do sleep 10; done
sleep 5
for c in 1 2; do echo "  card$c VRAM: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done

echo "=== starting fork llama-server with MTP (n-max $NMAX), MI25 solo, extraction-shaped ctx ==="
pkill -x llama-server 2>/dev/null; sleep 3
setsid "$FORK" -m "$M" -dev Vulkan1 -ngl 99 -c 16384 --parallel 1 -fa on --jinja \
  --spec-type draft-mtp --spec-draft-n-max "$NMAX" --n-predict 2048 --no-webui --port $PORT \
  > "$LOG" 2>&1 &
for i in $(seq 1 90); do curl -s -m 3 "http://127.0.0.1:$PORT/health" 2>/dev/null | grep -q ok && break; sleep 3; done
echo "  health: $(curl -s -m 5 http://127.0.0.1:$PORT/health)"
grep -aiE 'draft|spec' "$LOG" | head -5 | sed 's/^/  /'

echo "=== 3 requests with a ~6K-token extraction-shaped prompt ==="
python3 - "$PORT" <<'PY'
import json, re, sys, time, urllib.request
port = sys.argv[1]
# build a realistic prompt: the extraction instruction shape + a long chunk
body = ("Extract entities and relationships from the text as JSON. " * 120)
text = ("- **Option 'number'**: when set, enables absolute line numbering. See |'numberwidth'|. " * 260)
prompt = body + "\n\n---\n" + text + "\n\nReturn the JSON now."
for i in range(3):
    payload = json.dumps({"messages": [{"role": "user", "content": prompt}], "max_tokens": 512, "temperature": 0}).encode()
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/v1/chat/completions',
                                                         data=payload, headers={'Content-Type': 'application/json'}), timeout=900)
        d = json.loads(r.read())
        txt = (d.get('choices') or [{}])[0].get('message', {}).get('content', '')
        print(f"  run {i+1}: {time.time()-t:.1f}s wall, {len(txt)} chars out")
    except Exception as e:
        print(f"  run {i+1}: FAILED {type(e).__name__}: {str(e)[:100]}")
PY

echo "=== slot timings + acceptance (the numbers that matter) ==="
grep -aE 'prompt eval time|eval time|draft acceptance|n_draft|accepted' "$LOG" | tail -12 | sed 's/^/  /'
echo
echo "=== baseline to compare against (from the matrix, no MTP, same file/card/depth) ==="
grep -A3 'B1 Genesis' /home/jamesontb/benchmarks/quant-experiment.csv.raw 2>/dev/null | grep -E 'pp6144|tg128' | sed 's/^/  /'
echo "=== leaving the server up on :$PORT for more probes; kill with: pkill -f 'port $PORT' ==="
