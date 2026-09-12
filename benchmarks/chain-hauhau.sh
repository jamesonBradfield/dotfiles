#!/bin/bash
# 1. HauhauCS weights + Nail's Sharp template (reverse swap: does typing survive, do edges rise?)
# 2. HauhauCS IQ2_M (11GB) on the MI25 SOLO -- if typing survives at 2-bit, the MI25 becomes a free extractor
RES=/home/jamesontb/benchmarks
M=/mnt/nvme/models

bash $RES/lr-leg.sh hauhau-sharp Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive \
  $M/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf \
  "-dev Vulkan0,Vulkan1 -sm layer -ctk q8_0 -ctv q8_0" 90 \
  '--chat-template-file /home/jamesontb/benchmarks/sharp-qwen36.jinja --chat-template-kwargs {"enable_thinking":false}' \
  > $RES/leg-hauhau-sharp-run.log 2>&1
tail -8 $RES/leg-hauhau-sharp-run.log

echo "=== starting MI25-solo IQ2_M leg ==="
bash $RES/lr-leg.sh hauhau-iq2m-mi25 Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive \
  $M/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-IQ2_M.gguf \
  "-dev Vulkan1 -ctk q8_0 -ctv q8_0" 90 \
  '--chat-template-kwargs {"enable_thinking":false}' \
  > $RES/leg-hauhau-iq2m-run.log 2>&1
tail -8 $RES/leg-hauhau-iq2m-run.log
echo "CHAIN DONE"
