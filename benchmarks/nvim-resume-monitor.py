#!/usr/bin/env python3
"""Monitor the resumed nvim ingestion to completion (reindex workspace, :9626).

Progress is measured on CHUNKS as well as docs: the remaining files are the big multi-chunk
ones (a 47-chunk doc takes ~25 min), so a doc-only stall test cries wolf during normal work.
Completion = all 1222 docs processed/failed AND no doc in an active state.
"""
import json, re, time, urllib.request

BASE = 'http://127.0.0.1:9626'
LOG = '/home/jamesontb/benchmarks/nvim-resume-monitor.log'
SRVLOG = ['/home/jamesontb/benchmarks/nvim-resume-server.log',
          '/home/jamesontb/benchmarks/nvim-resume-server2.log']   # server restarted after the embed fix
TARGET = 1222
TOTAL_CHUNKS_EST = 1084          # 5.2 MB corpus at ~1200-token chunks
RUN_START = time.mktime(time.strptime(
    time.strftime('%Y-%m-%d') + ' 06:50', '%Y-%m-%d %H:%M'))
ACTIVE = ('pending', 'parsing', 'analyzing', 'processing', 'preprocessed')
STALL_MIN = 30

def log(m):
    line = f'[{time.strftime("%H:%M:%S")}] {m}'
    print(line, flush=True)
    open(LOG, 'a').write(line + '\n')

def counts():
    with urllib.request.urlopen(BASE + '/documents/status_counts', timeout=60) as r:
        d = json.loads(r.read().decode())
    return d.get('status_counts', d)

def chunks_done():
    n = 0
    for p in SRVLOG:
        try:
            n += len(re.findall(r'Ent \+ \d+ Rel', open(p, errors='ignore').read()))
        except Exception:
            pass
    return n

last_chunks, last_docs = -1, -1
since_progress = time.time()
while True:
    try:
        c = counts()
    except Exception as e:
        log(f'status error {type(e).__name__}: {str(e)[:80]}')
        time.sleep(60)
        continue
    ch = chunks_done()
    docs = (c.get('processed') or 0) + (c.get('failed') or 0)
    active = sum(c.get(k) or 0 for k in ACTIVE)

    if ch != last_chunks or docs != last_docs:
        el = (time.time() - RUN_START) / 3600
        rate = ch / (el * 60) if el > 0 and ch > 0 else 0
        left = (TOTAL_CHUNKS_EST - ch) / rate / 60 if rate > 0.2 else None
        eta = f'{left:.1f}h -> ~{time.strftime("%H:%M", time.localtime(time.time() + left * 3600))}' if left else 'n/a'
        log(f'docs {docs}/{TARGET} chunks {ch}/{TOTAL_CHUNKS_EST} active={active} failed={c.get("failed")} '
            f'| {rate:.2f} chunks/min, {eta} | ' + ' '.join(f'{k}={c.get(k)}' for k in ACTIVE if c.get(k)))
        last_chunks, last_docs = ch, docs
        since_progress = time.time()

    if docs >= TARGET and active == 0:
        log(f'NVIM INGEST COMPLETE: {docs}/{TARGET} docs, {ch} chunks, failed={c.get("failed")}')
        break
    if time.time() - since_progress > STALL_MIN * 60:
        log(f'STALLED: no chunk or doc progress in {STALL_MIN} min (docs {docs}/{TARGET}, chunks {ch}) | '
            + ' '.join(f'{k}={c.get(k)}' for k in ACTIVE if c.get(k)))
        break
    time.sleep(60)
