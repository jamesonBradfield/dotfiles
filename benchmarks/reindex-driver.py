#!/usr/bin/env python3
"""Reindex driver: delete + re-insert the docs listed in gross-chunks-report.txt against the
snapshot workspace on :9626. Resumable via reindex-progress.json.

Fixes over v1 (found by smoke test):
  - waits for the pipeline's destructive job to finish before inserting (409 Conflict otherwise)
  - retries 409s instead of giving up
  - completion check requires the newly-inserted docs to actually appear as processed/failed
Usage: reindex-driver.py [LIMIT]
"""
import json, os, sys, time, urllib.request, urllib.error

PORT = 9626
BASE = f'http://127.0.0.1:{PORT}'
SRC = '/home/jamesontb/lightrag-server'
WD = '/home/jamesontb/reindex-work'
PROG = '/home/jamesontb/benchmarks/reindex-progress.json'
LOGF = '/home/jamesontb/benchmarks/reindex-driver.log'
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 0
BATCH_DEL, BATCH_INS = 10, 20

def log(msg):
    line = f'[{time.strftime("%H:%M:%S")}] {msg}'
    print(line, flush=True)
    with open(LOGF, 'a') as f:
        f.write(line + '\n')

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

def pipeline():
    try:
        with urllib.request.urlopen(BASE + '/documents/pipeline_status', timeout=60) as r:
            return json.loads(r.read().decode())
    except Exception:
        return {}

def wait_idle(what='pipeline', max_wait=3600, quiet=True):
    """Block until no destructive job (deletion) or indexing job is running."""
    t0 = time.time()
    while time.time() - t0 < max_wait:
        p = pipeline()
        busy = p.get('busy') or p.get('destructive_busy')
        if not busy:
            if not quiet and p.get('latest_message'):
                log(f'  {what} idle: {str(p.get("latest_message"))[:100]}')
            return True
        time.sleep(5)
    log(f'  !! {what} still busy after {max_wait}s')
    return False

# ---- doc list from the user's warning report
names = []
for line in open(f'{SRC}/gross-chunks-report.txt'):
    p = line.split()
    if len(p) == 2 and p[0].isdigit():
        names.append(p[1])
if LIMIT:
    names = names[:LIMIT]
ds = json.load(open(f'{SRC}/kv_store_doc_status.json'))
by_path = {}
for k, v in ds.items():
    by_path.setdefault(v.get('file_path', ''), k)
todo, missing = [], []
for n in names:
    (todo.append((n, by_path[n])) if n in by_path else missing.append(n))
log(f'docs in report: {len(names)} | resolved: {len(todo)} | unresolved: {len(missing)}')
if missing:
    log(f'  unresolved sample: {missing[:5]}')

prog = json.load(open(PROG)) if os.path.exists(PROG) else {'deleted': {}, 'inserted': {}}
prog.setdefault('deleted', {}); prog.setdefault('inserted', {})

# ---- PHASE 1: delete (purge each doc's cached LLM extractions too)
pend = [(n, d) for n, d in todo if n not in prog['deleted']]
log(f'PHASE 1 delete: {len(pend)} pending')
for i in range(0, len(pend), BATCH_DEL):
    batch = pend[i:i + BATCH_DEL]
    try:
        r = req('/documents/delete_document',
                {'doc_ids': [d for _, d in batch], 'delete_file': False, 'delete_llm_cache': True},
                method='DELETE', timeout=900)
        for n, d in batch:
            prog['deleted'][n] = 'ok'
        log(f'  deleted {i + len(batch)}/{len(pend)} ({str(r.get("status", r))[:60]})')
        json.dump(prog, open(PROG, 'w'))
        wait_idle('deletion', quiet=False)
    except Exception as e:
        log(f'  !! delete batch failed at {i}: {type(e).__name__} {str(e)[:140]}')
        time.sleep(20)

# ---- PHASE 2: insert source texts
pin = [(n, d) for n, d in todo if n not in prog['inserted']]
log(f'PHASE 2 insert: {len(pin)} pending')
submitted = 0
base = counts()
base_done = (base.get('processed') or 0) + (base.get('failed') or 0)
log(f'  baseline processed+failed = {base_done}; expect -> {base_done + len(pin)}')
for i in range(0, len(pin), BATCH_INS):
    batch = pin[i:i + BATCH_INS]
    texts, srcs, ok_names = [], [], []
    for n, d in batch:
        fp = f'{SRC}/inputs/__parsed__/{n}'
        if not os.path.exists(fp):
            log(f'  missing source file: {n}')
            continue
        texts.append(open(fp, encoding='utf-8', errors='replace').read())
        srcs.append(n)
        ok_names.append(n)
    if not texts:
        continue
    for attempt in range(1, 6):
        if attempt > 1:
            wait_idle('pre-insert-retry', quiet=True)
        try:
            r = req('/documents/texts', {'texts': texts, 'file_sources': srcs}, timeout=900)
            for n in ok_names:
                prog['inserted'][n] = 'queued'
            submitted += len(ok_names)
            log(f'  inserted {i + len(batch)}/{len(pin)} ({str(r)[:100]})')
            json.dump(prog, open(PROG, 'w'))
            break
        except urllib.error.HTTPError as e:
            if e.code == 409:
                log(f'  409 busy, waiting then retrying (attempt {attempt})')
                time.sleep(15)
                continue
            log(f'  !! insert failed: HTTP {e.code} {str(e)[:120]}')
            time.sleep(20)
            break
        except Exception as e:
            log(f'  !! insert failed: {type(e).__name__} {str(e)[:140]}')
            time.sleep(20)
            break
    time.sleep(2)

# ---- PHASE 3: monitor until the inserted docs are accounted for
target = base_done + submitted
log(f'PHASE 3 monitoring: waiting for processed+failed >= {target}')
prev, idle = None, 0
while True:
    try:
        c = counts()
    except Exception as e:
        log(f'  status error: {str(e)[:120]}')
        time.sleep(60)
        continue
    done = (c.get('processed') or 0) + (c.get('failed') or 0)
    p = pipeline()
    snap = {'pending': c.get('pending'), 'processing': c.get('processing'),
            'processed': c.get('processed'), 'failed': c.get('failed'),
            'busy': bool(p.get('busy'))}
    if snap != prev:
        log(f'  {json.dumps(snap)}  ({done}/{target})')
        prev = snap
    if done >= target and not (p.get('busy') or p.get('destructive_busy')):
        idle += 1
        if idle >= 2:
            log(f'ALL DONE: {done}/{target} accounted for')
            break
    else:
        idle = 0
    time.sleep(60)
