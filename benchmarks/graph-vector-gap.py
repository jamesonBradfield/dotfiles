#!/usr/bin/env python3
"""Real integrity gap: graph entities (by NAME) vs entity vector records (by entity_name)."""
import json, re

WD = '/home/jamesontb/reindex-work'
vdb = json.load(open(f'{WD}/vdb_entities.json'))
recs = vdb.get('data') or []
graph = open(f'{WD}/graph_chunk_entity_relation.graphml', errors='ignore').read()

# graphml: d0 = entity_id (the entity NAME), d2 = description
names = re.findall(r'<data key="d0">(.*?)</data>', graph)
vec_names = {r.get('entity_name') for r in recs}

missing = [n for n in names if n not in vec_names]
print(f'  graph entities            : {len(names)}   (unique: {len(set(names))})')
print(f'  entity vector records     : {len(recs)}   (unique names: {len(vec_names)})')
print(f'  entities WITHOUT a vector : {len(missing)}')

# of those, how many show up in the nvim docs that are about to be reprocessed?
import collections
ec = json.load(open(f'{WD}/kv_store_entity_chunks.json'))
ch = json.load(open(f'{WD}/kv_store_text_chunks.json'))
ds = json.load(open(f'{WD}/kv_store_doc_status.json'))
failed_files = {str(v.get('file_path')) for v in ds.values() if v.get('status') == 'failed'}
chunk_is_failed = {}
for cid, rec in ch.items():
    chunk_is_failed[cid] = str(rec.get('file_path')) in failed_files

healable = 0
orphan = 0
for name in missing:
    ids = (ec.get(name) or {}).get('chunk_ids') or []
    if any(chunk_is_failed.get(c) for c in ids):
        healable += 1
    else:
        orphan += 1
print(f'    reachable by reprocessing the {len(failed_files)} failed docs : {healable}')
print(f'    only in already-processed docs (would need a re-insert)  : {orphan}')

if missing:
    print('  samples:', [str(m)[:34] for m in missing[:8]])
