#!/bin/bash
# Find the largest ctx that fits MI25-solo Tiel+MTP without GTT spill
M=/mnt/nvme/models/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf
OUT=/home/jamesontb/benchmarks
PROMPT='{"messages":[{"role":"user","content":"Write one short line of Rust that prints hello."}],"max_tokens":48,"temperature":0.2}'
GTT=/sys/class/drm/card1/device/mem_info_gtt_used
VRAM=/sys/class/drm/card1/device/mem_info_vram_used
for ctx in 16384 32768 49152; do
  echo "===== ctx $ctx"
  llama-server --port 8093 --model $M -ngl 99 -c $ctx --parallel 1 --no-webui -fa on \
    --spec-type draft-mtp -dev Vulkan1 -ctk q8_0 -ctv q8_0 > $OUT/ceiling-$ctx.log 2>&1 &
  LP=$!
  ok=0
  for i in $(seq 1 60); do
    grep -q 'model loaded' $OUT/ceiling-$ctx.log 2>/dev/null && { ok=1; break; }
    grep -qiE 'failed to load|out of memory|error' $OUT/ceiling-$ctx.log 2>/dev/null && break
    sleep 3
  done
  if [ $ok = 1 ]; then
    sleep 3
    echo "  vram_used=$(awk '{printf "%.2f", $1/1073741824}' $VRAM)GiB  gtt_used=$(awk '{printf "%.2f", $1/1073741824}' $GTT)GiB"
    curl -s -m 240 -X POST http://127.0.0.1:8093/v1/chat/completions -H 'Content-Type: application/json' -d "$PROMPT" -o $OUT/ceiling-$ctx.json
    python3 -c "
import json
try:
    d=json.load(open('$OUT/ceiling-$ctx.json'))
    t=d.get('timings',{})
    print('  tg %.2f t/s' % (1000/t['predicted_per_token_ms']))
except Exception as e: print('  no result', e)
"
    grep -oE 'draft acceptance = [0-9.]+' $OUT/ceiling-$ctx.log | tail -1 | sed 's/^/  /'
  else
    echo "  LOAD FAILED:"; tail -2 $OUT/ceiling-$ctx.log | sed 's/^/    /'
  fi
  kill $LP 2>/dev/null; wait $LP 2>/dev/null; sleep 3
done
echo "DONE"
