#!/usr/bin/env bash
# run_ablation.sh — Sequential ablation launcher with resume support.
#
# Reads a matrix.json manifest produced by generate_ablation_matrix.py,
# runs each cell's training script sequentially on a single AMD ROCm GPU,
# and maintains a completion_manifest.json for resumability.
#
# Usage:
#   bash run_ablation.sh \
#     --matrix matrix.json \
#     --script-dir ./ablation_scripts/ \
#     --gpu 0 \
#     [--dry-run]
#
# Each cell's script is expected at:
#   <script-dir>/<cell_id>.sh  OR  <script-dir>/<cell_id>.py
#
# Outputs per cell:
#   <output_dir>/<cell_id>/run.log        — merged stdout+stderr
#   <output_dir>/<cell_id>/metrics.jsonl   — written by the training script itself
#
# The completion manifest tracks:
#   { "cell_id": { "status": "completed"|"failed", "elapsed_s": ..., "exit_code": ... } }

set -euo pipefail

# ── Defaults ──────────────────────────────────────────────────────────────────
MATRIX=""
SCRIPT_DIR=""
GPU="0"
DRY_RUN=false

# ── Parse args ────────────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --matrix)      MATRIX="$2";     shift 2 ;;
    --script-dir)  SCRIPT_DIR="$2"; shift 2 ;;
    --gpu)         GPU="$2";        shift 2 ;;
    --dry-run)     DRY_RUN=true;    shift   ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 1
      ;;
  esac
done

if [[ -z "$MATRIX" || -z "$SCRIPT_DIR" ]]; then
  echo "Usage: run_ablation.sh --matrix <matrix.json> --script-dir <dir> [--gpu N] [--dry-run]" >&2
  exit 1
fi

if ! command -v jq &>/dev/null; then
  echo "ERROR: jq is required. Install with: sudo apt-get install jq" >&2
  exit 1
fi

# ── Read manifest ─────────────────────────────────────────────────────────────
OUTPUT_DIR=$(jq -r '.meta.output_dir' "$MATRIX")
TOTAL_RUNS=$(jq -r '.meta.total_runs' "$MATRIX")
CELL_IDS=$(jq -r '.cells[].cell_id' "$MATRIX")

COMPLETION_MANIFEST="${OUTPUT_DIR}/completion_manifest.json"

# Initialise completion manifest if absent
if [[ ! -f "$COMPLETION_MANIFEST" ]]; then
  mkdir -p "$OUTPUT_DIR"
  echo '{}' > "$COMPLETION_MANIFEST"
fi

echo "═══════════════════════════════════════════════════════════════"
echo "  Ablation Runner"
echo "  Matrix:     $MATRIX"
echo "  Script dir: $SCRIPT_DIR"
echo "  GPU:        $GPU (HIP_VISIBLE_DEVICES)"
echo "  Output:     $OUTPUT_DIR"
echo "  Total runs: $TOTAL_RUNS"
echo "═══════════════════════════════════════════════════════════════"

# ── Run loop ──────────────────────────────────────────────────────────────────
RUN_INDEX=0
SKIPPED=0
SUCCEEDED=0
FAILED=0

for CELL_ID in $CELL_IDS; do
  RUN_INDEX=$((RUN_INDEX + 1))

  # ── Check for resume ──
  EXISTING_STATUS=$(jq -r --arg cid "$CELL_ID" '.[$cid].status // "pending"' "$COMPLETION_MANIFEST")
  if [[ "$EXISTING_STATUS" == "completed" ]]; then
    echo "[${RUN_INDEX}/${TOTAL_RUNS}] SKIP (already completed): $CELL_ID"
    SKIPPED=$((SKIPPED + 1))
    continue
  fi

  # ── Locate the script ──
  SCRIPT=""
  for ext in sh py; do
    candidate="${SCRIPT_DIR}/${CELL_ID}.${ext}"
    if [[ -f "$candidate" ]]; then
      SCRIPT="$candidate"
      break
    fi
  done

  if [[ -z "$SCRIPT" ]]; then
    echo "[${RUN_INDEX}/${TOTAL_RUNS}] ERROR: no script found for $CELL_ID in $SCRIPT_DIR" >&2
    # Record failure
    jq --arg cid "$CELL_ID" --arg st "missing_script" \
      '. + {($cid): {"status": $st, "elapsed_s": 0, "exit_code": -1}}' \
      "$COMPLETION_MANIFEST" > "${COMPLETION_MANIFEST}.tmp" \
      && mv "${COMPLETION_MANIFEST}.tmp" "$COMPLETION_MANIFEST"
    FAILED=$((FAILED + 1))
    continue
  fi

  # ── Prepare output directory ──
  CELL_OUTPUT="${OUTPUT_DIR}/${CELL_ID}"
  mkdir -p "$CELL_OUTPUT"
  LOG_FILE="${CELL_OUTPUT}/run.log"

  echo "[${RUN_INDEX}/${TOTAL_RUNS}] RUNNING: $CELL_ID"
  echo "  Script: $SCRIPT"
  echo "  Log:    $LOG_FILE"

  if $DRY_RUN; then
    echo "  (dry-run — skipping execution)"
    continue
  fi

  # ── Execute ──
  START_TS=$(date +%s)
  EXIT_CODE=0

  # Use HIP_VISIBLE_DEVICES for AMD ROCm GPUs
  env HIP_VISIBLE_DEVICES="$GPU" \
    bash -c "
      if [[ '$SCRIPT' == *.py ]]; then
        python '$SCRIPT' 2>&1
      else
        bash '$SCRIPT' 2>&1
      fi
    " > "$LOG_FILE" 2>&1 || EXIT_CODE=$?

  END_TS=$(date +%s)
  ELAPSED=$((END_TS - START_TS))

  if [[ $EXIT_CODE -eq 0 ]]; then
    STATUS="completed"
    SUCCEEDED=$((SUCCEEDED + 1))
    echo "  ✓ Completed in ${ELAPSED}s"
  else
    STATUS="failed"
    FAILED=$((FAILED + 1))
    echo "  ✗ Failed (exit $EXIT_CODE) after ${ELAPSED}s"
  fi

  # ── Update completion manifest ──
  jq --arg cid "$CELL_ID" \
     --arg st "$STATUS" \
     --argjson ec "$EXIT_CODE" \
     --argjson el "$ELAPSED" \
     '. + {($cid): {"status": $st, "elapsed_s": $el, "exit_code": $ec}}' \
     "$COMPLETION_MANIFEST" > "${COMPLETION_MANIFEST}.tmp" \
    && mv "${COMPLETION_MANIFEST}.tmp" "$COMPLETION_MANIFEST"

done

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "═══════════════════════════════════════════════════════════════"
echo "  Ablation Run Complete"
echo "  Succeeded: $SUCCEEDED"
echo "  Failed:    $FAILED"
echo "  Skipped:   $SKIPPED (previously completed)"
echo "  Manifest:  $COMPLETION_MANIFEST"
echo "═══════════════════════════════════════════════════════════════"
