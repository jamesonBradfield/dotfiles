#!/bin/bash
# Restore the production tiers after the nvim ingestion run is finished.
#  - reverts lightrag's .env from the extraction rig (:8095/:8096) back to llama-swap (:8080)
#  - starts llama-swap + lightrag
#  - runs the stack smoke tests
set -u
ENV=/home/jamesontb/lightrag-server/.env
BK=$ENV.llamaswap-bak

if [ -f "$BK" ]; then
  cp -a "$ENV" "$ENV.rig-run-bak-$(date +%Y%m%d-%H%M%S)"
  cp -a "$BK" "$ENV"
  echo "=== .env reverted to llama-swap endpoints:"
  grep -E '^(LLM_BINDING_HOST|LLM_MODEL|LLM_TIMEOUT|EMBEDDING_BINDING_HOST)=' "$ENV" | sed 's/^/  /'
else
  echo "=== no $BK found - .env left as-is (was it ever repointed?)"
fi

echo "=== starting services"
systemctl --user start llama-swap lightrag
sleep 6
echo "  llama-swap: $(systemctl --user is-active llama-swap) | lightrag: $(systemctl --user is-active lightrag)"

echo "=== smoke tests"
printf "  :8080 models  -> "; curl -s -m 60 http://127.0.0.1:8080/v1/models | head -c 150; echo
printf "  :9621 health  -> "; curl -s -m 10 http://127.0.0.1:9621/health | python3 -c "
import json,sys
d=json.load(sys.stdin); c=d.get('configuration',{})
print(d.get('status'), '| llm:', c.get('llm_model'), 'at', c.get('llm_binding_host'))" 2>/dev/null || echo "DOWN"
printf "  resident llama-server: "; pgrep -x llama-server | wc -l
echo "  (0 is correct - llama-swap loads lazily on the first request)"
