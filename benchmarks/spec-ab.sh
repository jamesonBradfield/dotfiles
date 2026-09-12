#!/bin/bash
# Speculative-decoding A/B on the MI25, measured through /completion (raw) and the server's own
# timings. Replaces the earlier chat-based probe, which made models emit end-of-turn immediately
# (0 chars out, 1 "token" evaluated) - so nothing was measurable and MTP never generated a draft.
#
# Phases (target = Unsloth Qwen3.6-35B-A3B-UD-IQ2_XXS, stock /usr/bin/llama-server, MI25 solo):
#   P1 no speculation      baseline decode rate for this file on this card
#   P2 draft-mtp n-max 3   the shipped MTP head (intact in this file, unlike the ROCMFPX requant)
#   P3 draft-eagle3 same card
#   P4 draft-eagle3 draft on the OTHER card (-devd Vulkan0)
#   P5 Genesis Q2_0_ROCMFPX + draft-mtp (fork server) - the file whose no-MTP baseline B1 already is
#
# Each phase: 2 x 400-token raw completions, forced JSON continuation, timings from the API.
set -u
STOCK=/usr/bin/llama-server
FORK=/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server
TGT=/mnt/newvolume/models/mtp/Qwen3.6-35B-A3B-UD-IQ2_XXS.gguf
GEN=/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-Genesis-V7-Q2_0_ROCMFPX.gguf
DRAFT=/mnt/newvolume/models/eagle3/Qwen3.6-35B-A3B-Caption-Eagle3DraftModel.gguf
OUT=/home/jamesontb/benchmarks/spec-ab
PORT=8104
PROBE=/home/jamesontb/benchmarks/probe2.py

echo "=== waiting for other GPU work ==="
while pgrep -x llama-bench >/dev/null || pgrep -f '[m]tp-test-' >/dev/null; do sleep 10; done
pkill -x llama-server 2>/dev/null; sleep 4
[ -f "$DRAFT" ] || { echo "draft missing: $DRAFT"; exit 1; }

phase() {  # name, binary, model, extra flags...
  local name="$1" bin="$2" model="$3"; shift 3
  local L="$OUT.$name"
  echo; echo "=== $name  [$(date '+%H:%M:%S')]"
  pkill -x llama-server 2>/dev/null; sleep 4
  setsid "$bin" -m "$model" -dev Vulkan1 -ngl 99 -c 16384 --parallel 1 -fa on --jinja \
    --n-predict 1024 --no-webui --port $PORT "$@" > "$L" 2>&1 &
  for i in $(seq 1 120); do curl -s -m 3 "http://127.0.0.1:$PORT/health" 2>/dev/null | grep -q ok && break; sleep 3; done
  if ! curl -s -m 5 "http://127.0.0.1:$PORT/health" | grep -q ok; then
    echo "  SERVER FAILED TO COME UP - tail:"; tail -4 "$L" | sed 's/^/    /'; return 1
  fi
  python3 "$PROBE" "$PORT" 400 2
  echo "  --- speculation statistics:"
  grep -aE 'draft-(mtp|eagle3)|#acc' "$L" | tail -3 | cut -c1-160 | sed 's/^/    /'
  grep -aE 'acceptance|acc tokens' "$L" | tail -2 | sed 's/^/    /'
}

phase P1-no-spec      "$STOCK" "$TGT"
phase P2-mtp-nmax3    "$STOCK" "$TGT" --spec-type draft-mtp --spec-draft-n-max 3
phase P3-eagle3-same  "$STOCK" "$TGT" -md "$DRAFT" --spec-type draft-eagle3 -devd Vulkan1
phase P4-eagle3-other "$STOCK" "$TGT" -md "$DRAFT" --spec-type draft-eagle3 -devd Vulkan0
phase P5-genesis-mtp  "$FORK"  "$GEN" --spec-type draft-mtp --spec-draft-n-max 3

pkill -f "port $PORT" 2>/dev/null
echo; echo "=== done $(date '+%H:%M:%S'); phase logs: $OUT.* ==="
