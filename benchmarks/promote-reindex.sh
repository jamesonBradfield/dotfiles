#!/bin/bash
# Promote the reindexed workspace into production LightRAG.
# Safety: full tar backup first, service stopped during the swap, verification + rollback printed.
# Run: bash /home/jamesontb/benchmarks/promote-reindex.sh
set -euo pipefail
PROD=/home/jamesontb/lightrag-server
SRC=/home/jamesontb/reindex-work
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP=/home/jamesontb/lightrag-backup-$STAMP.tgz

echo "=== 1. backup current production storage -> $BACKUP"
tar -czf "$BACKUP" -C "$PROD" \
  kv_store_doc_status.json kv_store_full_docs.json kv_store_text_chunks.json \
  kv_store_entity_chunks.json kv_store_relation_chunks.json kv_store_full_entities.json \
  kv_store_full_relations.json vdb_chunks.json graph_chunk_entity_relation.graphml 2>/dev/null
ls -lh "$BACKUP" | awk '{print "   ", $5, $9}'

echo "=== 2. stop production LightRAG"
systemctl --user stop lightrag
sleep 3
systemctl --user is-active lightrag || echo "   (stopped)"

echo "=== 3. swap in the reindexed storage"
for f in kv_store_doc_status.json kv_store_full_docs.json kv_store_text_chunks.json \
         kv_store_entity_chunks.json kv_store_relation_chunks.json kv_store_full_entities.json \
         kv_store_full_relations.json vdb_chunks.json graph_chunk_entity_relation.graphml; do
  if [ -f "$SRC/$f" ]; then
    cp -f "$SRC/$f" "$PROD/$f"
    printf "   %-42s %s bytes\n" "$f" "$(stat -c%s "$PROD/$f")"
  else
    echo "   MISSING in reindex copy: $f"
  fi
done

echo "=== 4. drop the stale LLM response cache (old 9B extractions)"
rm -f "$PROD/kv_store_llm_response_cache.json" && echo "   removed" || true

echo "=== 5. start production LightRAG"
systemctl --user start lightrag
for i in $(seq 1 60); do curl -s -m 3 http://127.0.0.1:9621/health >/dev/null 2>&1 && break; sleep 3; done
systemctl --user is-active lightrag
curl -s -m 20 http://127.0.0.1:9621/documents/status_counts; echo

echo "=== 6. verification query"
curl -s -m 240 -X POST http://127.0.0.1:9621/query -H 'Content-Type: application/json' \
  -d '{"query":"How do I set up undo and redo with UndoRedo?","mode":"mix","only_need_context":true}' \
  -o /tmp/post-promote.json
python3 - <<'EOF'
import json, re
d = json.load(open('/tmp/post-promote.json'))
t = d.get('response') or ''
print(f"   context chars={len(t)}  entities={len(re.findall(r'\"entity\"\\s*:', t))}  relations={len(re.findall(r'\"entity1\"\\s*:', t))}")
print(f"   refs: {', '.join((x.get('file_path') or '') for x in (d.get('references') or [])[:5])}")
EOF

cat <<TIP

Promoted. If anything looks wrong, roll back with:
  systemctl --user stop lightrag
  tar -xzf $BACKUP -C $PROD
  rm -f $PROD/kv_store_llm_response_cache.json
  systemctl --user start lightrag

The reindexed workspace stays untouched at $SRC (nothing was moved, only copied),
so you can re-promote or compare again at any time.
TIP
