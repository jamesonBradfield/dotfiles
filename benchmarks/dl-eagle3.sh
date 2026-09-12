#!/bin/bash
# Pull the already-trained EAGLE3 draft head for Qwen3.6-35B-A3B (Q5_K_M, ~0.5 GB).
# Cache redirected to /mnt/newvolume - /home only has ~13 GB free.
set -u
export HF_HOME=/mnt/newvolume/hf-home
export HF_HUB_CACHE=$HF_HOME/hub
DEST=/mnt/newvolume/models/eagle3
LOG=/home/jamesontb/benchmarks/dl-eagle3.log
mkdir -p "$HF_HOME" "$HF_HUB_CACHE" "$DEST"
{
  echo "=== $(date '+%F %T') EAGLE3 draft -> $DEST"
} | tee "$LOG"
hf download EntityDeletr/Qwen3.6-35B-A3B-Caption-Eagle3DraftModel-GGUF \
  --include 'Qwen3.6-35B-A3B-Caption-Eagle3DraftModel.gguf' --local-dir "$DEST" 2>&1 | tee -a "$LOG"
{
  echo "=== $(date '+%F %T') finished"
  ls -lh "$DEST"
} | tee -a "$LOG"
