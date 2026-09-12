#!/bin/bash
# Extra cells for the quant matrix, run AFTER the main bench exits (never concurrently - two loads
# on one card spill into GTT and every number becomes garbage with no error message).
#   Q2_0_ROCMFPX on the 7700XT  <- the requested cell; fork 2-bit was only measured on the MI25 so far
#   HauhauCS IQ2_M on the 7700XT <- cross-card cell for the engine we currently run
# Appends to the same raw file as the main matrix.
set -u
FORK=/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin
BENCH=$FORK/llama-bench
RAW=/home/jamesontb/benchmarks/quant-experiment.csv.raw
M_Q2=/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-Genesis-V7-Q2_0_ROCMFPX.gguf
M_HC=/mnt/nvme/models/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-IQ2_M.gguf
COMMON="-p 512 -n 128 -r 3 -ngl 99 -fa on"

echo "=== waiting for the running llama-bench to exit (pid $(pgrep -x llama-bench | tr '\n' ' ')) ==="
i=0
while pgrep -x llama-bench >/dev/null; do
  i=$((i+1)); [ $((i % 8)) = 0 ] && echo "  still waiting (${i}0s)"
  sleep 10
done
echo "  clear at $(date '+%H:%M:%S')"
sleep 5
for c in 1 2; do echo "  card$c VRAM: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done

run() {
  local label="$1"; shift
  echo; echo "=== $label  [$(date '+%H:%M:%S')]"
  echo "    $label" >> "$RAW"
  "$BENCH" "$@" $COMMON 2>&1 | tail -4 | tee -a "$RAW"
}

run "EXTRA: Genesis Q2_0_ROCMFPX on 7700XT" -m "$M_Q2" -dev Vulkan0
run "EXTRA: HauhauCS IQ2_M on 7700XT"        -m "$M_HC" -dev Vulkan0

echo; echo "=== done $(date '+%H:%M:%S') - appended to $RAW ==="
