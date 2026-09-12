#!/bin/bash
# HIP vs Vulkan head-to-head on the MI25 (ROCm0) + 7700XT (ROCm1)
HIP=/mnt/newvolume/kernel-build/llama.cpp-b10705/build-hip/bin/llama-bench
OUT=/home/jamesontb/benchmarks
b() {
  local label="$1" model="$2" dev="$3"
  $HIP -m "$model" -ngl 99 -dev "$dev" -sm none -p 32 -n 64 -r 5 -fa on -o json > $OUT/hip-$label.json 2>$OUT/hip-$label.err
  python3 -c "
import json
try:
    d=json.load(open('$OUT/hip-$label.json'))
    tg=[o['avg_ts'] for o in d if o.get('n_gen')==64]
    if tg: print('  %-16s tg %6.2f (min %5.2f max %5.2f n=%d)' % ('$label', sum(tg)/len(tg), min(tg), max(tg), len(tg)))
    else: print('  $label no data')
except Exception: print('  $label FAILED:', open('$OUT/hip-$label.err').read().strip().splitlines()[-1][:110])
"
  sleep 2
}
echo "=== HIP benches (Vulkan baselines: dirk9b-MI25 34.6, dirk9b-V0 60.6, iq2-MI25 14.2, gemma-MI25 43.0)"
b dirk9b-mi25    "/mnt/ai/models/gguf/dirk-9b/release/Dirk-Qwen3.8-9B-Q4_K_M.gguf" ROCm0
b dirk9b-v0      "/mnt/ai/models/gguf/dirk-9b/release/Dirk-Qwen3.8-9B-Q4_K_M.gguf" ROCm1
b iq2-mi25       "/mnt/newvolume/models/Qwen3.8-27B-UD-IQ2_XXS.gguf" ROCm0
b gemma-mi25     "/mnt/newvolume/models/gemma4-e4b-hf-fc-q8_0.gguf" ROCm0
b tiel-mi25      "/home/jamesontb/Downloads/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf" ROCm0
echo "ALL DONE"
