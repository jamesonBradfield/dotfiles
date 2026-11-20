#!/usr/bin/env python3
"""CLI for runbook annotations: read notes without HTTP.

    annctl.py list [--doc KEY] [--json]
    annctl.py export --doc KEY        # markdown, ready to paste into chat
    annctl.py export --all
    annctl.py rm --doc KEY --id ID
    annctl.py stale
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import annot_store as store  # noqa: E402


def _fmt(rec: dict) -> str:
    tags = " ".join(f"#{t}" for t in rec.get("tags") or [])
    flag = "  [STALE ANCHOR]" if store.is_stale(rec) else ""
    exact = " ".join((rec.get("exact") or "").split())
    if len(exact) > 180:
        exact = exact[:177] + "..."
    note = (rec.get("note") or "").strip() or "(no note)"
    return (f"{rec.get('created','?')}  {rec.get('id','')[:8]}{flag}\n"
            f"   quote: {exact}\n"
            f"   note : {note}" + (f"\n   tags : {tags}" if tags else ""))


def cmd_list(a) -> int:
    data = store.load_all()
    if a.doc:
        key = store.key_for(a.doc)
        data = {key: data.get(key, [])} if key in data else {}
    if a.json:
        print(json.dumps({k: [{"id": r["id"], "created": r["created"],
                               "exact": r["exact"], "note": r["note"],
                               "tags": r["tags"], "stale": store.is_stale(r)}
                              for r in v] for k, v in data.items()}, indent=2))
        return 0
    total = sum(len(v) for v in data.values())
    if not total:
        print("no annotations")
        return 0
    for key in sorted(data):
        print(f"== {key}  ({len(data[key])})")
        for rec in sorted(data[key], key=lambda r: r.get("created", "")):
            print(_fmt(rec))
        print()
    print(f"{total} annotation(s) across {len(data)} doc(s)")
    return 0


def cmd_export(a) -> int:
    data = store.load_all()
    if not a.all:
        if not a.doc:
            print("--doc KEY or --all required", file=sys.stderr)
            return 2
        key = store.key_for(a.doc)
        data = {key: data.get(key, [])} if key in data else {}
    if not any(data.values()):
        print("no annotations")
        return 0
    for key in sorted(data):
        recs = sorted(data[key], key=lambda r: r.get("created", ""))
        print(f"## Notes on `{key}`  ({len(recs)})\n")
        for i, rec in enumerate(recs, 1):
            quote = " ".join((rec.get("exact") or "").split())
            print(f"### {i}. {rec.get('created','?')}"
                  + ("  ⚠ STALE ANCHOR" if store.is_stale(rec) else ""))
            print(f"> {quote}\n")
            note = (rec.get("note") or "").strip()
            print(note if note else "_(no note)_")
            tags = rec.get("tags") or []
            if tags:
                print("\nTags: " + " ".join(f"#{t}" for t in tags))
            print(f"\n`ann:{rec.get('id','')}`\n")
    return 0


def cmd_rm(a) -> int:
    key = store.key_for(a.doc)
    ok = store.delete(key, a.id)
    print("deleted" if ok else "not found")
    return 0 if ok else 1


def cmd_stale(a) -> int:
    data = store.load_all()
    n = 0
    for key, recs in sorted(data.items()):
        for rec in recs:
            if store.is_stale(rec):
                n += 1
                print(f"{key}: {rec['id'][:8]} {rec.get('created','')}  "
                      f"{(rec.get('exact') or '')[:90]!r}")
    print(f"{n} stale annotation(s)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="annctl")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("--doc"); p.add_argument("--json", action="store_true"); p.set_defaults(fn=cmd_list)
    p = sub.add_parser("export"); p.add_argument("--doc"); p.add_argument("--all", action="store_true"); p.set_defaults(fn=cmd_export)
    p = sub.add_parser("rm"); p.add_argument("--doc", required=True); p.add_argument("--id", required=True); p.set_defaults(fn=cmd_rm)
    p = sub.add_parser("stale"); p.set_defaults(fn=cmd_stale)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
