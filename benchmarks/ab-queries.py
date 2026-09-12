#!/usr/bin/env python3
"""Fair graph A/B: identical queries, mode, and LLM; only the workspace differs."""
import json, re, urllib.request

QUERIES = [
 "How do I use RenderingDevice to create and dispatch a compute shader in Godot?",
 "What does XRInterface provide for OpenXR integration?",
 "How do I query a 2D physics server for collisions?",
 "How do I set up undo and redo with UndoRedo?",
 "How do I use ParticleProcessMaterial with GPUParticles2D?",
 "What methods does Viewport provide for rendering to a texture?",
]

def ask(port, q, mode='mix', timeout=300):
    try:
        req = urllib.request.Request(f'http://127.0.0.1:{port}/query',
            data=json.dumps({"query": q, "mode": mode, "only_need_context": True}).encode(),
            method='POST', headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
        txt = d.get('response') or ''
        refs = [x.get('file_path') for x in (d.get('references') or [])]
        ents = len(re.findall(r'"entity"\s*:', txt))
        rels = len(re.findall(r'"relationship"|"source_entity"', txt))
        return dict(ok=True, chars=len(txt), ents=ents, rels=rels, files=refs)
    except Exception as e:
        return dict(ok=False, err=f'{type(e).__name__}: {str(e)[:70]}')

print(f"{'query':44s} {'PROD ch/ent/rel':>18s}   {'REINDEXED ch/ent/rel':>20s}")
tally = {'p': [0,0,0], 'r': [0,0,0]}
for q in QUERIES:
    a = ask(9621, q); b = ask(9626, q)
    fa = f"{a['chars']}/{a['ents']}/{a['rels']}" if a['ok'] else f"ERR {a['err'][:20]}"
    fb = f"{b['chars']}/{b['ents']}/{b['rels']}" if b['ok'] else f"ERR {b['err'][:20]}"
    print(f"{q[:42]:44s} {fa:>18s}   {fb:>20s}")
    if a['ok']:
        tally['p'][0]+=a['chars']; tally['p'][1]+=a['ents']; tally['p'][2]+=a['rels']
    if b['ok']:
        tally['r'][0]+=b['chars']; tally['r'][1]+=b['ents']; tally['r'][2]+=b['rels']
    pfiles = ', '.join((a.get('files') or [])[:3])
    rfiles = ', '.join((b.get('files') or [])[:3])
    print(f"     prod: {pfiles}")
    print(f"     reidx: {rfiles}")
print()
print(f"TOTALS  prod: {tally['p'][0]} chars / {tally['p'][1]} entities / {tally['p'][2]} relations")
print(f"        reidx: {tally['r'][0]} chars / {tally['r'][1]} entities / {tally['r'][2]} relations")
print(f"        ratio: {tally['r'][0]/max(tally['p'][0],1):.2f}x chars, {tally['r'][1]/max(tally['p'][1],1):.2f}x entities, {tally['r'][2]/max(tally['p'][2],1):.2f}x relations")
