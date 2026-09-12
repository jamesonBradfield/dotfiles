#!/usr/bin/env python3
"""
Watch the reindex ingest for REAL progress.

Why this exists: nvim-resume-monitor.py estimates progress from a chunk counter that
runs non-monotonic (we watched it go 512 -> 206), so its ETA was meaningless and an hour
of zero persisted progress looked like "slow but working". This watches the things that
can only move forward:

  - /documents/status_counts   processed / failed / parsing / analyzing / processing
  - mtimes in the workspace    kv_store_doc_status.json, kv_store_entity_chunks.json,
                               graph_chunk_entity_relation.graphml, kv_store_full_docs.json
  - lane log tails             prompt-eval and tg rates, to see whether the GPUs are
                               actually being fed (a healthy card prefills ~450 t/s;
                               a latched one ~340 - reboot if you see that)

    python3 ~/benchmarks/reindex-watch.py [stall_minutes]     (default 12)

Prints one line per sample and APPENDS to ~/benchmarks/reindex-watch.log.
Read-only: polls HTTP and stats files. Changes nothing.
"""
import json
import os
import sys
import time
import urllib.request
from collections import deque
from datetime import datetime

BASE = "http://127.0.0.1:9626"
WD = "/home/jamesontb/reindex-work"
LOG = "/home/jamesontb/benchmarks/reindex-watch.log"
FILES = ["kv_store_doc_status.json", "kv_store_entity_chunks.json",
         "graph_chunk_entity_relation.graphml", "kv_store_full_docs.json"]
STALL_MIN = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
INTERVAL = 60
ACTIVE = ("parsing", "analyzing", "processing")


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=15) as r:
            return json.load(r)
    except Exception:
        return None


def mtimes():
    out = {}
    for f in FILES:
        p = os.path.join(WD, f)
        out[f] = os.path.getmtime(p) if os.path.exists(p) else 0
    return out


def lane_rate():
    """Tail the lane logs for the most recent generation/prefill rate."""
    res = {}
    for port in (8098, 8099):
        p = f"/home/jamesontb/benchmarks/nvim-rig-{port}.log"
        try:
            with open(p, "rb") as fh:
                fh.seek(max(0, os.path.getsize(p) - 6000))
                lines = fh.read().decode("utf8", "ignore").splitlines()
        except Exception:
            continue
        for ln in reversed(lines):
            if "prompt eval time" in ln and "tokens per second" in ln:
                res[port] = "pp " + ln.strip().split("(")[-1].strip(" )")
                break
            if "tg =" in ln:
                res[port] = "tg " + ln.split("tg =")[-1].strip().split(",")[0]
                break
    return res


def in_flight():
    try:
        d = json.load(open(os.path.join(WD, "kv_store_doc_status.json")))
    except Exception:
        return {}
    from collections import Counter
    return Counter(v.get("status") for v in d.values())


def chunk_lines():
    """Monotonic progress signal: cumulative finished-chunk lines in the server log.

    LightRAG persists per DOCUMENT, not per chunk - we watched graphml and doc_status sit
    frozen for 11 minutes while chunks were being extracted, and kv_store_entity_chunks.json
    had not been touched since the previous day. So neither file mtimes nor the processed
    counter can tell you whether work is happening; a cumulative line count can only go up.
    """
    try:
        with open("/home/jamesontb/benchmarks/nvim-resume-server.log", "rb") as fh:
            return sum(1 for ln in fh if b"extracted" in ln and b"Ent" in ln)
    except Exception:
        return None


def lane_busy():
    """Is either lane actually being fed? Returns the newest activity hint per lane."""
    out = {}
    for port in (8098, 8099):
        p = f"/home/jamesontb/benchmarks/nvim-rig-{port}.log"
        try:
            with open(p, "rb") as fh:
                fh.seek(max(0, os.path.getsize(p) - 3000))
                for ln in reversed(fh.read().decode("utf8", "ignore").splitlines()):
                    if "n_gen" in ln or "prompt eval" in ln:
                        out[port] = ln.strip()[:60]
                        break
        except Exception:
            pass
    return out


def log(msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


log(f"=== reindex-watch up: stall threshold {STALL_MIN:.0f} min, sampling every {INTERVAL}s ===")
hist = deque(maxlen=40)          # (t, processed) for a rolling docs rate
chunk_hist = deque(maxlen=60)    # (t, cumulative chunks) for a rolling chunk rate
last_progress = time.time()
last_processed = None
last_max_mtime = 0.0
last_chunks = None
alarms = 0
down_noted = False

while True:
    st = get("/documents/status_counts")
    ps = get("/documents/pipeline_status")
    # this endpoint nests its payload: {"status_counts": {...}}
    if isinstance(st, dict) and "status_counts" in st:
        st = st["status_counts"]
    mt = mtimes()
    now = time.time()
    max_mt = max(mt.values()) if mt else 0

    if st is None:
        if not down_noted:
            log("!! 9626 not answering - the ingest is NOT running (serverless or crashed). "
                "Check ~/benchmarks/nvim-resume-server.log")
            down_noted = True
        time.sleep(INTERVAL)
        continue
    down_noted = False

    proc = st.get("processed", 0)
    alln = st.get("all", 0)
    failed = st.get("failed", 0)
    active = {k: st.get(k) for k in ACTIVE if st.get(k)}
    job = (ps or {}).get("job_name")
    busy = (ps or {}).get("busy")

    ch = chunk_lines()
    if proc != last_processed or max_mt > last_max_mtime or (ch is not None and ch != last_chunks):
        last_progress = now
    moved = "progress" if now - last_progress < 5 else f"idle {int((now-last_progress)/60)}m"
    last_processed, last_max_mtime, last_chunks = proc, max_mt, ch
    hist.append((now, proc))
    if ch is not None:
        chunk_hist.append((now, ch))

    # rolling rates over the samples we hold (docs for ETA, chunks for liveness)
    rate = None
    if len(hist) > 1 and hist[-1][0] > hist[0][0]:
        dt = (hist[-1][0] - hist[0][0]) / 60.0
        dp = hist[-1][1] - hist[0][1]
        if dt > 1 and dp > 0:
            rate = dp / dt
    eta = ""
    if rate:
        left = (alln - proc - failed) / rate
        eta = f" | {rate:.1f} docs/min, {left/60:.1f}h left -> ~{time.strftime('%H:%M', time.localtime(now + left*60))}"
    crate = ""
    if len(chunk_hist) > 1 and chunk_hist[-1][1] > chunk_hist[0][1]:
        dts = (chunk_hist[-1][0] - chunk_hist[0][0]) / 60.0
        if dts > 1:
            crate = (f" | chunks {chunk_hist[-1][1]} "
                     f"({(chunk_hist[-1][1]-chunk_hist[0][1])/dts:.1f}/min)")

    lanes = lane_rate()
    ltxt = " ".join(f"{k}:{v}" for k, v in lanes.items()) or "no recent lane activity"
    log(f"docs {proc}/{alln} (failed {failed}) {active or 'no active docs'} | {moved}"
        f"{crate}{eta} | {ltxt}")

    if now - last_progress > STALL_MIN * 60:
        alarms += 1
        log(f"!!! STALL: no persisted progress and no docs processed for {int((now-last_progress)/60)} min "
            f"(alarm #{alarms})")
        log(f"    job={job} busy={busy}   in-flight by status: {dict(in_flight())}")
        log(f"    last workspace writes: " + ", ".join(
            f"{f}={time.strftime('%H:%M', time.localtime(m)) if m else 'never'}" for f, m in mt.items()))
        log("    next steps: tail ~/benchmarks/nvim-resume-server.log; if the lanes show pp ~340 t/s "
            "the V320 is latched (reboot); if lanes are idle, the pipeline is stuck in a state "
            "the LLM never sees.")

    time.sleep(INTERVAL)
