#!/usr/bin/env python3
"""Monitor the reindex until every doc is accounted for. Correct completion target is the
full doc count (1087), not the driver's resume baseline. Detects stalls and gives up cleanly."""
import json, time, urllib.request, sys

BASE = 'http://127.0.0.1:9626'
LOGF = '/home/jamesontb/benchmarks/reindex-monitor.log'
TARGET = 1087
STALL_MIN = 20          # no progress for this long => report a stall and exit
MAX_HOURS = 14

def log(m):
    line = f'[{time.strftime("%H:%M:%S")}] {m}'
    print(line, flush=True)
    open(LOGF, 'a').write(line + '\n')

def get(path, timeout=30):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        d = json.loads(r.read().decode())
        return d.get('status_counts', d)

t0 = time.time()
prev = None
last_progress = time.time()
last_done = -1
while True:
    try:
        c = get('/documents/status_counts')
        p = get('/documents/pipeline_status')
    except Exception as e:
        log(f'poll error: {str(e)[:110]}')
        time.sleep(60)
        continue
    done = (c.get('processed') or 0) + (c.get('failed') or 0)
    if done != last_done:
        last_done = done
        last_progress = time.time()
    snap = {'pending': c.get('pending'), 'parsing': c.get('parsing'), 'analyzing': c.get('analyzing'),
            'processing': c.get('processing'), 'processed': c.get('processed'), 'failed': c.get('failed')}
    if snap != prev:
        log(f"{json.dumps(snap)}  {done}/{TARGET}  busy={bool(p.get('busy'))}  job={str(p.get('job_name'))[:34]}")
        prev = snap
    if done >= TARGET and not p.get('busy'):
        log(f'COMPLETE: {done}/{TARGET} accounted for, failed={c.get("failed")}')
        break
    if time.time() - last_progress > STALL_MIN * 60:
        log(f'STALLED: no progress for {STALL_MIN} min at {done}/{TARGET} — pipeline may need another kick')
        break
    if time.time() - t0 > MAX_HOURS * 3600:
        log(f'TIMEOUT after {MAX_HOURS}h at {done}/{TARGET}')
        break
    time.sleep(60)
