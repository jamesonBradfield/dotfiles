#!/usr/bin/env python3
"""Durable benchmark ledger.

The problem this solves: benchmark data is scattered across
  reports/metabench-*.json   (meta-bench scorecards)
  benchmarks/*.json          (llama.cpp bench outputs)
  benchmarks/*.log           (raw logs)
  overnight/reports/*.md     (narrative reports)
each with a different schema. Every new session re-parses the same files
and re-discovers the same data.

This tool normalizes all of it into one append-only CSV that a spreadsheet
can open. One row per run. Columns are stable. New runs append; nothing is
rewritten.

Usage:
    bench-ledger                     # rebuild ledger from all sources
    bench-ledger --query             # show all rows, newest first
    bench-ledger --model NAME        # filter by model substring
    bench-ledger --diff MODEL        # compare two runs of the same model
    bench-ledger --json              # JSON output
    bench-ledger --csv               # CSV output (default)
    bench-ledger --sources           # show what was found, per source
    bench-ledger --stats             # summary: rows, models, date range
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path("/home/jamesontb/overnight")
REPORTS = ROOT / "reports"
BENCH = Path("/home/jamesontb/benchmarks")
LEDGER = ROOT / "benchmark-ledger.csv"

COLUMNS = [
    "timestamp",
    "source",
    "label",
    "model_path",
    "model_name",
    "quant",
    "size_gb",
    "params_b",
    "ctx",
    "parallel",
    "gpu_layers",
    "device",
    "routing_passed",
    "routing_total",
    "tps_median",
    "tps_samples",
    "cold_load_s",
    "thinking",
    "score",
    "verdict",
    "report_slug",
    "notes",
]


def _parse_metabench(path: Path) -> list[dict]:
    try:
        d = json.loads(path.read_text())
    except Exception:
        return []
    rows = []
    r = d.get("routing", {})
    t = d.get("throughput", {})
    th = d.get("thinking", {})
    rows.append({
        "timestamp": d.get("timestamp", ""),
        "source": "metabench",
        "label": d.get("label", ""),
        "model_path": d.get("model", ""),
        "model_name": Path(d.get("model", "")).stem if d.get("model") else "",
        "quant": _guess_quant(d.get("model", "")),
        "size_gb": _size_gb(d.get("model", "")),
        "params_b": "",
        "ctx": d.get("ctx", ""),
        "parallel": d.get("parallel", ""),
        "gpu_layers": "",
        "device": "",
        "routing_passed": r.get("passed", ""),
        "routing_total": r.get("total", ""),
        "tps_median": t.get("tps_median", ""),
        "tps_samples": ";".join(str(x) for x in t.get("tps_samples", [])),
        "cold_load_s": d.get("cold_load_s", ""),
        "thinking": "yes" if th.get("has_reasoning") else "no" if "has_reasoning" in th else "",
        "score": d.get("score", "") if d.get("score") is not None else "",
        "verdict": d.get("verdict", "") if d.get("verdict") else "",
        "report_slug": "",
        "notes": d.get("why", "")[:200] if d.get("why") else "",
    })
    return rows


def _parse_llamabench(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text())
    except Exception:
        return []
    if not isinstance(data, list):
        data = [data]
    rows = []
    for run in data:
        if not isinstance(run, dict):
            continue
        mpath = run.get("model_filename", run.get("model", ""))
        rows.append({
            "timestamp": "",
            "source": "llamabench",
            "label": path.stem,
            "model_path": mpath,
            "model_name": Path(mpath).stem if mpath else "",
            "quant": _guess_quant(mpath),
            "size_gb": _size_gb(mpath),
            "params_b": f"{run.get('model_n_params', 0) / 1e9:.1f}" if run.get("model_n_params") else "",
            "ctx": run.get("n_ctx", ""),
            "parallel": "",
            "gpu_layers": run.get("n_gpu_layers", ""),
            "device": run.get("devices", run.get("main_gpu", "")),
            "routing_passed": "",
            "routing_total": "",
            "tps_median": "",
            "tps_samples": "",
            "cold_load_s": "",
            "thinking": "",
            "score": "",
            "verdict": "",
            "report_slug": "",
            "notes": f"llama.cpp commit {run.get('build_commit', '?')}",
        })
    return rows


def _guess_quant(model_path: str) -> str:
    p = Path(model_path).stem.upper()
    quants = ["IQ4_XS", "IQ4_NL", "Q4_K_M", "Q4_K_S", "Q4_0", "Q4_1",
              "IQ3_XXS", "IQ3_S", "Q3_K_M", "Q3_K_S",
              "IQ2_XXS", "IQ2_XS", "IQ2_S", "Q2_K",
              "Q8_0", "Q6_K", "Q5_K_M", "Q5_K_S",
              "BF16", "F16", "F32", "IQ2_MIX", "APEX-I"]
    for q in quants:
        if q in p:
            return q
    return ""


def _size_gb(model_path: str) -> str:
    try:
        return f"{Path(model_path).stat().st_size / 2**30:.2f}"
    except OSError:
        return ""


def rebuild() -> list[dict]:
    rows: list[dict] = []
    seen: set[tuple] = set()

    for p in sorted(REPORTS.glob("metabench-*.json")):
        for r in _parse_metabench(p):
            key = (r["label"], r["model_path"], r["routing_passed"])
            if key not in seen:
                seen.add(key)
                rows.append(r)

    for p in sorted(BENCH.glob("*.json")):
        for r in _parse_llamabench(p):
            key = (r["label"], r["model_path"], r["ctx"])
            if key not in seen:
                seen.add(key)
                rows.append(r)

    for p in sorted(BENCH.glob("*.log.json")):
        for r in _parse_llamabench(p):
            key = (r["label"], r["model_path"], r["ctx"])
            if key not in seen:
                seen.add(key)
                rows.append(r)

    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLUMNS})


def read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def cmd_rebuild(args):
    rows = rebuild()
    write_csv(rows, LEDGER)
    print(f"wrote {len(rows)} rows to {LEDGER}")
    by_src: dict[str, int] = {}
    for r in rows:
        by_src[r["source"]] = by_src.get(r["source"], 0) + 1
    for src, n in sorted(by_src.items()):
        print(f"  {src:12s} {n}")
    return 0


def cmd_query(args):
    rows = read_csv(LEDGER)
    if args.model:
        rows = [r for r in rows if args.model.lower() in r["model_name"].lower()
                or args.model.lower() in r["label"].lower()]
    rows.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
    if args.json:
        print(json.dumps(rows, indent=2))
    elif args.csv:
        print(",".join(COLUMNS))
        for r in rows:
            print(",".join(str(r.get(c, "")) for c in COLUMNS))
    else:
        print(f"{'label':30s} {'quant':10s} {'size':>6s} {'ctx':>7s} "
              f"{'route':>6s} {'tps':>5s} {'think':>5s}  source")
        print("-" * 100)
        for r in rows:
            route = f"{r['routing_passed']}/{r['routing_total']}" if r["routing_passed"] else ""
            print(f"{r['label'][:30]:30s} {r['quant'][:10]:10s} "
                  f"{r['size_gb']:>6s} {str(r['ctx']):>7s} "
                  f"{route:>6s} {str(r['tps_median'])[:5]:>5s} "
                  f"{r['thinking'][:5]:>5s}  {r['source']}")
        print(f"\n{len(rows)} rows")
    return 0


def cmd_diff(args):
    """Compare two runs of the same model. Shows what changed."""
    rows = read_csv(LEDGER)
    matches = [r for r in rows
               if args.model.lower() in r["model_name"].lower()
               or args.model.lower() in r["label"].lower()]
    if len(matches) < 2:
        print(f"need at least 2 runs for --model {args.model!r}, found {len(matches)}")
        return 1

    # sort by timestamp (empty timestamps go last)
    matches.sort(key=lambda r: r.get("timestamp", "9999"))
    a, b = matches[0], matches[-1]

    print(f"Comparing two runs of {args.model!r}:")
    print(f"  OLD: {a['label']:30s} {a['timestamp'] or '(no ts)':20s} "
          f"routing={a['routing_passed']}/{a['routing_total'] or '?'} "
          f"tps={a['tps_median'] or '?'}")
    print(f"  NEW: {b['label']:30s} {b['timestamp'] or '(no ts)':20s} "
          f"routing={b['routing_passed']}/{b['routing_total'] or '?'} "
          f"tps={b['tps_median'] or '?'}")
    print()

    fields = ["routing_passed", "routing_total", "tps_median", "ctx",
              "quant", "size_gb", "thinking", "score", "verdict", "notes"]
    print(f"{'field':20s} {'OLD':>25s} {'NEW':>25s} {'changed':>8s}")
    print("-" * 82)
    for f in fields:
        old = a.get(f, "") or ""
        new = b.get(f, "") or ""
        changed = "YES" if old != new else ""
        print(f"{f:20s} {str(old)[:25]:>25s} {str(new)[:25]:>25s} {changed:>8s}")

    # verdict interpretation
    print()
    old_r = int(a["routing_passed"]) if a["routing_passed"] else None
    new_r = int(b["routing_passed"]) if b["routing_passed"] else None
    old_t = int(a["routing_total"]) if a["routing_total"] else None
    new_t = int(b["routing_total"]) if b["routing_total"] else None
    if old_r is not None and new_r is not None:
        diff = new_r - old_r
        if diff > 0:
            print(f"routing IMPROVED by {diff} case(s)")
        elif diff < 0:
            print(f"routing REGRESSED by {abs(diff)} case(s)")
        else:
            print(f"routing UNCHANGED ({new_r}/{new_t})")
    return 0


def cmd_sources(args):
    sources = {
        "metabench": list(REPORTS.glob("metabench-*.json")),
        "llamabench": list(BENCH.glob("*.json")),
        "log": list(BENCH.glob("*.log.json")),
    }
    for name, files in sources.items():
        print(f"{name}: {len(files)} files")
        for f in sorted(files)[:5]:
            print(f"  {f.name}")
        if len(files) > 5:
            print(f"  ... and {len(files) - 5} more")
    return 0


def cmd_stats(args):
    rows = read_csv(LEDGER)
    if not rows:
        print("no ledger yet -- run bench-ledger (rebuild)")
        return 1
    models = {r["model_name"] for r in rows if r["model_name"]}
    quants = {r["quant"] for r in rows if r["quant"]}
    routed = [r for r in rows if r["routing_passed"]]
    print(f"rows:      {len(rows)}")
    print(f"models:    {len(models)}")
    print(f"quants:    {len(quants)}")
    print(f"routed:    {len(routed)}")
    print(f"with tps:  {len([r for r in rows if r['tps_median']])}")
    print(f"ledger:    {LEDGER}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="bench-ledger", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--query", action="store_true", help="show all rows")
    ap.add_argument("--model", default=None, help="filter by model/label substring")
    ap.add_argument("--diff", default=None, metavar="MODEL",
                    help="compare two runs of the same model")
    ap.add_argument("--json", action="store_true", help="JSON output")
    ap.add_argument("--csv", action="store_true", help="CSV output")
    ap.add_argument("--sources", action="store_true", help="show source files found")
    ap.add_argument("--stats", action="store_true", help="summary stats")
    args = ap.parse_args()

    # --diff takes the model name as its own value; --model is for --query
    if args.diff:
        args.model = args.diff
        return cmd_diff(args)
    if args.sources:
        return cmd_sources(args)
    if args.stats:
        return cmd_stats(args)
    if args.query or args.json or args.csv:
        return cmd_query(args)
    return cmd_rebuild(args)


if __name__ == "__main__":
    sys.exit(main())
