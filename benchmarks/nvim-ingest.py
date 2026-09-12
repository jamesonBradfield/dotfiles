#!/usr/bin/env python3
"""Upload the staged nvim help markdown into the reindex workspace (via the :9626 server) in
batches, then monitor until every doc is extracted. Resumable: already-inserted files are skipped."""
import json, os, glob, sys, time, urllib.request, urllib.error

PORT = 9626
BASE = f'http://127.0.0.1:{PORT}'
SRCDIR = '/home/jamesontb/nvim-docs-md'
PROG = '/home/jamesontb/benchmarks/nvim-ingest-progress.json'
LOG = '/home/jamesontb/benchmarks/nvim-ingest.log'
BATCH = 8

def log(m):
    line = f'[{time.strftime("%H:%M:%S")}] {m}'
    print(line, flush=True)
    open(LOG, 'a').write(line + '\n')

def req(path, payload=None, method='POST', timeout=900):
    data = json.dumps(payload).encode() if payload is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                              headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        body = resp.read().decode()
    return json.loads(body) if body.strip() else {}

def counts():
    with urllib.request.urlopen(BASE + '/documents/status_counts', timeout=60) as r:
        d = json.loads(r.read().decode())
    return d.get('status_counts', d)

files = sorted(glob.glob(os.path.join(SRCDIR, '*.md')))
prog = json.load(open(PROG)) if os.path.exists(PROG) else {'inserted': []}
done = set(prog.get('inserted', []))
pending = [f for f in files if os.path.basename(f) not in done]
log(f'nvim ingestion: {len(files)} files total, {len(pending)} to insert')

base = counts()
base_done = (base.get('processed') or 0) + (base.get('failed') or 0)
log(f'baseline processed+failed = {base_done}; expected final = {base_done + len(pending)}')

submitted = 0
for i in range(0, len(pending), BATCH):
    chunk = pending[i:i + BATCH]
    texts = [open(f, encoding='utf-8', errors='replace').read() for f in chunk]
    srcs = [os.path.basename(f) for f in chunk]
    for attempt in range(1, 6):
        try:
            r = req('/documents/texts', {'texts': texts, 'file_sources': srcs})
            for n in srcs:
                done.add(n)
            submitted += len(srcs)
            json.dump({'inserted': sorted(done)}, open(PROG, 'w'))
            log(f'  inserted {i + len(chunk)}/{len(pending)}  ({str(r)[:80]})')
            break
        except urllib.error.HTTPError as e:
            log(f'  HTTP {e.code} on batch {i}, retry {attempt}')
            time.sleep(20)
        except Exception as e:
            log(f'  error on batch {i}: {type(e).__name__} {str(e)[:100]}')
            time.sleep(20)
    time.sleep(2)

log('insert phase done; monitoring extraction')
target = base_done + submitted
last_prog = time.time()
last_done = -1
while True:
    try:
        c = counts()
    except Exception as e:
        log(f'  status error {str(e)[:80]}')
        time.sleep(60); continue
    d = (c.get('processed') or 0) + (c.get('failed') or 0)
    if d != last_done:
        last_done = d; last_prog = time.time()
        log(f'  {d}/{target}  pending={c.get("pending")} processing={c.get("processing")} failed={c.get("failed")}')
    if d >= target and not (c.get('pending') or c.get('processing') or c.get('analyzing')):
        log(f'NVIM INGEST COMPLETE: {d}/{target}')
        break
    if time.time() - last_prog > 30 * 60:
        log(f'STALLED at {d}/{target} (no progress 30 min)')
        break
    time.sleep(60)
