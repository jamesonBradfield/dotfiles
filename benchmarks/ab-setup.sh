#!/bin/bash
# Fair retrieval A/B: BOTH servers answer with the same LLM (llama-swap's Dirk 9B), same queries,
# same mode — so the only variable is the workspace (original 9B extraction vs HauhauCS re-extract).
set -u
WD=/home/jamesontb/reindex-work
cp -a $WD/.env $WD/.env.ab-bak 2>/dev/null
sed -i -e "s|^LLM_BINDING_HOST=.*|LLM_BINDING_HOST=http://127.0.0.1:8080/v1|" \
       -e "s|^LLM_MODEL=.*|LLM_MODEL=Dirk-Qwen3.8-9B-Q4_K_M|" $WD/.env
echo "=== reindex .env now:"; grep -E '^(LLM_BINDING_HOST|LLM_MODEL|EMBEDDING_BINDING_HOST|PORT)=' $WD/.env | sed 's/^/  /'

echo "=== restarting reindexed LightRAG (9626) with the shared LLM"
for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do kill -TERM "$p" 2>/dev/null; done
sleep 6
for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do kill -KILL "$p" 2>/dev/null; done
( cd $WD && setsid lightrag-server --working-dir $WD --input-dir /home/jamesontb/lightrag-server/inputs/__parsed__ --port 9626 > /home/jamesontb/benchmarks/reindex-server-ab.log 2>&1 & )
for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:9626/health >/dev/null 2>&1 && break; sleep 3; done
echo "  9626: $(curl -s -m 5 http://127.0.0.1:9626/health >/dev/null 2>&1 && echo up || echo DOWN)"

echo "=== warming both (llama-swap loads Dirk for production; shared for reindexed)"
curl -s -m 300 -X POST http://127.0.0.1:9621/query -H 'Content-Type: application/json' \
  -d '{"query":"warmup","mode":"mix","only_need_context":true}' -o /dev/null -w '  prod warmup  http=%{http_code} t=%{time_total}s\n'
curl -s -m 300 -X POST http://127.0.0.1:9626/query -H 'Content-Type: application/json' \
  -d '{"query":"warmup","mode":"mix","only_need_context":true}' -o /dev/null -w '  reidx warmup http=%{http_code} t=%{time_total}s\n'
