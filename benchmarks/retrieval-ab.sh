#!/bin/bash
# Retrieval A/B: production (:9621, original 9B extraction) vs reindexed (:9626, HauhauCS).
# Stops the big extractor first so llama-swap can load production's embedding model (VRAM).
# Uses only_need_context=true so no LLM generation is involved — pure retrieval comparison.
echo "=== stopping extractor to free VRAM for llama-swap"
for p in $(pgrep -f 'llama-server --port 8098'); do kill -TERM "$p" 2>/dev/null; done
sleep 6
for p in $(pgrep -f 'llama-server --port 8098'); do kill -KILL "$p" 2>/dev/null; done
for c in 1 2; do echo "  card$c used: $(awk '{printf "%.1f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done

echo "=== warming production embeddings (llama-swap loads nomic-embed)"
curl -s -m 180 -X POST http://127.0.0.1:9621/query -H 'Content-Type: application/json' \
  -d '{"query":"warmup","mode":"naive","only_need_context":true}' -o /tmp/warm1.json -w '  prod warmup http=%{http_code} t=%{time_total}s\n'
curl -s -m 180 -X POST http://127.0.0.1:9626/query -H 'Content-Type: application/json' \
  -d '{"query":"warmup","mode":"naive","only_need_context":true}' -o /tmp/warm2.json -w '  reidx warmup http=%{http_code} t=%{time_total}s\n'

python3 - <<'EOF'
import json, re, urllib.request, time
QUERIES = [
 "How do I use RenderingDevice to create and dispatch a compute shader in Godot?",
 "What does XRInterface provide for OpenXR integration?",
 "How do I query a 2D physics server for collisions?",
 "How do I set up undo and redo with UndoRedo?",
 "How do I draw with a CanvasItem's draw_ methods?",
]
def ask(port, q, timeout=240):
    try:
        req = urllib.request.Request(f'http://127.0.0.1:{port}/query',
            data=json.dumps({"query": q, "mode": "mix", "only_need_context": True}).encode(),
            method='POST', headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
        txt = d.get('response') or ''
        refs = [r.get('file_path') for r in (d.get('references') or [])]
        ents = len(re.findall(r'"entity"\s*:', txt))
        rels = len(re.findall(r'"relationship"|"source_entity"', txt))
        return dict(ok=True, chars=len(txt), ents=ents, rels=rels, files=refs, t=d.get('response_time'))
    except Exception as e:
        return dict(ok=False, err=f'{type(e).__name__}: {str(e)[:80]}')

print(f"{'query':52s} {'PROD chars/ents/rels':26s} {'REINDEXED chars/ents/rels':26s}")
for q in QUERIES:
    a = ask(9621, q); b = ask(9626, q)
    fa = f"{a['chars']}/{a['ents']}/{a['rels']}" if a['ok'] else 'ERR'
    fb = f"{b['chars']}/{b['ents']}/{b['rels']}" if b['ok'] else 'ERR'
    print(f"{q[:50]:52s} {fa:26s} {fb:26s}")
    if a['ok'] and a.get('files'):
        print(f"    prod refs: {', '.join((a['files'] or [])[:4])}")
    if b['ok'] and b.get('files'):
        print(f"    reidx refs: {', '.join((b['files'] or [])[:4])}")
    if not a['ok']: print('    prod err:', a['err'])
    if not b['ok']: print('    reidx err:', b['err'])
EOF
