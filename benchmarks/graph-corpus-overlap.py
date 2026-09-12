#!/usr/bin/env python3
"""Corpus composition + cross-corpus entity collisions in the reindex workspace.

Prints what the 1222 docs actually are, then the entity_chunks structure, then how many
entities are sourced from more than one corpus (LightRAG merges entities by NAME, so those are
merged homonyms - the real cost of putting unrelated corpora in one graph).
"""
import json, collections, os, re

WD = '/home/jamesontb/reindex-work'
ds = json.load(open(f'{WD}/kv_store_doc_status.json'))
ch = json.load(open(f'{WD}/kv_store_text_chunks.json'))
ec = json.load(open(f'{WD}/kv_store_entity_chunks.json'))

# --- 1. what is actually in here ---
def classify(fp):
    fp = str(fp or '')
    if fp.endswith('.txt.md'):            return 'nvim-help'
    if 'system-docs-' in fp:               return 'system-docs'
    if re.match(r'^[A-Z][A-Za-z0-9]*\.md$', fp): return 'Godot-class'
    if fp.endswith('.md'):                 return 'other-markdown'
    return 'other'

comp = collections.Counter(classify(v.get('file_path')) for v in ds.values())
print('=== corpus composition (by doc) ===')
for k, n in comp.most_common():
    print(f'  {k:16} {n}')
print('  samples of other-markdown:',
      [str(v.get('file_path')) for v in ds.values()
       if classify(v.get('file_path')) == 'other-markdown'][:8])

# --- 2. entity_chunks structure ---
k0 = next(iter(ec))
print(f'\n=== kv_store_entity_chunks structure ===')
print(f'  {len(ec)} keys | value type: {type(ec[k0]).__name__}')
v0 = ec[k0]
if isinstance(v0, dict):
    print(f'  value dict sample: {list(v0.items())[:2]}')
elif isinstance(v0, list):
    print(f'  value list sample: {v0[:2]}')

# --- 3. entity -> corpora ---
doc_corpus = {d: classify(v.get('file_path')) for d, v in ds.items()}
chunk_corpus = {}
for cid, rec in ch.items():
    chunk_corpus[cid] = classify(rec.get('file_path'))

def chunk_ids_of(val):
    if isinstance(val, dict) and 'chunk_ids' in val:
        return val.get('chunk_ids') or []      # lightrag 1.5.7: {chunk_ids: [...], count: N}
    if isinstance(val, dict):  return list(val.keys())
    if isinstance(val, list):  return val
    return []

ent_corpus = {}
for ent, val in ec.items():
    cs = set()
    for cid in chunk_ids_of(val):
        c = chunk_corpus.get(cid)
        if c is None:                      # chunk id may carry the doc prefix
            c = chunk_corpus.get(str(cid).replace('::', '-'))
        if c: cs.add(c)
    ent_corpus[ent] = cs

mixed = {e: c for e, c in ent_corpus.items() if len(c) > 1}
by_corpus = collections.Counter()
for e, c in ent_corpus.items():
    if len(c) == 1: by_corpus[next(iter(c))] += 1

print(f'\n=== entities by source corpus ===')
for k, n in by_corpus.most_common():
    print(f'  {k:16} {n}')
print(f'  MULTI-CORPUS (merged homonym): {len(mixed)} of {len(ent_corpus)}')
if mixed:
    print('  worst offenders:')
    for e, c in sorted(mixed.items(), key=lambda kv: -len(chunk_ids_of(ec[kv[0]])))[:15]:
        print(f'    {str(e)[:40]:40} {len(chunk_ids_of(ec[e])):5} chunks  {sorted(c)}')
