#!/bin/bash
# MTP A/B: GSQ-RCO IQ3_XXS-mtp on 7700XT solo (then dual), MTP off vs on
M=/home/jamesontb/Downloads/Qwen3.8-27B-GSQ-RCO-IQ3_XXS-mtp.gguf
OUT=/home/jamesontb/benchmarks
PROMPT='{"messages":[{"role":"user","content":"Explain why GPUs are good at parallel computation, in three sentences."}],"max_tokens":128,"temperature":0.1}'
meas() {
  local tag="$1"; shift
  llama-server --port 8096 --model $M -ngl 99 -c 2048 --parallel 1 --no-webui -fa on "$@" > $OUT/mtp-$tag.log 2>&1 &
  local LP=$!
  for i in $(seq 1 30); do grep -q 'model loaded\|error' $OUT/mtp-$tag.log && break; sleep 5; done
  sleep 2
  curl -s -m 180 -X POST http://127.0.0.1:8096/v1/chat/completions -H 'Content-Type: application/json' -d "$PROMPT" -o $OUT/mtp-$tag.json
  kill $LP 2>/dev/null; wait $LP 2>/dev/null; sleep 3
  python3 -c "
import json
try:
    d=json.load(open('$OUT/mtp-$tag.json'))
    t=d.get('timings',{})
    print('  %-12s tg %.2f t/s  (pp %.1f)' % ('$tag', 1000/t['predicted_per_token_ms'], 1000/t['prompt_per_token_ms']))
except Exception as e:
    print('  $tag FAILED:', str(e)[:80])
"
  grep -oE 'draft acceptance = [0-9.]+ \([ 0-9]+ accepted' $OUT/mtp-$tag.log | tail -1
}

echo "waiting for tune-ab to finish..."
while pgrep -f tune-ab.sh > /dev/null 2>&1; do sleep 20; done
sleep 5
echo "=== MTP A/B starting"
meas solo-nomtp
meas solo-mtp   --spec-type draft-mtp
meas dual-mtp   --spec-type draft-mtp -dev Vulkan0,Vulkan1 -sm layer
echo "ALL DONE"
