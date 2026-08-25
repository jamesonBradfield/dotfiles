#!/bin/bash
# Content sanity test for a single quant on the ROCmFPX rig.
# The bench harness only checks n>=16 + tps<9000 — degenerate quants (spaces,
# token soup) pass those checks. ALWAYS run this before trusting a new quant
# type on a new arch (see SKILL.md pitfall: Q2_0_ROCMFPX degenerate on qwen35moe).
# Usage: bash /c/AI/test-quant-content.sh <model.gguf> [ngl]
set -u
MODEL="$1"
NGL="${2:-99}"
PORT=9087
LOG="C:/Users/mcraf/AppData/Local/Temp/test-content.log"
export MSYS_NO_PATHCONV=1
export HIP_PATH="/c/Program Files/AMD/ROCm/7.1" ROCM_PATH="/c/Program Files/AMD/ROCm/7.1"
export PATH="/c/Program Files/AMD/ROCm/7.1/bin:$PATH"

echo "=== content test: $MODEL (ngl $NGL) ==="
cd /c/AI/llama-rocmfpx/build-rdna3/bin
./llama-server.exe -m "$MODEL" -c 8192 -ngl "$NGL" --n-cpu-moe 48 --flash-attn on -ctk q8_0 -ctv f16 \
  --port $PORT --host 127.0.0.1 -np 1 > "$LOG" 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null; taskkill //F //IM llama-server.exe 2>/dev/null' EXIT

# health poll (400s — 19GB quants with --n-cpu-moe 48 take ~3.5-4 min to load;
# a 180s poll FAIL-starts them)
for i in $(seq 1 200); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/health" 2>/dev/null)
  if [ "$code" = "200" ]; then break; fi
  sleep 2
done
echo "health: $code after $((i*2))s"

# chat-wrapped payload with chat_format=1 (peg-simple — tolerates <think>
# blocks from thinking=1 templates like KAT-Coder; the default Content-only
# PEG parser 500s on them)
curl -s "http://127.0.0.1:$PORT/completion" -H 'Content-Type: application/json' -d '{
  "prompt": "<|im_start|>user\nWrite a detailed technical explanation of how transformer neural network models work, including attention mechanisms, training, and scaling laws. Cover the key concepts thoroughly.<|im_end|>\n<|im_start|>assistant\n",
  "n_predict": 256,
  "temperature": 0,
  "chat_format": 1
}' > "C:/AI/test-content-resp.json" 2>/dev/null

python - <<'EOF'
import json
try:
    r = json.load(open("C:/AI/test-content-resp.json"))
    content = r.get("content", "")
    toks = r.get("tokens", [])
    print(f"tokens: {len(toks)}")
    print(f"content ({len(content)} chars):")
    print(repr(content[:600]))
    if not content.strip():
        print("!! DEGENERATE: blank/whitespace-only output")
    elif len(content.strip()) < 40:
        print("!! SUSPICIOUS: very short output")
    else:
        print("OK: real content")
except Exception as e:
    print("!! parse error:", e)
    print(open("C:/AI/test-content-resp.json", encoding="utf-8", errors="replace").read()[:500])
EOF
