#!/bin/bash
# Step A of the recovery: put the truncating proxy in the path and bring the reindex workspace back up.
#   - proxy as a user unit on :8097 with Restart=on-failure (survives for multi-day runs)
#   - embedding server restarted with 4 slots (n_ctx 8192 = 4 x the model's native 2048 window)
#   - reindex .env -> proxy, then a GRACEFUL restart so storages flush (that also fills the
#     entity vectors that could not be written while the flush was failing)
# Does NOT resume processing yet - that is step B, after the integrity check below.
set -u
WD=/home/jamesontb/reindex-work
LOG=/home/jamesontb/benchmarks
EMB=/home/jamesontb/models/nomic-embed-text-v1.5-q8_0.gguf

echo "=== 1. embedding server: 4 slots x 2048-token window, ubatch 8192 ==="
for p in $(pgrep -f 'llama-server --port 8096'); do kill -TERM "$p" 2>/dev/null; done
sleep 4
setsid llama-server --port 8096 --model "$EMB" --embeddings --pooling mean \
  --n-gpu-layers 99 --ctx-size 8192 --batch-size 8192 --ubatch-size 8192 --parallel 4 \
  -dev Vulkan1 --no-webui > "$LOG/nvim-resume-embed3.log" 2>&1 &
for i in $(seq 1 45); do curl -s -m 2 http://127.0.0.1:8096/health 2>/dev/null | grep -q '"ok"' && break; sleep 2; done
echo "  health: $(curl -s -m 5 http://127.0.0.1:8096/health)"
curl -s -m 5 http://127.0.0.1:8096/props 2>/dev/null | python3 -c "
import json,sys; d=json.load(sys.stdin)
print('  slots:', d.get('total_slots'), '| n_ctx per slot:', d.get('default_generation_settings',{}).get('n_ctx'))"

echo "=== 2. truncating proxy as a user unit ==="
systemctl --user daemon-reload
systemctl --user enable --now embed-truncate-proxy 2>&1 | tail -2
sleep 3
echo "  unit: $(systemctl --user is-active embed-truncate-proxy) / $(systemctl --user is-enabled embed-truncate-proxy)"
echo "  proxy health: $(curl -s -m 5 http://127.0.0.1:8097/health)"

echo "=== 3. point the reindex workspace's embeddings at the proxy ==="
cp -a $WD/.env $WD/.env.pre-proxy-bak
sed -i "s|^EMBEDDING_BINDING_HOST=.*|EMBEDDING_BINDING_HOST=http://127.0.0.1:8097/v1|" $WD/.env
grep -E '^(EMBEDDING_BINDING_HOST|EMBEDDING_BATCH_NUM|LLM_BINDING_HOST|MAX_ASYNC)=' $WD/.env | sed 's/^/  /'

echo "=== 4. graceful restart of the reindex LightRAG (flushes storages) ==="
for p in $(pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work'); do kill -TERM "$p" 2>/dev/null; done
for i in $(seq 1 40); do pgrep -f 'lightrag-server --working-dir /home/jamesontb/reindex-work' >/dev/null || break; sleep 2; done
echo "  shutdown flush result:"
grep -aE 'finalized|flush|error|Traceback' $LOG/nvim-resume-server.log | tail -4 | sed 's/^/    /' | cut -c1-150
sleep 3
( cd $WD && setsid lightrag-server --working-dir $WD --input-dir /home/jamesontb/lightrag-server/inputs/__parsed__ --port 9626 > $LOG/nvim-resume-server2.log 2>&1 & )
for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:9626/health 2>/dev/null | grep -q healthy && break; sleep 3; done
echo "  9626: $(curl -s -m 8 http://127.0.0.1:9626/health | head -c 90)"

echo "=== 5. integrity check: do all graph entities now have vectors? ==="
python3 - <<'PY'
import json, re
WD = '/home/jamesontb/reindex-work'
vdb = json.load(open(f'{WD}/vdb_entities.json'))
recs = vdb.get('data') or []
graph = open(f'{WD}/graph_chunk_entity_relation.graphml', errors='ignore').read()
gids = re.findall(r'<data key="d0">(.*?)</data>', graph)
print(f'  vdb_entities records      : {len(recs)}')
print(f'  graphml nodes (entities)  : {len(gids)}')
have = {r.get('__id__') for r in recs}
missing = [g for g in gids if g not in have]
print(f'  entities WITHOUT vectors  : {len(missing)}')
for m in missing[:5]:
    print(f'    {m[:60]}')
PY
echo "=== 6. truncation log (should be empty until processing resumes) ==="
tail -3 "$LOG/embed-truncate.log" 2>/dev/null || echo "  (none yet)"
