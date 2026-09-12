#!/usr/bin/env python3
"""Extraction-shaped decode probe that cannot degenerate to a 1-token reply.

Why this exists: the first probe (chat/completions with a synthetic prompt) had the model emit
EOS after 1 token on every request, so eval time was 0.00 ms/1 token and the MTP head never
generated a draft (#calls(b,g,a) = 3 0 0). Nothing was measurable.

Fixes: raw /completion (no chat template in the way), a real corpus chunk as the prompt body,
and a forced JSON opener ("[{") so the model continues instead of stopping. Reads the server's
own reported timings (llama.cpp returns prompt_per_second / predicted_per_second).
Usage: probe2.py <port> [n_predict] [reps]
"""
import json, sys, time, urllib.request

port = int(sys.argv[1])
n_predict = int(sys.argv[2]) if len(sys.argv) > 2 else 400
reps = int(sys.argv[3]) if len(sys.argv) > 3 else 3

# a real corpus chunk (same shape LightRAG sends): technical docs, heavy repetition
src = '/home/jamesontb/reindex-work/inputs/api-ui-events.txt.md'
try:
    doc = open(src, errors='ignore').read()
except Exception:
    doc = ''
if len(doc) < 8000:
    doc = doc + ("\n- Option flag enables absolute line numbering in the gutter. " * 260)
body = doc[:24000]

prompt = (body + "\n\n### Task\nExtract all entities and relationships from the text above.\n"
          "Reply with JSON only, shaped like:\n[{\"entity\": \"name\", \"type\": \"type\"},\n"
          "{\"source\": \"a\", \"target\": \"b\", \"relation\": \"r\"}]\n\nOutput:\n[{")

for i in range(reps):
    payload = json.dumps({"prompt": prompt, "n_predict": n_predict, "temperature": 0,
                          "cache_prompt": False, "top_k": 1}).encode()
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            f'http://127.0.0.1:{port}/completion', data=payload,
            headers={'Content-Type': 'application/json'}), timeout=3600)
        d = json.loads(r.read())
        tm = d.get('timings', {})
        txt = (d.get('content') or '')
        print(f"  probe {i+1}: wall {time.time()-t:6.1f}s | "
              f"prompt {tm.get('prompt_n', 0)} tok @ {tm.get('prompt_per_second', 0):.1f} t/s | "
              f"gen {tm.get('predicted_n', 0)} tok @ {tm.get('predicted_per_second', 0):.2f} t/s")
        print(f"            first 100 chars: {txt[:100]!r}")
    except Exception as e:
        print(f"  probe {i+1}: FAILED {type(e).__name__}: {str(e)[:110]}")
