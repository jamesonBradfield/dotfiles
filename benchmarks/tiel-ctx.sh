#!/bin/bash
# Tiel context ladder on MI25 solo + MTP: fit + empty-ctx decode speed at 32K/64K/128K/256K
M=/home/jamesontb/Downloads/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf
OUT=/home/jamesontb/benchmarks
PROMPT='{"messages":[{"role":"user","content":"Write one short line of Rust that prints hello."}],"max_tokens":40,"temperature":0.2}'
run() {
  local ctx="$1"
  llama-server --port 8094 --model $M -ngl 99 -c $ctx --parallel 1 --no-webui -fa on \
    --spec-type draft-mtp -dev Vulkan1 -ctk q8_0 -ctv q8_0 > $OUT/tiel-ctx-$ctx.log 2>&1 &
  local LP=$!
  local ok=0
  for i in $(seq 1 60); do
    if grep -q 'model loaded' $OUT/tiel-ctx-$ctx.log 2>/dev/null; then ok=1; break; fi
    if grep -qiE 'error|failed to load|out of memory' $OUT/tiel-ctx-$ctx.log 2>/dev/null; then break; fi
    sleep 5
  done
  if [ $ok = 1 ]; then
    sleep 2
    curl -s -m 180 -X POST http://127.0.0.1:8094/v1/chat/completions -H 'Content-Type: application/json' -d "$PROMPT" -o $OUT/tiel-ctx-$ctx.json
    python3 -c "
import json
try:
    d=json.load(open('$OUT/tiel-ctx-$ctx.json'))
    t=d.get('timings',{})
    if t.get('predicted_per_token_ms'): print('  ctx %6s: OK  tg %5.1f t/s' % ('$ctx', 1000/t['predicted_per_token_ms']))
    else: print('  ctx %6s: response error' % '$ctx')
except Exception: print('  ctx %6s: request failed' % '$ctx')
"
  else
    echo "  ctx $ctx: LOAD FAILED - $(grep -iE 'error|out of memory' $OUT/tiel-ctx-$ctx.log | head -1 | cut -c1-100)"
  fi
  kill $LP 2>/dev/null; wait $LP 2>/dev/null; sleep 3
  # VRAM high-water for the MI25
  awk '{printf "  MI25 VRAM high: %.1f GiB\n", $1/1073741824}' /sys/class/drm/card1/device/mem_info_vram_used 2>/dev/null
}
for c in 65536 131072 262144; do run $c; done
echo "ALL DONE"
