#!/usr/bin/env python3
"""termv4 watcher — polls the termination_probe output, posts to Telegram on arm completion.

Events (each fired once, deduped via state file):
  E1  base.jsonl reaches 413  -> base arm report
  E2  sft.jsonl  reaches 413  -> final paired report (base@1024 vs base@2048 vs sft@2048)
  E3  termv4 unit inactive while E2 unfired -> failure alert with log tail

No LLM involved: hermes send reuses the gateway bot token directly.
"""
import json
import math
import os
import subprocess
import time

OUTDIR = os.environ.get("TERMV4_OUTDIR", "/mnt/newvolume/AI/eagle4-diag/results/term_v4")
BASE1024 = "/mnt/newvolume/AI/eagle4-diag/results/term_v2/termv2_base.jsonl"
SFT1024 = "/mnt/newvolume/AI/eagle4-diag/results/term_v2/termv2_sft.jsonl"
LOG = "/tmp/termv4.log"
STATE = os.environ.get("TERMV4_STATE", "/tmp/termv4-watch.state")
TARGET = os.environ.get("TERMV4_TARGET", "telegram:-1004314641716:4026")
TOTAL = int(os.environ.get("TERMV4_TOTAL", "413"))
WORK = "/home/jamesontb/.config/hermes/cache/scratch"


def load(path):
    rows = []
    try:
        with open(path) as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    rows.append(json.loads(ln))
                except json.JSONDecodeError:
                    continue  # trailing partial write
    except FileNotFoundError:
        return []
    return rows


def count(path):
    return len(load(path))


def mcnemar(b, c):
    """exact two-sided binomial p for discordant pairs b, c"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) * (0.5 ** n)
    return min(1.0, 2 * tail)


def paired(rows_old, rows_new, field="clean"):
    m = {r.get("i"): r for r in rows_new}
    both = [(r, m[r["i"]]) for r in rows_old if r.get("i") in m]
    tt = sum(1 for a, b in both if a.get(field) and b.get(field))
    tf = sum(1 for a, b in both if a.get(field) and not b.get(field))
    ft = sum(1 for a, b in both if not a.get(field) and b.get(field))
    ff = sum(1 for a, b in both if not a.get(field) and not b.get(field))
    return both, tt, tf, ft, ff, mcnemar(tf, ft)


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def pctl(xs, q):
    if not xs:
        return 0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def base_report():
    b = load(os.path.join(OUTDIR, "base.jsonl"))
    n = len(b)
    closed = [r for r in b if r.get("closed")]
    clean = sum(1 for r in b if r.get("clean"))
    tac = sum(1 for r in b if r.get("tool_after_close"))
    L = ["**termv4 base arm @2048 — done** (n=%d)" % n]
    L.append("clean %d/%d = %.1f%% ; closed %d = %.1f%%"
             % (clean, n, pct(clean, n), len(closed), pct(len(closed), n)))
    L.append("cap-hits %d ; post-close tool calls %d (%.1f%%)"
             % (sum(1 for r in b if r.get("hit_budget")), tac, pct(tac, n)))
    b1 = load(BASE1024)
    if b1:
        both, tt, tf, ft, ff, p = paired(b1, b)
        newly = [y for x, y in both if not x.get("closed") and y.get("closed")]
        capped = sum(1 for x, y in both if not x.get("closed"))
        L.append("")
        L.append("paired vs @1024 (n=%d): clean %d→%d, fixed %d, broken %d, McNemar p=%.2g"
                 % (len(both), tt + tf, tt + ft, ft, tf, p))
        if capped:
            L.append("of %d capped-at-1024, %d close at 2048 = %.1f%%"
                     % (capped, len(newly), pct(len(newly), capped)))
        ca = [y.get("close_at") or 0 for y in newly]
        if ca:
            L.append("their close_at median %d, p90 %d, max %d"
                     % (pctl(ca, .5), pctl(ca, .9), max(ca)))
    L.append("")
    L.append("SFT arm next, ~4.6 h.")
    return "\n".join(L)


def final_report():
    b = load(os.path.join(OUTDIR, "base.jsonl"))
    s = load(os.path.join(OUTDIR, "sft.jsonl"))
    L = ["**termv4 complete** (base n=%d, sft n=%d)" % (len(b), len(s))]
    for name, rows in (("base", b), ("sft", s)):
        n = len(rows)
        L.append("%s @2048: clean %d/%d = %.1f%% ; closed %.1f%% ; cap-hits %d ; post-close tools %d"
                 % (name, sum(1 for r in rows if r.get("clean")), n,
                    pct(sum(1 for r in rows if r.get("clean")), n),
                    pct(sum(1 for r in rows if r.get("closed")), n),
                    sum(1 for r in rows if r.get("hit_budget")),
                    sum(1 for r in rows if r.get("tool_after_close"))))
    b1, s1 = load(BASE1024), load(SFT1024)
    if b1:
        both, tt, tf, ft, ff, p = paired(b1, b)
        L.append("")
        L.append("base 1024→2048 clean: %d→%d, fixed %d, broken %d, p=%.2g (n=%d)"
                 % (tt + tf, tt + ft, ft, tf, p, len(both)))
    if b and s:
        both, tt, tf, ft, ff, p = paired(b, s, "clean")
        L.append("sft vs base @2048 clean: %d→%d, fixed %d, broken %d, p=%.2g (n=%d)"
                 % (tt + tf, tt + ft, ft, tf, p, len(both)))
        both, tt, tf, ft, ff, p = paired(b, s, "closed")
        L.append("sft vs base @2048 closed: %d→%d, fixed %d, broken %d, p=%.2g"
                 % (tt + tf, tt + ft, ft, tf, p))
    if b1 and s1 and b and s:
        both, tt, tf, ft, ff, p = paired(b1, s1)
        L.append("")
        L.append("reference — base vs sft @1024 (same trace set): %d→%d, p=%.2g"
                 % (tt + tf, tt + ft, p))
    L.append("")
    L.append("Claim released when the unit exited.")
    return "\n".join(L)


def failure_report(why):
    tail = ""
    try:
        tail = subprocess.run(["tail", "-6", LOG], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        pass
    return ("**termv4 stopped early** — %s\nbase=%d sft=%d\n```\n%s\n```"
            % (why, count(os.path.join(OUTDIR, "base.jsonl")),
               count(os.path.join(OUTDIR, "sft.jsonl")), tail.strip()))


def send(text):
    r = subprocess.run(["hermes", "send", "--to", TARGET, text],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        with open("/tmp/termv4-watch.err", "a") as fh:
            fh.write("%s send failed rc=%d %s %s\n"
                     % (time.strftime("%F %T"), r.returncode, r.stdout, r.stderr))
    return r.returncode


def fired():
    try:
        with open(STATE) as fh:
            return set(fh.read().split())
    except FileNotFoundError:
        return set()


def mark(ev):
    with open(STATE, "a") as fh:
        fh.write(ev + "\n")


def active():
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", "termv4"],
                           capture_output=True, text=True, timeout=30)
    except Exception:
        return "unknown"
    s = r.stdout.strip()
    return s or "unknown"


def main():
    os.makedirs(WORK, exist_ok=True)
    while True:
        done = fired()
        bc = count(os.path.join(OUTDIR, "base.jsonl"))
        sc = count(os.path.join(OUTDIR, "sft.jsonl"))
        if "E1" not in done and bc >= TOTAL:
            send(base_report())
            mark("E1")
            continue
        if "E2" not in done and sc >= TOTAL:
            send(final_report())
            mark("E2")
            return
        if "E3" not in done and active() in ("inactive", "failed"):
            if "E2" not in done:
                send(failure_report("unit inactive with sft=%d/%d" % (sc, TOTAL)))
                mark("E3")
            return
        time.sleep(60)


if __name__ == "__main__":
    import sys
    if "--dry" in sys.argv:
        print(base_report())
        print("\n" + "=" * 60 + "\n")
        print(final_report())
    else:
        main()
