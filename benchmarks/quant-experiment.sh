#!/bin/bash
# Quant/engine matrix for the LightRAG extraction workload.
#
# WHY -p 6144: this llama-bench has NO -c/--ctx-size - it derives n_ctx from (n_prompt + n_gen + n_depth),
# and it measures decode AT THAT DEPTH. Extraction runs ~6.4K-token prompts, so benching at the default
# -p 512 measures decode at 640-token depth and overstates throughput by a lot. -p 6144 = the real profile.
#
# SAFETY: refuses to run while the reindex pipeline is busy (benching next to a resident extractor
# spills into GTT and produces garbage with no error). Pass --force to override.
set -u
FORK=/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin
BENCH=$FORK/llama-bench
OUT=/home/jamesontb/benchmarks/quant-experiment.csv
RAW=$OUT.raw
FORCE=${1:-}

M_FP4=/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-Genesis-V7-ROCMFP4_FAST.gguf
M_Q2=/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-Genesis-V7-Q2_0_ROCMFPX.gguf
M_HC=/mnt/nvme/models/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-IQ2_M.gguf
M_2507=/home/jamesontb/Downloads/Qwen3-30B-A3B-Instruct-2507-UD-IQ2_XXS.gguf
COMMON="-p 6144 -n 128 -r 3 -ngl 99 -fa on"     # no -c: not a flag in this build

echo "=== guards ==="
busy=$(curl -s -m 10 http://127.0.0.1:9626/documents/pipeline_status 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("busy"))' 2>/dev/null)
echo "  reindex pipeline busy: ${busy:-unknown}"
if [ "$busy" = "True" ] && [ "$FORCE" != "--force" ]; then
  echo "  REFUSING: stop the ingest first (bash ~/benchmarks/abort-nvim.sh) or pass --force."; exit 1
fi
for f in "$M_FP4" "$M_Q2" "$M_HC" "$M_2507"; do [ -f "$f" ] || { echo "  MISSING $f"; exit 1; }; done
echo "  killing resident llama-server (spill hazard)"
pkill -x llama-server 2>/dev/null; sleep 6; echo "  resident: $(pgrep -x llama-server | wc -l)"
for c in 1 2; do echo "  card$c VRAM: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done

: > "$RAW"
run() {
  local label="$1"; shift
  echo; echo "=== $label  [$(date '+%H:%M:%S')]"
  echo "### $label" >> "$RAW"
  "$BENCH" "$@" $COMMON 2>&1 | tail -4 | tee -a "$RAW"
  # per-card VRAM right after the run = evidence for spill vs clean fit
  for c in 1 2; do echo "    card$c after: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB" | tee -a "$RAW"; done
}

echo "=== A. the engines we run now, per card ==="
run "A1 HauhauCS IQ2_M on MI25"    -m "$M_HC"   -dev Vulkan1
run "A2 2507 IQ2_XXS on 7700XT"    -m "$M_2507" -dev Vulkan0

echo "=== B. Genesis 35B-A3B, per format per card ==="
run "B1 Genesis Q2_0_ROCMFPX on MI25"    -m "$M_Q2" -dev Vulkan1
run "B2 Genesis Q2_0_ROCMFPX on 7700XT"  -m "$M_Q2" -dev Vulkan0
run "B3 HauhauCS IQ2_M on 7700XT"        -m "$M_HC" -dev Vulkan0
run "B4 Genesis ROCMFP4_FAST dual ts 4,14" -m "$M_FP4" -dev Vulkan0,Vulkan1 -sm layer -ts 4,14 -ctk q8_0 -ctv q8_0

echo; echo "=== done $(date '+%H:%M:%S') ==="
