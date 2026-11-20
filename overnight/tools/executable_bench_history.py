#!/usr/bin/env python3
"""Read and compare stored meta-bench scorecards.

The agent needs to judge a NEW candidate against what already passed, so
this prints a ranked leaderboard plus the per-case detail for one model.

Usage:
    bench-history [--model NAME] [--json] [--min-score F]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPORTS = Path("/home/jamesontb/overnight/reports")


def load() -> list[dict]:
    out = []
    for p in sorted(REPORTS.glob("metabench-*.json")):
        try:
            d = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        d["_file"] = p.name
        out.append(d)
    out.sort(key=lambda d: -(d.get("verdict", {}).get("score") or 0))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(prog="bench-history")
    ap.add_argument("--model", default=None, help="substring match on label; shows case detail")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-score", type=float, default=None)
    args = ap.parse_args()

    rows = load()
    if args.min_score is not None:
        rows = [r for r in rows if r.get("verdict", {}).get("score", 0) >= args.min_score]

    if args.model:
        match = [r for r in rows if args.model.lower() in r.get("label", "").lower()]
        if args.json:
            print(json.dumps(match, indent=2))
            return 0
        if not match:
            print(f"no scorecard matching {args.model!r}")
            return 1
        for d in match:
            v = d.get("verdict", {})
            print(f"{d['label']}  score={v.get('score')}  {v.get('verdict')} — {v.get('why')}")
            th = d.get("thinking", {})
            print(f"  thinking: seen={th.get('has_reasoning')} answered={th.get('answered')}")
            rt = d.get("routing", {})
            print(f"  routing {rt.get('passed')}/{rt.get('total')}")
            for c in rt.get("cases", []):
                mark = "ok  " if c["pass"] else "MISS"
                print(f"    [{mark}] {c['case']:12s} expect={c['expect']:6s} chose={c['chose']}")
        return 0

    if args.json:
        print(json.dumps([{"label": d["label"], **d.get("verdict", {})} for d in rows], indent=2))
        return 0

    if not rows:
        print("no meta-bench scorecards yet — run meta-bench on a candidate first")
        return 0
    print(f"{'model':34s} {'routing':>8s} {'tps':>7s}  verdict")
    print("-" * 78)
    for d in rows:
        v = d.get("verdict", {})
        rt = d.get("routing", {})
        rf = f"{rt.get('passed',0)}/{rt.get('total',0)}"
        shown = v.get("verdict") or "(withheld)"
        print(f"{d['label'][:34]:34s} {rf:>8s} {v.get('tps',0):>7.1f}  {shown}")
    print("\nVerdicts are withheld on purpose -- known-issues.md#12.")
    print("A single run is not a result (#8). Read the per-case detail before judging.")
    print("Use --model <name> for per-case detail.")
    return 0


if __name__ == "__main__":
    sys.exit(main())