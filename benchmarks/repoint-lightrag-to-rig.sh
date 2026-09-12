#!/bin/bash
# Point production LightRAG (:9621) at the EXTRACTION RIG instead of llama-swap.
#  llama-swap (:8080) cannot load any model while the extractors own both GPUs (0.25 / 4.58 GiB free),
#  so a query against it returns "No relevant context found" with llm_generated:false.
#  The rig is already OpenAI-compatible: :8095 = round-robin chat (2507 / HauhauCS), :8096 = nomic-embed.
# Reversible: the original .env is kept, and services-restore.sh puts it back.
set -u
ENV=/home/jamesontb/lightrag-server/.env
BK=$ENV.llamaswap-bak

[ -f "$BK" ] || { cp -a "$ENV" "$BK"; echo "backup: $BK"; }
[ -f "$BK" ] && echo "backup kept: $BK"

echo "=== repoint .env"
sed -i -e "s|^LLM_BINDING_HOST=.*|LLM_BINDING_HOST=http://127.0.0.1:8095/v1|" \
       -e "s|^LLM_MODEL=.*|LLM_MODEL=dual-card-extract|" \
       -e "s|^EMBEDDING_BINDING_HOST=.*|EMBEDDING_BINDING_HOST=http://127.0.0.1:8096/v1|" "$ENV"
# queries queue behind extraction generations, so give the LLM call real headroom
grep -q '^LLM_TIMEOUT=' "$ENV" && sed -i "s|^LLM_TIMEOUT=.*|LLM_TIMEOUT=900|" "$ENV" || echo 'LLM_TIMEOUT=900' >> "$ENV"
grep -E '^(HOST|PORT|LLM_BINDING_HOST|LLM_MODEL|LLM_TIMEOUT|EMBEDDING_BINDING_HOST|MAX_ASYNC)=' "$ENV" | sed 's/^/  /'

echo "=== rig reachable?"
for p in 8095 8096; do printf "  :%s %s\n" $p "$(curl -s -m 5 http://127.0.0.1:$p/health || echo DOWN)"; done

echo "=== start lightrag (llama-swap comes along via Wants=; we stop it again right after)"
systemctl --user start lightrag
for i in $(seq 1 40); do curl -s -m 3 http://127.0.0.1:9621/health >/dev/null 2>&1 && break; sleep 2; done
sleep 2
systemctl --user stop llama-swap 2>/dev/null
echo "  lightrag: $(systemctl --user is-active lightrag) | llama-swap: $(systemctl --user is-active llama-swap)"
curl -s -m 8 http://127.0.0.1:9621/health | python3 -c "
import json,sys; d=json.load(sys.stdin)
c=d.get('configuration',{})
print('  :9621 health:', d.get('status'), '| llm:', c.get('llm_binding_host'), c.get('llm_model'), '| embed:', c.get('embedding_binding_host'))" 2>/dev/null || echo "  :9621 not responding yet"
