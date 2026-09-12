#!/bin/bash
# Clean ctx ladder: kills any resident llama-server first (llama-swap ttl causes spill contamination)
kill $(pgrep -x llama-server) 2>/dev/null; sleep 3
M=/home/jamesontb/Downloads/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf
OUT=/home/jamesontb/benchmarks
PROMPT='{"messages":[{"role":"user","content":"Write one short line of Rust that prints hello."}],"max_tokens":40,"temperature":0.2}'
run() {
  local ctx="$1"
  llama-server --port 8092 --model $M -ngl 99 -c $ctx --parallel 1 --no-webui -fa on \
    --spec-type draft-mtp -dev Vulkan1 -ctk q8_0 -ctv q8_0 > $OUT/tiel-ctx2-$ctx.log 2>&1 &
  local LP=$!
  local ok=0
  for i in $(seq 1 60); do
    grep -q 'model loaded' $OUT/tiel-ctx2-$ctx.log 2>/dev/null && { ok=1; break; }
    grep -qiE 'error|failed to load' $OUT/tiel-ctx2-$ctx.log 2>/dev/null && break
    sleep 5
  done
  if [ $ok = 1 ]; then
    sleep 2
    curl -s -m 180 -X POST http://127.0.0.1:8092/v1/chat/completions -H 'Content-Type: application/json' -d "$PROMPT" -o $OUT/tiel-ctx2-$ctx.json
    python3 -c "
import json
try:
    d=json.load(open('$OUT/tiel-ctx2-$ctx.json'))
    t=d.get('timings',{})
    if t.get('predicted_per_token_ms'): print('  ctx %6s: tg %5.1f t/s' % ('$ctx', 1000/t['predicted_per_token_ms']))
    else: print('  ctx %6s: error' % '$ctx')
except Exception: print('  ctx %6s: failed' % '$ctx')
"
  else
    echo "  ctx $ctx: LOAD FAILED"
  fi
  kill $LP 2>/dev/null; wait $LP 2>/dev/null; sleep 3
}
for c in 65536 131072 262144; do run $c; done
echo "ALL DONE"
