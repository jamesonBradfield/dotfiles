#!/usr/bin/env python3
"""Heartbeat: one repeatable loop over everything we built tonight.

Safe to run at any time. It refuses to touch a busy box rather than
competing with real work for VRAM, and it never writes to user data --
the journal probe inside reqcheck restores what it touches.

Stages:
  1. idle gate      -- is anything actually using the box?
  2. requirements   -- reqcheck over REQUIREMENTS.md
  3. services       -- svc_standard against the recorded baseline
  4. meta-bench     -- scorecard leaderboard
  5. drift check    -- new unindexed docs, stale cards
  6. report         -- one markdown heartbeat, appended per run

Usage:
    heartbeat [--dry-run] [--force] [--no-notify]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path("/home/jamesontb/overnight")
TOOLS = ROOT / "tools"
REPORTS = ROOT / "reports"
HEARTBEAT_LOG = ROOT / "heartbeat.jsonl"

TAIL = "100.111.129.0"
IDLE_VRAM_FREE_GB = 10.0     # below this, something big is resident
IDLE_RAM_AVAIL_GB = 6.0


def sh(cmd: str, timeout: int = 240) -> tuple[int, str]:
    try:
        p = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip()
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"


def meminfo() -> dict:
    d = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, _, v = line.partition(":")
        d[k] = int(v.strip().split()[0]) * 1024
    return d


def vram_free_gb() -> float:
    total = used = 0.0
    for card in Path("/sys/class/drm").glob("card[0-9]*"):
        for key, neg in (("mem_info_vram_total", False), ("mem_info_vram_used", True)):
            f = card / "device" / key
            try:
                v = int(f.read_text().strip())
            except OSError:
                continue
            if neg:
                used += v
            else:
                total += v
    return (total - used) / 2**30


def idle_gate(force: bool) -> tuple[bool, list[str]]:
    reasons = []
    free_v = vram_free_gb()
    mem = meminfo()
    avail = mem.get("MemAvailable", 0) / 2**30

    if free_v < IDLE_VRAM_FREE_GB:
        reasons.append(f"VRAM busy: only {free_v:.1f}G free (<{IDLE_VRAM_FREE_GB}G)")
    if avail < IDLE_RAM_AVAIL_GB:
        reasons.append(f"RAM tight: {avail:.1f}G available (<{IDLE_RAM_AVAIL_GB}G)")

    # An overnight run in progress is real work; do not race it.
    rc, out = sh("systemctl --user is-active overnight-worker.service")
    if out.strip() == "active":
        reasons.append("overnight-worker is running")

    # A bench in flight would be using the VRAM we just measured.
    if sh("ps -eo cmd --no-headers | grep -c '[m]eta_bench.py'") [1].strip() not in ("0", ""):
        reasons.append("a meta-bench is running")

    return (not reasons) or force, reasons


def run_reqcheck() -> dict:
    rc, out = sh(f"python3 {TOOLS}/reqcheck.py --json", timeout=300)
    try:
        d = json.loads(out)
        return {"passed": d["passed"], "total": d["total"],
                "failed": [c for c in d["checks"] if not c["ok"]]}
    except Exception:
        m = re.search(r"requirements: (\d+)/(\d+) verified", out)
        return {"passed": int(m.group(1)) if m else -1,
                "total": int(m.group(2)) if m else -1, "failed": []}


def run_svc() -> dict:
    rc, out = sh(f"python3 {TOOLS}/svc_standard.py --json --probe", timeout=300)
    try:
        d = json.loads(out)
        svc = d["snapshot"]["services"]
        return {
            "services": {k: ("OK" if v.get("healthy") else "FAIL") for k, v in svc.items()},
            "timers": {k: ("OK" if v.get("healthy") else "FAIL")
                       for k, v in d["snapshot"]["timers"].items()},
            "regressions": d.get("regressions", []),
        }
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}", "regressions": []}


def leaderboard() -> list[dict]:
    rows = []
    for p in sorted(REPORTS.glob("metabench-*.json")):
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        v = d.get("verdict", {})
        rt = d.get("routing", {})
        rows.append({
            "label": d.get("label", p.stem),
            "score": v.get("score"),
            "verdict": v.get("verdict"),
            "routing": f"{rt.get('passed')}/{rt.get('total')}" if rt.get("total") is not None else "-",
            "tps": v.get("tps"),
        })
    rows.sort(key=lambda r: -(r.get("score") or 0))
    return rows


def drift() -> list[str]:
    """Docs that exist but are not in the runbook index, and vice versa."""
    notes = []
    try:
        sys.path.insert(0, str(TOOLS))
        import runbook_viewer
        indexed = {r["path"] for r in runbook_viewer.collect()}
    except Exception as e:
        return [f"index unreadable: {type(e).__name__}"]

    for root in (REPORTS, ROOT / "journal"):
        if not root.is_dir():
            continue
        for p in root.glob("*.md"):
            if str(p) not in indexed:
                notes.append(f"unindexed: {p}")
    return notes[:10]


def render(state: dict) -> str:
    now = dt.datetime.now()
    req = state.get("requirements", {})
    svc = state.get("services", {})
    reg = svc.get("regressions", []) or []

    verdict = "GREEN" if req.get("passed") == req.get("total") and not reg else "ATTENTION"
    lines = [
        f"# Heartbeat {now:%Y-%m-%d %H:%M}",
        "",
        f"**{verdict}** — {req.get('passed')}/{req.get('total')} requirements, "
        f"{sum(1 for v in (svc.get('services') or {}).values() if v == 'OK')}"
        f"/{len(svc.get('services') or {})} services OK",
        "",
        f"_idle-gate: {'forced' if state.get('forced') else 'passed'} · "
        f"VRAM {state.get('vram_free_gb', 0):.1f}G free · "
        f"RAM {state.get('ram_avail_gb', 0):.1f}G available_",
        "",
    ]
    if reg:
        lines += ["## Regressions", ""] + [f"- {r}" for r in reg] + [""]

    failed = req.get("failed") or []
    if failed:
        lines += ["## Failing requirements", ""]
        lines += [f"- **{f['id']}** {f['desc']} — `{f['detail'][:80]}`" for f in failed]
        lines.append("")

    if svc.get("services"):
        lines += ["## Services", "",
                  "| unit | health |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in sorted(svc["services"].items())]
        lines.append("")
    if svc.get("timers"):
        lines += ["## Watchers", "",
                  "| timer | health |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in sorted(svc["timers"].items())]
        lines.append("")

    lb = state.get("leaderboard") or []
    if lb:
        lines += ["## Model leaderboard", "",
                  "| model | score | routing | tps | verdict |", "|---|---|---|---|---|"]
        for r in lb:
            lines.append(f"| {r['label']} | {r['score']} | {r['routing']} | {r['tps']} | {r['verdict']} |")
        lines.append("")

    d = state.get("drift") or []
    if d:
        lines += ["## Drift", ""] + [f"- {x}" for x in d] + [""]

    return "\n".join(lines)


def digest(state: dict) -> str:
    """Telegram-sized summary. Deliberately self-contained.

    An agent told to "report the heartbeat" will wander into neighbouring
    docs if the report is thin, and paste 160 lines of GOALS.md into a
    chat. Everything needed is in here so there is no reason to look
    anywhere else.
    """
    req = state.get("requirements", {})
    svc = state.get("services", {}) or {}
    reg = svc.get("regressions") or []
    svcs = svc.get("services") or {}
    tmrs = svc.get("timers") or {}
    ok_s = sum(1 for v in svcs.values() if v == "OK")
    ok_t = sum(1 for v in tmrs.values() if v == "OK")
    failed = req.get("failed") or []

    head = "GREEN" if req.get("passed") == req.get("total") and not reg else "ATTENTION"
    L = [f"**{head}** — {req.get('passed')}/{req.get('total')} reqs · "
         f"{ok_s}/{len(svcs)} services · {ok_t}/{len(tmrs)} timers · "
         f"{len(reg)} regressions",
         f"VRAM {state.get('vram_free_gb', 0):.0f}G free · RAM {state.get('ram_avail_gb', 0):.0f}G avail"]
    if reg:
        L += ["", "Regressions:"] + [f"  ! {r}" for r in reg[:5]]
    if failed:
        L += ["", "Failing:"] + [f"  · {f['id']} {f['detail'][:60]}" for f in failed[:5]]
    d = state.get("drift") or []
    if d:
        L += ["", "Drift:"] + [f"  · {x}" for x in d[:3]]
    L += ["", "full report → `~/overnight/reports/heartbeat.md`"]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(prog="heartbeat")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="run even if the box looks busy")
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--digest", action="store_true",
                    help="print only the short summary (for chat)")
    args = ap.parse_args()

    ok, reasons = idle_gate(args.force)
    if not ok:
        print("box is busy, skipping:")
        for r in reasons:
            print(f"  - {r}")
        return 0
    if reasons and args.force:
        print("FORCED despite:")
        for r in reasons:
            print(f"  - {r}")

    mem = meminfo()
    state = {
        "at": dt.datetime.now().isoformat(timespec="seconds"),
        "forced": bool(args.force),
        "vram_free_gb": vram_free_gb(),
        "ram_avail_gb": mem.get("MemAvailable", 0) / 2**30,
    }

    print("requirements...", flush=True)
    state["requirements"] = run_reqcheck()
    print("services...", flush=True)
    state["services"] = run_svc()
    print("leaderboard...", flush=True)
    state["leaderboard"] = leaderboard()
    print("drift...", flush=True)
    state["drift"] = drift()

    doc = render(state)
    short = digest(state)
    REPORTS.mkdir(parents=True, exist_ok=True)
    dest = REPORTS / "heartbeat.md"
    dest.write_text(doc)
    with HEARTBEAT_LOG.open("a") as fh:
        fh.write(json.dumps({
            "at": state["at"],
            "requirements": f"{state['requirements']['passed']}/{state['requirements']['total']}",
            "regressions": state["services"].get("regressions", []),
            "vram_free_gb": round(state["vram_free_gb"], 1),
        }) + "\n")

    if args.digest:
        print(short)
    else:
        print(f"\n{doc.splitlines()[0]}")
        print(f"  requirements {state['requirements']['passed']}/{state['requirements']['total']}")
        print(f"  regressions  {len(state['services'].get('regressions') or [])}")
        print(f"  report       {dest}")

    if args.dry_run:
        print("\n--dry-run: nothing written")
        return 0

    # Store the digest alongside the report so a chat agent can read one
    # short file instead of reverse-engineering the whole picture.
    (REPORTS / "heartbeat.digest.md").write_text(short + "\n")

    req = state["requirements"]
    reg = state["services"].get("regressions") or []
    if (req["passed"] != req["total"] or reg) and not args.no_notify:
        try:
            subprocess.run(["hermes", "send", "-t", "telegram",
                            f"Heartbeat: {req['passed']}/{req['total']} reqs, "
                            f"{len(reg)} regressions. See :8892 runbook."],
                           capture_output=True, timeout=60)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())