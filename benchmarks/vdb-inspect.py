#!/usr/bin/env python3
"""Inspect the nano-vectordb entities store for the dimension anomaly that broke the upsert."""
import json, collections, os

P = '/home/jamesontb/reindex-work/vdb_entities.json'
print(f'  file: {P}  {os.path.getsize(P)/1e6:.0f} MB')
d = json.load(open(P))
print('  top-level keys:', sorted(d.keys()))
print('  embedding_dim:', d.get('embedding_dim'), '| data records:', len(d.get('data') or []))
m = d.get('matrix')
print('  matrix: type', type(m).__name__, 'len', len(m) if m is not None else None)

recs = d.get('data') or []
print('\n  record 0 keys:', sorted(recs[0].keys()) if recs else 'none')
print('  record 0 sample:', {k: (str(v)[:60] + ('...' if len(str(v)) > 60 else '')) for k, v in recs[0].items()})

# where do the vectors live?
vec_key = None
for k in ('vector', '__vector__', 'vector_field', 'embedding'):
    if recs and k in recs[0]:
        vec_key = k
        break
print(f'\n  per-record vector field: {vec_key}')

if vec_key:
    lens = collections.Counter(len(r.get(vec_key) or []) for r in recs)
    print('  vector-length distribution (top 6):', lens.most_common(6))
    bad = [i for i, r in enumerate(recs) if len(r.get(vec_key) or []) != d.get('embedding_dim')]
    print(f'  records whose length != embedding_dim({d.get("embedding_dim")}): {len(bad)}')
    for i in bad[:5]:
        r = recs[i]
        print(f'    idx {i} len {len(r.get(vec_key) or [])} id={str(r.get("__id__") or r.get("id"))[:50]}')
if m is not None:
    dim = d.get('embedding_dim') or 768
    print(f'  matrix len / dim = {len(m)/dim:.2f}  (should be a whole number = record count)')
    print(f'  matrix len % dim = {len(m) % dim}  (non-zero means the flat matrix is misaligned)')
