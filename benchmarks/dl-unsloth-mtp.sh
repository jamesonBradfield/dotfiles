#!/bin/bash
# Pull Unsloth's native-MTP 35B-A3B in stock GGUF (11.8 GB IQ2_XXS).
# CRITICAL: HF_HOME/HF_HUB_CACHE are redirected to /mnt/newvolume - /home has only ~13 GB free
# and the ingest workspace (json stores + graphml) lives there.
set -u
export HF_HOME=/mnt/newvolume/hf-home
export HF_HUB_CACHE=$HF_HOME/hub
export HF_HUB_DISABLE_TELEMETRY=1
DEST=/mnt/newvolume/models/mtp
LOG=/home/jamesontb/benchmarks/dl-unsloth-mtp.log
mkdir -p "$HF_HOME" "$HF_HUB_CACHE" "$DEST"

{
  echo "=== $(date '+%F %T') unsloth/Qwen3.6-35B-A3B-MTP-GGUF : UD-IQ2_XXS -> $DEST"
  echo "  HF_HOME=$HF_HOME  (deliberately NOT /home)"
  df -h /mnt/newvolume | tail -1
} | tee "$LOG"

hf download unsloth/Qwen3.6-35B-A3B-MTP-GGUF --include '*UD-IQ2_XXS*' --local-dir "$DEST" 2>&1 | tee -a "$LOG"

{
  echo "=== $(date '+%F %T') finished"
  ls -lh "$DEST"
  echo "--- proving the MTP head survived the transfer:"
  python3 /home/jamesontb/benchmarks/mtp_inventory.py "$DEST"
} | tee -a "$LOG"
