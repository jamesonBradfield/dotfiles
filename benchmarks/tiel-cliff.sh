#!/bin/bash
# Isolate the Tiel ctx speed cliff on MI25: 32K baseline, 64K w/ variants
M=/home/jamesontb/Downloads/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf
OUT=/home/jamesontb/benchmarks
PROMPT='{"messages":[{"role":"user","content":"Write one short line of Rust that prints hello."}],"max_tokens":40,"temperature":0.2}'
run() {
  local tag="$1"; shift
  llama-server --port 8093 --model $M -ngl 99 --parallel 1 --no-webui "$@" > $OUT/cliff-$tag.log 2>&1 &
  local LP=$!
  for i in $(seq 1 60); do
    grep -q 'model loaded' $OUT/cliff-$tag.log 2>/dev/null && break
    grep -qiE 'error|failed to load' $OUT/cliff-$tag.log 2>/dev/null && break
    sleep 5
  done
  sleep 2
  curl -s -m 180 -X POST http://127.0.0.1:8093/v1/chat/completions -H 'Content-Type: application/json' -d "$PROMPT" -o $OUT/cliff-$tag.json
  kill $LP 2>/dev/null; wait $LP 2>/dev/null; sleep 3
  python3 -c "
import json
try:
    d=json.load(open('$OUT/cliff-$tag.json'))
    t=d.get('timings',{})
    if t.get('predicted_per_token_ms'): print('  %-16s tg %6.1f t/s' % ('$tag', 1000/t['predicted_per_token_ms']))
    else: print('  $tag: error', str(d)[:80])
except Exception: print('  $tag FAILED')
"
}
run c32k-fa      -c 32768  -dev Vulkan1 -fa on  -ctk q8_0 -ctv q8_0 --spec-type draft-mtp
run c64k-fa      -c 65536  -dev Vulkan1 -fa on  -ctk q8_0 -ctv q8_0 --spec-type draft-mtp
run c64k-nofa    -c 65536  -dev Vulkan1 -ctk q8_0 -ctv q8_0 --spec-type draft-mtp
run c64k-fa-f16  -c 65536  -dev Vulkan1 -fa on  --spec-type draft-mtp
run c48k-fa      -c 49152  -dev Vulkan1 -fa on  -ctk q8_0 -ctv q8_0 --spec-type draft-mtp
echo "ALL DONE"
