#!/bin/bash
# Build llama-quantize from the ROCmFPX fork on Linux (the piece that can emit ROCMFP4/ROCMFPX types).
#   - separate build dir: does NOT touch build-linux-vk (the validated server build)
#   - GGML_VULKAN=OFF: the quantizer is a CPU tool and does not need the Vulkan backend or shader gen
#   - inherits the fork's custom ggml types via ggml-base (rocmfp4.c lives there)
# Run: bash /home/jamesontb/benchmarks/build-fork-quantize.sh
set -uo pipefail
SRC=/mnt/newvolume/AI/llama-rocmfpx
BD=$SRC/build-quantize
LOG=/home/jamesontb/benchmarks/fork-quantize-build.log
JOBS=${JOBS:-20}

cd "$SRC"
{
  echo "=== $(date '+%F %T') fork quantize build"
  echo "  branch : $(git rev-parse --abbrev-ref HEAD)"
  echo "  commit : $(git log --oneline -1)"
  echo "  worktree dirty files: $(git status --porcelain | wc -l)"
  echo "  jobs   : $JOBS of $(nproc) cores"

  echo "=== configure -> $BD"
  cmake -B "$BD" -S . \
    -DCMAKE_BUILD_TYPE=Release \
    -DGGML_VULKAN=OFF -DGGML_HIP=OFF -DGGML_CUDA=OFF \
    -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
    -DLLAMA_CURL=OFF 2>&1 | tail -15

  echo "=== build target llama-quantize (-j $JOBS)"
  time cmake --build "$BD" --target llama-quantize -j "$JOBS" 2>&1 | tail -25

  Q=$BD/bin/llama-quantize
  echo "=== verify"
  if [ -x "$Q" ]; then
    echo "  binary: $Q ($(stat -c%s "$Q") bytes)"
    HITS=$("$Q" --help 2>&1 | grep -ciE 'rocmfp|rocmfpx')
    echo "  rocmfp/rocmfpx mentions in --help: $HITS"
    echo "  --- weight types it can emit (TurboQuant KV types are runtime-only, so absent here by design):"
    "$Q" --help 2>&1 | grep -iE 'rocmfp' | head -12
  else
    echo "  BUILD FAILED - no binary at $Q"
  fi
  echo "=== done $(date '+%F %T')"
} 2>&1 | tee "$LOG"
