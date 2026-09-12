#!/usr/bin/env python3
"""Speculative-decoding A/B probe: prompt + decode t/s from the server's OWN timings.

Why raw /completion and not /v1/chat/completions: a chat-templated synthetic prompt makes these
models emit end-of-turn immediately (0 chars out, `eval time = 0.00 ms / 1 tokens`), so nothing is
measurable AND the draft never engages (`#gen drafts = 0`). Forcing a JSON opener keeps it generating.

Usage:  spec-probe.py <port> [n_predict=400] [reps=2] [corpus_file]
Then:   grep 'draft acceptance' <server log>      # acceptance = #acc tokens / #gen tokens
        grep 'draft-mtp: #calls' <server log>     # g = 0 means the probe produced nothing, not a bad head

Caveat: generation length is whatever the model chooses (a forced JSON continuation often closes in
~30 tokens). Identical prompts make short samples comparable ACROSS configs, but do not quote such a
rate to four significant figures, and sample several long generations before calling a lane healthy.
"""
import json
import sys
import time
import urllib.request

port = int(sys.argv[1])
n_predict = int(sys.argv[2]) if len(sys.argv) > 2 else 400
reps = int(sys.argv[3]) if len(sys.argv) > 3 else 2
src = sys.argv[4] if len(sys.argv) > 4 else ""

body = ""
if src:
    try:
        body = open(src, errors="ignore").read()[:24000]
    except Exception:
        body = ""
if len(body) < 4000:
    body = (
        "- Option flag enables absolute line numbering in the gutter. A single dash argument "
        "reads from stdin. See also |option-summary| and |nvim-defaults| for the defaults.\n" * 180
    )

# extraction-shaped work, ending in the opener of the expected output so the model continues
prompt = (
    body
    + "\n\n### Task\nExtract all entities and relationships from the text above.\n"
    'Reply with JSON only, shaped like:\n[{"entity": "name", "type": "type"},\n'
    ' {"source": "a", "target": "b", "relation": "r"}]\n\nOutput:\n[{'
)

for i in range(reps):
    payload = json.dumps(
        {
            "prompt": prompt,
            "n_predict": n_predict,
            "temperature": 0,
            "cache_prompt": False,
            "top_k": 1,
        }
    ).encode()
    t = time.time()
    try:
        r = urllib.request.urlopen(
            urllib.request.Request(
                f"http://127.0.0.1:{port}/completion",
                data=payload,
                headers={"Content-Type": "application/json"},
            ),
            timeout=3600,
        )
        d = json.loads(r.read())
        tm = d.get("timings", {})
        print(
            f"  probe {i+1}: wall {time.time()-t:6.1f}s | prompt {tm.get('prompt_n',0)} tok @ "
            f"{tm.get('prompt_per_second',0):.1f} t/s | gen {tm.get('predicted_n',0)} tok @ "
            f"{tm.get('predicted_per_second',0):.2f} t/s"
        )
        print(f"            first 100 chars: {(d.get('content') or '')[:100]!r}")
    except Exception as e:
        print(f"  probe {i+1}: FAILED {type(e).__name__}: {str(e)[:110]}")
