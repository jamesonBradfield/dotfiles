#!/bin/bash
# Prove the truncating proxy works, WITHOUT touching the live stack:
#   - runs it on :8097 pointing at the real embed server :8096
#   - LightRAG still talks to :8096 directly, so nothing in the pipeline changes
#   - sends the exact input size that halted the run and a normal-sized chunk
# Run: bash /home/jamesontb/benchmarks/test-embed-proxy.sh
set -u
LOG=/home/jamesontb/benchmarks/embed-truncate.log
: > "$LOG"

echo "=== start the proxy on :8097 (inert - nothing points at it) ==="
setsid python3 /home/jamesontb/benchmarks/embed-truncate-proxy.py :8097 http://127.0.0.1:8096 6000 > /home/jamesontb/benchmarks/embed-proxy-test.log 2>&1 &
for i in $(seq 1 20); do curl -s -m 2 http://127.0.0.1:8097/health 2>/dev/null | grep -q '"ok"' && break; sleep 1; done
echo "  proxy /health: $(curl -s -m 5 http://127.0.0.1:8097/health)"
echo "  direct /health: $(curl -s -m 5 http://127.0.0.1:8096/health)"

echo
echo "=== through the proxy: the ~5,000-word input that killed the run ==="
python3 - <<'PY'
import json, time, urllib.request
def call(url, text):
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            url, data=json.dumps({'input': text}).encode(),
            headers={'Content-Type': 'application/json'}), timeout=600)
        d = json.loads(r.read())
        return f'OK {len(d["data"][0]["embedding"])} dims in {time.time()-t:.1f}s'
    except Exception as e:
        return f'FAILED {type(e).__name__}: {str(e)[:90]}'

big = 'Vim is a highly configurable text editor. ' * 1300      # ~5,200 tokens
small = 'Vim is a highly configurable text editor. ' * 200    # ~800 tokens
print('  DIRECT  :8096  big  ->', call('http://127.0.0.1:8096/v1/embeddings', big))
print('  PROXY   :8097  big  ->', call('http://127.0.0.1:8097/v1/embeddings', big))
print('  PROXY   :8097  small->', call('http://127.0.0.1:8097/v1/embeddings', small))
print('  PROXY   :8097  batch of 4 ->', call('http://127.0.0.1:8097/v1/embeddings', [small]*4))
PY

echo
echo "=== truncation log (proof it cut rather than forwarded) ==="
cat "$LOG" 2>/dev/null | tail -6
echo
echo "=== tearing the test proxy down (leaving :8096 untouched) ==="
for p in $(pgrep -f 'embed-truncate-proxy.py :8097'); do kill -TERM "$p" 2>/dev/null; done
sleep 2
ss -ltn 2>/dev/null | grep -q ':8097 ' && echo "  :8097 STILL UP" || echo "  :8097 closed"
echo "  embed server still serving: $(curl -s -m 5 http://127.0.0.1:8096/health)"
