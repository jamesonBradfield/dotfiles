#!/bin/bash
# HIP (just built, ROCm 7.2.4 / gfx900+gfx1101) vs Vulkan, per card, same model, same session.
# Fixes the two bugs in my earlier attempt: full table output (data rows have no 't/s'),
# and the binary now actually exists.
M=/mnt/nvme/models/dirk-9b/Dirk-Qwen3.8-9B-Q4_K_M.gguf
HIP=/mnt/newvolume/kernel-build/llama.cpp-b10705/build-hip/bin/llama-bench
VK=/usr/bin/llama-bench
ARGS="-m $M -ngl 99 -p 512 -n 128 -r 2"

row() { echo "--- $1"; shift; pkill -x llama-bench 2>/dev/null; sleep 1; "$@" 2>&1 | tail -5; echo; }

echo "=== HIP device list as llama.cpp sees it:"
$HIP -m "$M" -ngl 99 -p 16 -n 8 -r 1 2>&1 | grep -iE 'found [0-9]+ (ROCm|HIP)|ROCm[0-9]|device [0-9]' | head -6

row "HIP — device ROCm0" $HIP $ARGS -dev ROCm0
row "HIP — device ROCm1" $HIP $ARGS -dev ROCm1
row "Vulkan — Vulkan0 (7700XT)" $VK $ARGS -dev Vulkan0
row "Vulkan — Vulkan1 (MI25)"   $VK $ARGS -dev Vulkan1
pkill -x llama-bench 2>/dev/null
echo "reference from last night (Vulkan): MI25 tg128 35.4-35.9 / 7700XT tg128 ~78 (Q4_K_M, MTP config differs)"
