#!/usr/bin/env python3
"""kat-repair.py - map & repair corrupt spans in a big download (generalized).

Same strategy as verify_repair.py: dense probe (grid compare vs CDN), splice
DIFF spans with margin, verify sha256. Parameterized via argv so it serves any
file (built for the KAT BF16 2-part split, 2026-08-11; works for both parts).

Improvements over the original Genesis probe (all learned the hard way):
- socket.setdefaulttimeout(30): urllib's urlopen(timeout=120) did NOT fire on a
  stalled CDN read - a probe hung 371s at one grid point. The global socket
  default bounds every phase (connect + read).
- Resumable probe: pass start_mb to skip a known-clean prefix after a killed
  run; existing DIFFs in the mark file are merged, not overwritten.
  NOTE: DIFFs are only persisted at probe COMPLETION - a killed probe leaves no
  mark file, so restart with start_mb = last printed scan position.
- fullcmp mode (terminal escalation): when a post-repair sha256 STILL mismatches
  even though every probe grid came back clean (sub-grid patches smaller than
  the finest step), stop sampling and fetch EVERY 64MB chunk from the CDN,
  byte-compare against local, splice any chunk that differs. Guarantees
  local == CDN byte-for-byte when done (then sha256 must match). Cost = a full
  re-download of the file, so use it only after finer probes stop finding DIFFs.

Usage:
  python kat-repair.py probe <path> <url> <size> [step_mb] [mark] [start_mb]
  python kat-repair.py repair <path> <url> <size> [mark]
  python kat-repair.py fullcmp <path> <url> <size>
  python kat-repair.py verify <path> <expected_sha>
NOTE: repair/fullcmp REQUIRE the URL (argv[3]) — the fetch() uses the global
URL. A repair invocation without it loops forever printing "unknown url type:
'None'" and never writes a byte (hit 2026-08-11; fix applied here and at
C:/AI/).
"""
import sys, os, hashlib, urllib.request, time, socket
socket.setdefaulttimeout(30)

PATH = URL = EXPECTED_SHA = SIZE = MARK = None

def fetch(pos, length):
    req = urllib.request.Request(URL, headers={'Range': f'bytes={pos}-{pos+length-1}'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def probe(step_mb, start_mb=0):
    step = step_mb * 1048576
    local = open(PATH, 'rb')
    diffs = []
    if os.path.exists(MARK):
        with open(MARK) as f:
            diffs = [int(x) for x in f.read().split()]
        print(f'resuming: {len(diffs)} DIFFs already recorded', flush=True)
    pos = start_mb * 1048576
    while pos < SIZE:
        local.seek(pos)
        l = local.read(64)
        try:
            rem = fetch(pos, 64)
            if l != rem:
                diffs.append(pos)
        except Exception as e:
            print(f'ERR at {pos/1e9:.1f}G: {e}', flush=True)
        pos += step
        if len(diffs) and len(diffs) % 20 == 0:
            print(f'  ...{pos/1e9:.1f}G scanned, {len(diffs)} DIFFs so far', flush=True)
    local.close()
    print(f'probe done: {len(diffs)} DIFF positions at {step_mb}MB grid')
    with open(MARK, 'w') as f:
        for d in diffs:
            f.write(f'{d}\n')
    if diffs:
        regions = [[diffs[0], diffs[0]]]
        for d in diffs[1:]:
            if d - regions[-1][1] <= step:
                regions[-1][1] = d
            else:
                regions.append([d, d])
        print('corrupt regions (grid-aligned):')
        for a, b in regions:
            print(f'  {a/1e9:.3f}G .. {b/1e9:.3f}G  ({(b-a)//1048576} MB)')
    return diffs

def repair():
    if not os.path.exists(MARK):
        print('no region file - run probe first'); return
    with open(MARK) as f:
        diffs = [int(x) for x in f.read().split()]
    if not diffs:
        print('no DIFFs recorded - nothing to repair'); return
    margin = 32 * 1048576
    spans = []
    for d in sorted(diffs):
        a, b = max(0, d - margin), min(SIZE, d + margin)
        if spans and a <= spans[-1][1]:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    total = sum(b - a for a, b in spans)
    print(f'repairing {len(spans)} spans, {total/1073741824:.2f} GB total')
    local = open(PATH, 'r+b')
    CHUNK = 256 * 1048576
    for i, (a, b) in enumerate(spans):
        ln = b - a
        print(f'  [{i+1}/{len(spans)}] fetching {a/1e9:.3f}G +{ln/1048576:.0f} MB ...', flush=True)
        written = 0
        while written < ln:
            cstart = a + written
            clen = min(CHUNK, ln - written)
            try:
                data = fetch(cstart, clen)
            except Exception as e:
                print(f'    chunk retry at {cstart/1e9:.3f}G: {e}', flush=True)
                time.sleep(3)
                continue
            local.seek(cstart)
            local.write(data)
            written += len(data)
            if written % CHUNK == 0 or written == ln:
                print(f'    {written/1048576:.0f} MB spliced', flush=True)
        print(f'    span {i+1} done')
    local.close()
    print('repair done')

def fullcmp():
    """Deterministic full-file verify: fetch every 64MB chunk from CDN,
    compare sha256 against local, splice any chunk that differs.
    Guarantees local == CDN byte-for-byte when done."""
    CHUNK = 64 * 1048576
    local = open(PATH, 'r+b')
    pos = 0
    nchunks = spliced = 0
    while pos < SIZE:
        clen = min(CHUNK, SIZE - pos)
        try:
            data = fetch(pos, clen)
        except Exception as e:
            print(f'    chunk retry at {pos/1e9:.3f}G: {e}', flush=True)
            time.sleep(3)
            continue
        local.seek(pos)
        lbytes = local.read(clen)
        nchunks += 1
        if len(lbytes) != len(data) or lbytes != data:
            local.seek(pos)
            local.write(data)
            spliced += 1
            print(f'  DIFF at {pos/1e9:.3f}G +{clen/1048576:.0f} MB -> spliced', flush=True)
        pos += clen
        if nchunks % 64 == 0:
            print(f'  ...{pos/1e9:.1f}G/{SIZE/1e9:.1f}G verified, {spliced} chunks spliced', flush=True)
    local.close()
    print(f'fullcmp done: {nchunks} chunks, {spliced} spliced')

def verify():
    h = hashlib.sha256()
    with open(PATH, 'rb') as f:
        while True:
            chunk = f.read(64 * 1048576)
            if not chunk: break
            h.update(chunk)
    got = h.hexdigest()
    print(f'local  sha256: {got}')
    print(f'expect sha256: {EXPECTED_SHA}')
    print('VERIFY PASS' if got == EXPECTED_SHA else 'VERIFY FAIL')

if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'probe':
        PATH, URL, SIZE = sys.argv[2], sys.argv[3], int(sys.argv[4])
        MARK = sys.argv[6] if len(sys.argv) > 6 else 'C:/AI/kat-repair-regions.txt'
        step = int(sys.argv[5]) if len(sys.argv) > 5 else 32
        start = int(sys.argv[7]) if len(sys.argv) > 7 else 0
        probe(step, start)
    elif cmd == 'repair':
        PATH, URL, SIZE = sys.argv[2], sys.argv[3], int(sys.argv[4])
        MARK = sys.argv[5] if len(sys.argv) > 5 else 'C:/AI/kat-repair-regions.txt'
        repair()
    elif cmd == 'fullcmp':
        PATH, URL, SIZE = sys.argv[2], sys.argv[3], int(sys.argv[4])
        fullcmp()
    elif cmd == 'verify':
        PATH, EXPECTED_SHA = sys.argv[2], sys.argv[3]
        verify()
