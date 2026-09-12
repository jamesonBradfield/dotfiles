#!/bin/bash
# Reindex prep: snapshot the production LightRAG workspace into /home/jamesontb/reindex-work,
# then bring up dedicated extractor (HauhauCS Q4_K_M, dual-GPU), embed server, and a LightRAG
# server pointed at the COPY. Production (9621) is never touched.
set -u
SRC=/home/jamesontb/lightrag-server
WD=/home/jamesontb/reindex-work
LOG=/home/jamesontb/benchmarks
MODEL=/mnt/nvme/models/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf
EMB=/home/jamesontb/models/nomic-embed-text-v1.5-q8_0.gguf
LLMPORT=8098; EMBPORT=8096; PORT=9626

[ -f "$MODEL" ] || { echo "FATAL: model not found: $MODEL"; exit 1; }
[ -f "$EMB" ]   || { echo "FATAL: embed model not found: $EMB"; exit 1; }

# 0. kill any leftovers from earlier runs
for p in $(pgrep -f "llama-server --port $LLMPORT") $(pgrep -f "llama-server --port $EMBPORT") $(pgrep -f "lightrag-server --working-dir $WD"); do
  kill -TERM "$p" 2>/dev/null; done
sleep 3

# 1. snapshot storage (deliberately NOT the 64MB llm_response_cache -> fresh extractions)
#    RESUME-SAFE: if the reindex workspace already holds storage, keep it. Re-copying from
#    production here would silently discard every doc the run has already re-indexed.
mkdir -p "$WD"
if [ -f "$WD/kv_store_doc_status.json" ]; then
  echo "[prep] RESUME: existing reindex workspace kept ($(ls "$WD"/kv_store_*.json 2>/dev/null | wc -l) storage files) — not re-copying from production"
else
  for f in "$SRC"/kv_store_*.json "$SRC"/vdb_chunks.json "$SRC"/graph_chunk_entity_relation.graphml; do
    case "$f" in *llm_response_cache*) continue;; esac
    cp -f "$f" "$WD/" 2>/dev/null
  done
  echo "[prep] fresh snapshot: $(ls "$WD" | wc -l) files, $(du -sh "$WD" | cut -f1)"
fi

# 2. reindex .env (derive from production, override endpoints + cache)
sed -e "s|^PORT=.*|PORT=$PORT|" \
    -e "s|^LLM_BINDING_HOST=.*|LLM_BINDING_HOST=http://127.0.0.1:$LLMPORT/v1|" \
    -e "s|^EMBEDDING_BINDING_HOST=.*|EMBEDDING_BINDING_HOST=http://127.0.0.1:$EMBPORT/v1|" \
    -e "s|^LLM_MODEL=.*|LLM_MODEL=hauhau-35b-a3b-extract|" \
    -e "s|^MAX_ASYNC=.*|MAX_ASYNC=2|" \
    "$SRC/.env" > "$WD/.env"
for kv in "ENABLE_LLM_CACHE=false" "ENABLE_LLM_CACHE_FOR_EXTRACT=false" "LLM_TIMEOUT=1800" "EMBEDDING_TIMEOUT=180"; do
  k="${kv%%=*}"
  if grep -q "^$k=" "$WD/.env"; then sed -i "s|^$k=.*|$kv|" "$WD/.env"; else echo "$kv" >> "$WD/.env"; fi
done
echo "[prep] env: $(grep -cE '^(PORT|LLM_BINDING_HOST|EMBEDDING_BINDING_HOST|ENABLE_LLM_CACHE|MAX_ASYNC)=' "$WD/.env") overrides written"

# 3. embed server first (7700XT), extractor second (both cards, split adapts to free VRAM)
setsid llama-server --port $EMBPORT --model "$EMB" --embeddings --pooling mean \
  --n-gpu-layers 99 --batch-size 4096 --ubatch-size 4096 -dev Vulkan0 --no-webui \
  > "$LOG/reindex-embed.log" 2>&1 &
for i in $(seq 1 60); do curl -s -m 2 "http://127.0.0.1:$EMBPORT/health" >/dev/null 2>&1 && break; sleep 2; done
echo "[prep] embed server: $(curl -s -m 3 http://127.0.0.1:$EMBPORT/health 2>/dev/null || echo DOWN)"

setsid llama-server --port $LLMPORT --model "$MODEL" --flash-attn on --n-gpu-layers 99 \
  --ctx-size 32768 --parallel 2 --no-webui -dev Vulkan0,Vulkan1 -sm layer --jinja --n-predict 4096 \
  --chat-template-kwargs '{"enable_thinking":false}' > "$LOG/reindex-llm.log" 2>&1 &
for i in $(seq 1 180); do grep -q 'model loaded' "$LOG/reindex-llm.log" 2>/dev/null && break; sleep 5; done
grep -q 'model loaded' "$LOG/reindex-llm.log" && echo "[prep] extractor: UP" || { echo "[prep] extractor FAILED:"; tail -5 "$LOG/reindex-llm.log"; exit 1; }
grep -E 'VRAM|offloaded|assigned' "$LOG/reindex-llm.log" | tail -4

# 4. LightRAG on the copy (cwd = workspace: relative file_path resolution depends on it)
( cd "$WD" && setsid lightrag-server --working-dir "$WD" \
    --input-dir "$SRC/inputs/__parsed__" --port $PORT > "$LOG/reindex-server.log" 2>&1 & )
for i in $(seq 1 90); do curl -s -m 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && break; sleep 2; done
echo "[prep] lightrag on $PORT: $(curl -s -m 5 http://127.0.0.1:$PORT/health 2>/dev/null || echo DOWN)"
curl -s -m 10 "http://127.0.0.1:$PORT/documents/status_counts" 2>/dev/null; echo
echo "[prep] DONE"
