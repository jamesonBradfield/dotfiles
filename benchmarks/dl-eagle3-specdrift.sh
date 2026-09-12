#!/bin/bash
# Pull the second EAGLE3 draft candidate (0.2B, safetensors) - whole repo, it is tiny.
# Note: safetensors needs a GGUF conversion for llama.cpp; this just gets the bytes.
set -u
export HF_HOME=/mnt/newvolume/hf-home
export HF_HUB_CACHE=$HF_HOME/hub
DEST=/mnt/newvolume/models/eagle3-specdrift
LOG=/home/jamesontb/benchmarks/dl-eagle3-specdrift.log
mkdir -p "$HF_HOME" "$HF_HUB_CACHE" "$DEST"
{
  echo "=== $(date '+%F %T') Dogacel/specdrift-qwen3.6-35b-a3b-eagle3 -> $DEST"
} | tee "$LOG"
hf download Dogacel/specdrift-qwen3.6-35b-a3b-eagle3 --local-dir "$DEST" 2>&1 | tee -a "$LOG"
{
  echo "=== $(date '+%F %T') finished"
  ls -lh "$DEST"
  echo "--- config (architecture tells us if it is a real eagle3 head):"
  head -c 900 "$DEST/config.json" 2>/dev/null
} | tee -a "$LOG"
