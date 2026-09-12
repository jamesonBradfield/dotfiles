#!/bin/bash
# ROCmFPX on MI25 vs 7700XT — the question: does the ROCMFP4 float layout beat IQ-class
# dequant on gfx900 (no dp4a/WMMA)? Baselines to beat on MI25: 9B Q4=34.6, Q8=43.0 t/s
BENCH=/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench
OUT=/home/jamesontb/benchmarks
M1=/mnt/newvolume/models/rocmfp4/DeepSeek-V4-Pro-Qwen3.5-9B-MTP-ROCMFP4_FAST.gguf
M2=/mnt/newvolume/models/rocmfp4/Fabliq-8B-Agent-FromBase-Q6_0_ROCMFPX.gguf

kill $(pgrep -x llama-server) 2>/dev/null; sleep 3

run() { # $1=model $2=device $3=label
  echo "=== $3"
  timeout 600 $BENCH -m "$1" -ngl 99 -p 512 -n 128 -r 2 -dev "$2" 2>&1 | grep -E 'pp512|tg128|\|.*\|' | tail -4
}

echo "############ ROCmFP4 9B (4.6G)"
run $M1 Vulkan1 "MI25  (Vulkan1)"
run $M1 Vulkan0 "7700XT(Vulkan0)"
echo "############ ROCMFPX Q6 8B (6.5G)"
run $M2 Vulkan1 "MI25  (Vulkan1)"
run $M2 Vulkan0 "7700XT(Vulkan0)"
echo "ALL DONE"
