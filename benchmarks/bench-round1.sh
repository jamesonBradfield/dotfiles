#!/bin/bash
# Round-1 benchmark matrix: per-card curves + dual-GPU splits, all models on disk
# Device tokens: V0=7700XT, V1=MI25, BOTH=layer split
OUT=/home/jamesontb/benchmarks
mkdir -p $OUT
run() {
  local label="$1" model="$2" dev="$3"
  local split="layer"
  [ "$dev" = "V0" ] && split="none"
  [ "$dev" = "V1" ] && split="none"
  local devarg="Vulkan0"
  [ "$dev" = "V1" ] && devarg="Vulkan1"
  [ "$dev" = "BOTH" ] && devarg="Vulkan0,Vulkan1"
  echo "===== $label [$dev]"
  llama-bench -m "$model" -ngl 99 -dev "$devarg" -sm $split -p 32 -n 64 -r 2 -fa on -o json > $OUT/$label.$dev.json 2>$OUT/$label.$dev.err
  if [ -s $OUT/$label.$dev.json ]; then
    echo OK
  else
    echo "FAILED: $(tail -1 $OUT/$label.$dev.err)"
  fi
}

# --- per-card solo curves (same model on each card = the key comparison)
run dirk9b-q4km      "/mnt/ai/models/gguf/dirk-9b/release/Dirk-Qwen3.8-9B-Q4_K_M.gguf" V0
run dirk9b-q4km      "/mnt/ai/models/gguf/dirk-9b/release/Dirk-Qwen3.8-9B-Q4_K_M.gguf" V1
run q27-iq2xxs       "/mnt/newvolume/models/Qwen3.8-27B-UD-IQ2_XXS.gguf" V0
run q27-iq2xxs       "/mnt/newvolume/models/Qwen3.8-27B-UD-IQ2_XXS.gguf" V1
run gemma4-q8        "/mnt/newvolume/models/gemma4-e4b-hf-fc-q8_0.gguf" V1
run her9b-q4km       "/mnt/newvolume/models/Heretic-3.5-9B-NeoMax-MTP-Q4_K_M.gguf" V1
run bonsai27-q1      "/mnt/newvolume/models/Bonsai-27B-Q1_0.gguf" V1
run q27a3b-iq2m      "/mnt/newvolume/models/Qwen3.6-27B-A3B-Coder-IQ2_M.gguf" V0

# --- dual-GPU layer split (dense + MoE, small to large)
run q27-iq2xxs       "/mnt/newvolume/models/Qwen3.8-27B-UD-IQ2_XXS.gguf" BOTH
run q27-q4km         "/mnt/newvolume/models/Qwen3.8-27B-UD-Q4_K_M.gguf" BOTH
run dirk27-q4ks      "/mnt/newvolume/models/Dirk-Qwen3.8-27B-UD-Q4_K_S.gguf" BOTH
run muse30-q4kxl     "/mnt/newvolume/models/Muse-Glimmer-30B-UD-Q4_K_XL.gguf" BOTH
run nail35-a3b       "/mnt/newvolume/models/Nail-Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf" BOTH
run turbo27-q4km     "/mnt/newvolume/models/Qwen3.8-27B-TurboFCFusion-735-882-Here-Uncen-NEO-CODER-MAX-MTP-Q4_K_M(1).gguf" BOTH
run q27a3b-iq2m      "/mnt/newvolume/models/Qwen3.6-27B-A3B-Coder-IQ2_M.gguf" BOTH
echo "ALL DONE"
