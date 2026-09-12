#!/bin/bash
# Re-size the dedicated embedding server for the inputs LightRAG actually sends it.
# Why: an input of 5,125 tokens hit the old 4,096 ubatch ceiling -> HTTP 500 ->
# openai.InternalServerError -> entity upsert/flush failed -> pipeline halted, 87 docs FAILED.
# Merged entity descriptions grow with the corpus, so size for the worst input, not the average chunk.
# nomic-embed-text-v1.5's native max sequence is 8,192 tokens.
set -u
EMB=/home/jamesontb/models/nomic-embed-text-v1.5-q8_0.gguf
LOG=/home/jamesontb/benchmarks/nvim-resume-embed2.log

echo "=== merged description sizes actually in the graph ==="
python3 - <<'PY'
import re
t = open('/home/jamesontb/reindex-work/graph_chunk_entity_relation.graphml', errors='ignore').read()
print('  node keys in the graphml:', re.findall(r'<key id="([^"]+)" for="node"', t)[:8])
for key in ('entity_description', 'description'):
    ds = re.findall(r'<data key="%s">(.*?)</data>' % key, t, re.S)
    if ds:
        lens = sorted((len(d) // 4, re.sub(r'\s+', ' ', d)[:45]) for d in ds)
        lens.reverse()
        print(f'  key={key}: {len(ds)} nodes')
        for n, s in lens[:5]:
            print(f'    ~{n:5} tok  {s!r}')
        print(f'    over 4096 tok: {sum(1 for n, _ in lens if n > 4096)} | over 8192: {sum(1 for n, _ in lens if n > 8192)}')
        break
PY

echo "=== stopping the old embed server (4,096 ubatch / 2,048 per slot) ==="
for p in $(pgrep -f 'llama-server --port 8096'); do kill -TERM "$p" 2>/dev/null; done
sleep 4

echo "=== starting it at 8192 ctx / 8192 batch / 1 slot ==="
setsid llama-server --port 8096 --model "$EMB" --embeddings --pooling mean \
  --n-gpu-layers 99 --ctx-size 8192 --batch-size 8192 --ubatch-size 8192 --parallel 1 \
  -dev Vulkan1 --no-webui > "$LOG" 2>&1 &
for i in $(seq 1 45); do curl -s -m 2 http://127.0.0.1:8096/health >/dev/null 2>&1 && break; sleep 2; done
echo "  health: $(curl -s -m 5 http://127.0.0.1:8096/health)"
curl -s -m 5 http://127.0.0.1:8096/props 2>/dev/null | python3 -c "
import json,sys
d=json.load(sys.stdin)
print('  n_ctx per slot:', d.get('default_generation_settings',{}).get('n_ctx'), '| total slots:', d.get('total_slots'))"

echo "=== the exact failure that halted the run: a ~5,125-token input ==="
python3 - <<'PY'
import json, time, urllib.request
for n_words, label in ((5000, '~5,000 tok (the size that 500d)'), (8000, '~8,000 tok (near the new ceiling)')):
    payload = json.dumps({'input': 'word ' * n_words}).encode()
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            'http://127.0.0.1:8096/v1/embeddings', data=payload,
            headers={'Content-Type': 'application/json'}), timeout=600)
        d = json.loads(r.read())
        print(f'  {label:32} -> OK {len(d["data"][0]["embedding"])} dims in {time.time()-t:.1f}s')
    except Exception as e:
        print(f'  {label:32} -> FAILED {type(e).__name__}: {str(e)[:120]}')
PY
echo "=== VRAM after resize ==="
for c in 1 2; do echo "  card$c used: $(awk '{printf "%.2f", $1/1073741824}' /sys/class/drm/card$c/device/mem_info_vram_used) GiB"; done
