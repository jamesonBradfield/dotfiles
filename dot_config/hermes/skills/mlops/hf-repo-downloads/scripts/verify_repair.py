#!/usr/bin/env python3
"""verify_repair.py - hash-verify a downloaded file and splice-repair corrupt spans.

A resumed/multi-writer download can land the EXACT expected byte count with a
corrupted middle region (scattered patches). This tool:

  probe  - byte-compare local vs CDN on a grid (default 32 MB) -> DIFF spans
  repair - re-fetch each DIFF span (with margin) from the CDN and splice
  verify - sha256 the local file and compare against the expected hash

Usage:
  python verify_repair.py <mode> <local_path> <resolve_url> [expected_sha256] [step_mb]

  <mode>: probe | repair | verify
  <local_path>:  absolute path to the downloaded file (Windows path, e.g. F:/models/...)
  <resolve_url>: https://huggingface.co/<repo>/resolve/main/<file>
  [expected_sha256]: 64-hex official hash; get it from the resolve URL's
                     X-Linked-ETag header:  curl -sI -L "<resolve_url>"
  [step_mb]: probe grid step (default 32)

Example:
  python verify_repair.py probe F:/models/x.gguf \
    "https://huggingface.co/repo/resolve/main/x.gguf" <sha256>
  python verify_repair.py repair F:/models/x.gguf <url>
  python verify_repair.py verify F:/models/x.gguf <url> <sha256>

Notes:
- Scattered-patch signature (start/end MATCH, middle DIFF) = splice-repairable.
  Everything-after-a-point DIFF = shifted download, re-fetch the whole file.
- Probe does one small ranged GET per grid step; a 37.8 GB file at 32 MB grid
  is ~1180 requests (~10-20 min). Use a coarse step first, then narrow.
- Repair fetches each DIFF span + 32 MB margin (MARGIN >= one grid step is
  REQUIRED: corruption can start a full step before the first DIFF grid point
  — 2026-08-10 Genesis: NaN block at 6.4194G, first DIFF grid point 6.442G on
  a 32 MB grid; the old 8 MB margin would have missed it). A 37.8 GB file with
  a ~4 GB corrupt band costs ~4 GB of transfer instead of 37.8 GB.
- Repair fetches are chunked (256 MB) with retry: single huge range GETs hit
  CDN timeouts, and long-lived connections get throttled to ~1 MiB/s.
- Always run `verify` after `repair`; if it still fails, the corruption was
  finer than the probe grid — re-probe at a smaller step and repair again.
- Mind endianness when inspecting fp16 hex: bytes `fc 09` little-endian decode
  to fp16 0x09FC (a normal scale), NOT NaN. Use struct.unpack('<e', ...).
"""
import hashlib
import os
import struct
import sys
import urllib.request

CHUNK = 64 * 1048576      # read chunk for hashing
MARGIN = 32 * 1048576     # splice margin around each DIFF point (32 MB: corruption can start
                          # up to one grid step before the first DIFF point; 8 MB missed it
                          # in the 2026-08-10 Genesis repair - NaN block was 22 MB before grid)
FETCH_CHUNK = 256 * 1048576  # per-range fetch size for repair (CDN throttle + timeout safety)
REGION_FILE = None         # set in main: <local_path>.regions


def fetch(url, pos, length):
    req = urllib.request.Request(url, headers={"Range": f"bytes={pos}-{pos+length-1}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def probe(path, url, step_mb):
    step = step_mb * 1048576
    size = os.path.getsize(path)
    diffs = []
    with open(path, "rb") as f:
        pos = 0
        while pos < size:
            f.seek(pos)
            local = f.read(64)
            try:
                remote = fetch(url, pos, 64)
                if local != remote:
                    diffs.append(pos)
            except Exception as e:
                print(f"ERR at {pos/1e9:.1f}G: {e}")
            pos += step
    print(f"probe done: {len(diffs)} DIFF positions at {step_mb} MB grid")
    with open(REGION_FILE, "w") as f:
        for d in diffs:
            f.write(f"{d}\n")
    if diffs:
        regions = [[diffs[0], diffs[0]]]
        for d in diffs[1:]:
            if d - regions[-1][1] <= step:
                regions[-1][1] = d
            else:
                regions.append([d, d])
        print("corrupt regions (grid-aligned):")
        for a, b in regions:
            print(f"  {a/1e9:.3f}G .. {b/1e9:.3f}G  ({(b-a)//1048576} MB)")
    return diffs


def repair(path, url):
    if not os.path.exists(REGION_FILE):
        print("no region file — run probe first")
        return
    with open(REGION_FILE) as f:
        diffs = [int(x) for x in f.read().split()]
    if not diffs:
        print("no DIFFs recorded — nothing to repair")
        return
    size = os.path.getsize(path)
    spans = []
    for d in sorted(diffs):
        a, b = max(0, d - MARGIN), min(size, d + MARGIN)
        if spans and a <= spans[-1][1]:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    total = sum(b - a for a, b in spans)
    print(f"repairing {len(spans)} spans, {total/1073741824:.2f} GB total")
    with open(path, "r+b") as f:
        for i, (a, b) in enumerate(spans):
            ln = b - a
            print(f"  [{i+1}/{len(spans)}] fetching {a/1e9:.3f}G +{ln/1048576:.0f} MB ...", flush=True)
            # fetch in chunks with retry: single huge range GETs can hit CDN
            # timeouts, and long-lived connections get throttled to ~1 MiB/s
            written = 0
            while written < ln:
                cstart = a + written
                clen = min(FETCH_CHUNK, ln - written)
                try:
                    data = fetch(url, cstart, clen)
                except Exception as e:
                    print(f"    chunk retry at {cstart/1e9:.3f}G: {e}", flush=True)
                    import time; time.sleep(3)
                    continue
                f.seek(cstart)
                f.write(data)
                written += len(data)
                if written % FETCH_CHUNK == 0 or written == ln:
                    print(f"    {written/1048576:.0f} MB spliced", flush=True)
            print(f"    span {i+1} done")
    print("repair done — run verify next")


def verify(path, expected):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
    got = h.hexdigest()
    print(f"local  sha256: {got}")
    if expected:
        print(f"expect sha256: {expected}")
        print("VERIFY PASS" if got == expected else "VERIFY FAIL")
    else:
        print("(no expected hash given — compare manually)")
    return got == expected


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(1)
    mode, path, url = sys.argv[1], sys.argv[2], sys.argv[3]
    expected = sys.argv[4] if len(sys.argv) > 4 else None
    step_mb = int(sys.argv[5]) if len(sys.argv) > 5 else 32
    global REGION_FILE
    REGION_FILE = path + ".regions"
    if mode == "probe":
        probe(path, url, step_mb)
    elif mode == "repair":
        repair(path, url)
    elif mode == "verify":
        verify(path, expected)
    else:
        print(f"unknown mode {mode}")
        sys.exit(1)


if __name__ == "__main__":
    main()
