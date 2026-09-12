#!/bin/bash
# Dual-card extraction rig for the nvim ingestion: one model per GPU (independent, no layer split),
# round-robin proxy in front so LightRAG's concurrent requests land on both cards at once.
#   7700XT (Vulkan0, 12GB): Qwen3-30B-A3B-Instruct-2507 UD-IQ2_XXS  (9.7GB, NON-thinking)
#   MI25   (Vulkan1, 16GB): HauhauCS Qwen3.6-35B-A3B IQ2_M          (11GB, thinking disabled)
# Run: bash /home/jamesontb/benchmarks/nvim-rig-up.sh
set -u
LOG=/home/jamesontb/benchmarks
M_2507=/home/jamesontb/Downloads/Qwen3-30B-A3B-Instruct-2507-UD-IQ2_XXS.gguf
M_HC=/mnt/nvme/models/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-IQ2_M.gguf
[ -f "$M_2507" ] || { echo "missing $M_2507"; exit 1; }
[ -f "$M_HC" ]   || { echo "missing $M_HC"; exit 1; }

for p in 8098 8099 8095; do
  for pid in $(pgrep -f "llama-server --port $p"); do kill -TERM "$pid" 2>/dev/null; done
done
for pid in $(pgrep -f 'llm-roundrobin-proxy\.py'); do kill -TERM "$pid" 2>/dev/null; done
sleep 3

echo "=== starting 2507-IQ2_XXS on the 7700XT (8098)"
setsid llama-server --port 8098 --model "$M_2507" --flash-attn on --n-gpu-layers 99 \
  --ctx-size 16384 --parallel 1 --no-webui -dev Vulkan0 -ctk q8_0 -ctv q8_0 --jinja --n-predict 8192 \
  > "$LOG/nvim-rig-8098.log" 2>&1 &

echo "=== starting HauhauCS IQ2_M on the MI25 (8099)"
setsid llama-server --port 8099 --model "$M_HC" --flash-attn on --n-gpu-layers 99 \
  --ctx-size 16384 --parallel 1 --no-webui -dev Vulkan1 -ctk q8_0 -ctv q8_0 --jinja --n-predict 8192 \
  --chat-template-kwargs '{"enable_thinking":false}' > "$LOG/nvim-rig-8099.log" 2>&1 &

echo "=== waiting for both to load"
for i in $(seq 1 120); do
  a=$(grep -c 'model loaded' "$LOG/nvim-rig-8098.log" 2>/dev/null); a=${a:-0}
  b=$(grep -c 'model loaded' "$LOG/nvim-rig-8099.log" 2>/dev/null); b=${b:-0}
  [ "$a" -gt 0 ] 2>/dev/null && [ "$b" -gt 0 ] 2>/dev/null && break
  sleep 5
done
printf "  8098 (7700XT/2507): %s\n" "$(curl -s -m 5 http://127.0.0.1:8098/health 2>/dev/null || echo DOWN)"
printf "  8099 (MI25/HauhauCS): %s\n" "$(curl -s -m 5 http://127.0.0.1:8099/health 2>/dev/null || echo DOWN)"

echo "=== starting round-robin proxy on 8095"
setsid python3 "$LOG/llm-roundrobin-proxy.py" :8095 http://127.0.0.1:8098 http://127.0.0.1:8099 \
  > "$LOG/nvim-rig-proxy.log" 2>&1 &
sleep 4
tail -2 "$LOG/nvim-rig-proxy.log"

echo "=== smoke test through the proxy (should alternate between backends)"
for i in 1 2 3 4; do
  curl -s -m 180 -X POST http://127.0.0.1:8095/v1/chat/completions -H 'Content-Type: application/json' \
    -d '{"messages":[{"role":"user","content":"Reply with the single word: ok"}],"max_tokens":8}' \
    | python3 -c "import json,sys; d=json.load(sys.stdin); print('   ->', (d.get('choices') or [{}])[0].get('message',{}).get('content','ERR')[:40])" 2>/dev/null || echo "   proxy call failed"
done

echo "=== VRAM:"
for c in 1 2; do echo "  card$c: $(awk '{printf "%.1f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done
