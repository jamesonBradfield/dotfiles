#!/bin/bash
# Inner starter for the dual-card extraction rig. Meant to run INSIDE the transient
# systemd unit "nvim-rig" (its own cgroup), so a terminal crash or an OOM in another
# scope can no longer kill the ingest. Also runnable by hand for debugging.
#
#   embed   :8096   nomic-embed-text (Vulkan1 / V320)
#   lane A  :8098   Qwen3-30B-A3B-Instruct-2507 UD-IQ2_XXS (Vulkan0 / 7700XT)
#   lane B  :8099   HauhauCS Qwen3.6-35B-A3B IQ2_M         (Vulkan1 / V320)
#   proxy   :8095   round-robin -> [8098, 8099]
#
# Knobs (export before running):
#   PARALLEL_B=1|2   slots on the V320 lane. 2 lets prefill overlap decode there; the
#                    card has the VRAM for it (9.6-11 GiB of 15.98). Do NOT set 2 on the
#                    7700XT lane: 2 slots x 16k ctx is what OOMs the display card.
#   THINK_A=off|on   enable_thinking on lane A. The 2507 lane was launched WITHOUT this
#                    while lane B had it, and lane A is the one emitting 3000-5000 token
#                    answers (one hit the 16k ctx wall: "truncated = 1").
set -u
LOG=/home/jamesontb/benchmarks
EMB=/home/jamesontb/models/nomic-embed-text-v1.5-q8_0.gguf
LLAMA=${LLAMA:-/usr/bin/llama-server}
PARALLEL_B=${PARALLEL_B:-1}
THINK_A=${THINK_A:-off}

pick() { local c; for c in "$@"; do [ -f "$c" ] && { printf '%s' "$c"; return 0; }; done; return 1; }

M_2507=$(pick /mnt/nvme/models/Qwen3-30B-A3B-Instruct-2507-UD-IQ2_XXS.gguf \
              /mnt/newvolume/models/Qwen3-30B-A3B-Instruct-2507-UD-IQ2_XXS.gguf \
              /home/jamesontb/Downloads/Qwen3-30B-A3B-Instruct-2507-UD-IQ2_XXS.gguf) \
  || { echo "  MISSING: Qwen3-30B-A3B-Instruct-2507-UD-IQ2_XXS.gguf (moved off ~/Downloads?)"; exit 1; }
M_HC=$(pick /mnt/nvme/models/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-IQ2_M.gguf) \
  || { echo "  MISSING: HauhauCS IQ2_M"; exit 1; }
[ -f "$EMB" ] || { echo "  MISSING: $EMB"; exit 1; }
echo "  2507   : $M_2507"
echo "  HC     : $M_HC"
echo "  llama  : $LLAMA"
echo "  knobs  : PARALLEL_B=$PARALLEL_B THINK_A=$THINK_A"

# clear leftovers (idempotent restart)
for p in 8095 8096 8098 8099; do
  for pid in $(pgrep -f "llama-server --port $p"); do kill -TERM "$pid" 2>/dev/null; done
done
for pid in $(pgrep -f 'llm-roundrobin-proxy\.py'); do kill -TERM "$pid" 2>/dev/null; done
sleep 2

echo "  starting embed :8096"
"$LLAMA" --port 8096 --model "$EMB" --embeddings --pooling mean --n-gpu-layers 99 \
  --batch-size 4096 --ubatch-size 4096 -dev Vulkan1 --no-webui \
  > "$LOG/nvim-resume-embed.log" 2>&1 &

THINK_ARGS=()
[ "$THINK_A" = "off" ] && THINK_ARGS=(--chat-template-kwargs '{"enable_thinking":false}')

echo "  starting lane A :8098 (7700XT, 2507, parallel 1)"
"$LLAMA" --port 8098 --model "$M_2507" --flash-attn on --n-gpu-layers 99 \
  --ctx-size 16384 --parallel 1 --no-webui -dev Vulkan0 -ctk q8_0 -ctv q8_0 \
  --jinja --n-predict 8192 "${THINK_ARGS[@]:-}" \
  > "$LOG/nvim-rig-8098.log" 2>&1 &

echo "  starting lane B :8099 (V320, HauhauCS, parallel $PARALLEL_B)"
"$LLAMA" --port 8099 --model "$M_HC" --flash-attn on --n-gpu-layers 99 \
  --ctx-size 16384 --parallel "$PARALLEL_B" --no-webui -dev Vulkan1 -ctk q8_0 -ctv q8_0 \
  --jinja --n-predict 8192 --chat-template-kwargs '{"enable_thinking":false}' \
  > "$LOG/nvim-rig-8099.log" 2>&1 &

echo "  waiting for lanes to load (models are on disk, not page cache - give it a minute)"
for i in $(seq 1 90); do
  ok=0
  for p in 8096 8098 8099; do curl -s -m 2 "http://127.0.0.1:$p/health" >/dev/null 2>&1 && ok=$((ok+1)); done
  [ "$ok" -eq 3 ] && break
  sleep 5
done
for p in 8096 8098 8099; do
  printf "    %s: %s\n" "$p" "$(curl -s -m 5 http://127.0.0.1:$p/health 2>/dev/null || echo DOWN)"
done

echo "  starting round-robin proxy :8095"
python3 "$LOG/llm-roundrobin-proxy.py" :8095 http://127.0.0.1:8098 http://127.0.0.1:8099 \
  > "$LOG/nvim-rig-proxy.log" 2>&1 &
sleep 3
curl -s -m 10 http://127.0.0.1:8095/health >/dev/null 2>&1 && echo "    proxy: up" || echo "    proxy: DOWN (see $LOG/nvim-rig-proxy.log)"

for c in 1 2; do
  echo "  card$c VRAM: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"
done
echo "  lanes launched (pids in the nvim-rig cgroup)"
