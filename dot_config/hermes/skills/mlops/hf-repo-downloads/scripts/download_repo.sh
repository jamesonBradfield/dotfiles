#!/bin/bash
# Usage: bash download_repo.sh REPO_ID DEST_DIR [WORKERS] [RATE_MiB] [FILTER] [MAXTIME]
#   REPO_ID  e.g. LuffyTheFox/Qwen3.6-35B-A3B-Uncensored-Genesis-Hermes-V7-GGUF
#   DEST_DIR e.g. /f/models/safe-tensors/MyModel  (MSYS path OK for cd; output uses relative paths)
#   WORKERS  number of parallel streams (default 3)
#   RATE_MiB per-stream cap in MiB/s, curl syntax (default 10M -> 30 MiB/s aggregate; 0 = unlimited)
#   FILTER   optional grep -E pattern to select files (empty = all). Anchor at line START (^) only.
#   MAXTIME  seconds per connection (default 180). Rotation dodge for HF CDN long-connection
#            throttling: curl exits rc=28 after MAXTIME, the until loop retries, -C - resumes.
#
# Verified on Windows/MSYS (git-bash). Design notes:
# - Native curl cannot write MSYS absolute paths (-o /f/...) -> exit 23. cd into DEST, use relative -o.
# - Python stdout redirected to file can inject CRLF -> tr -d '\r' before parsing.
# - Resume: curl -C - ; retry-forever until loop; skip files whose size already matches.
# - curl exit 33 = HTTP 416 (range satisfied) = file complete -> success.
# - Greedy least-loaded worker packing (round-robin strands big files -> slow tail).
# - HF CDN single-connection ceiling ~21-24 MB/s here: use parallel streams, not a bigger cap.
# - HF CDN throttles LONG-LIVED connections to ~0.1-4 MiB/s without failing them; --max-time
#   rotation forces a fresh connection every MAXTIME s (observed 2026-08-10: without it, a
#   37 GB file stalls at ~1 MiB/s indefinitely; with it, bursts restore to full speed).
# - Byte-exact size does NOT prove integrity: verify sha256 (X-Linked-ETag) before consuming
#   a download that feeds quantize/convert/bench (see verify_repair.py).
set -u
REPO="${1:?REPO_ID required}"
DEST="${2:?DEST_DIR required}"
WORKERS="${3:-3}"
RATE="${4:-10M}"
FILTER="${5:-}"
MAXTIME="${6:-180}"
LIST="/tmp/hf_$(basename "$REPO").tsv"

mkdir -p "$DEST"
cd "$DEST" || exit 1

echo "[$(date '+%F %T')] fetching file list for $REPO..."
curl -s "https://huggingface.co/api/models/$REPO/tree/main?recursive=true&expand=true" | python -c "
import json,sys
d=json.load(sys.stdin)
for f in d:
    if f['type']=='file':
        print(f\"{f['path']}\t{f.get('size',0)}\")
" > "$LIST"
tr -d '\r' < "$LIST" > "$LIST.clean" && mv "$LIST.clean" "$LIST"
if [ -n "$FILTER" ]; then
    grep -E "$FILTER" "$LIST" > "$LIST.f" || { echo "[$(date '+%F %T')] ERROR: filter matched nothing - aborting"; rm -f "$LIST.f"; exit 1; }
    mv "$LIST.f" "$LIST"
    echo "[$(date '+%F %T')] filter '$FILTER' applied"
fi

total_want=0
while IFS=$'\t' read -r f want; do
    [ -z "$f" ] && continue
    total_want=$((total_want + want))
done < "$LIST"
echo "[$(date '+%F %T')] total: $((total_want/1000000000)) GB, $WORKERS workers x $RATE"

# sort by size desc, then greedy-pack onto least-loaded worker for balance
rm -f "$LIST".w*
sort -t$'\t' -k2 -rn "$LIST" | awk -v w="$WORKERS" -v p="$LIST" '
{ mi=0; mn=999999999999; for (i=0;i<w;i++) if (load[i]<mn) {mn=load[i]; mi=i}
  print > (p ".w" mi); load[mi]+=$2 }'

dl_worker() {
    local w="$1"
    while IFS=$'\t' read -r f want; do
        [ -z "$f" ] && continue
        mkdir -p "$(dirname "$f")"
        url="https://huggingface.co/$REPO/resolve/main/$f"
        if [ -f "$f" ]; then
            have=$(stat -c%s "$f" 2>/dev/null || echo 0)
            if [ "$have" -eq "$want" ] && [ "$want" -gt 0 ]; then
                echo "[w$w] skip (complete): $f"
                continue
            fi
            echo "[w$w] resuming $f at $have / $want"
        else
            echo "[w$w] starting $f ($want bytes)"
        fi
        until curl -L --fail --silent --show-error -C - --max-time "$MAXTIME" --limit-rate "$RATE" -o "$f" "$url"; do
            code=$?
            if [ $code -eq 33 ]; then
                echo "[w$w] 416 - file complete: $f"
                break
            fi
            echo "[w$w] !!! curl exit $code on $f, retrying in 5s"
            sleep 5
        done
        echo "[w$w] done: $f ($(stat -c%s "$f") bytes)"
    done < "$LIST.w$w"
}

for w in $(seq 0 $((WORKERS-1))); do
    dl_worker "$w" &
done
wait

echo "[$(date '+%F %T')] ALL DOWNLOADS COMPLETE"
echo "[$(date '+%F %T')] NOTE: verify sha256 (X-Linked-ETag) before consuming: python verify_repair.py verify <file> <resolve_url> <expected_sha>"
