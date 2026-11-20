#!/usr/bin/env python3
"""Inventory ephemeral scripts and report what's safe to delete.

Replaces the ad-hoc `ls /tmp/opencode` + manual triage loop.

Usage:
    eph-inventory [--dir DIR]... [--json] [--min-age-hours N]

Exit codes: 0 ok, 1 bad args.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

DEFAULT_DIRS = ["/tmp/opencode", "/tmp/scratchpad"]
SCRIPT_EXT = {".sh", ".py", ".bash", ".zsh"}

# Anything matching these is referenced by live config and must not be deleted.
LIVE_CONFIG_GLOBS = [
    "/home/jamesontb/llama-swap/config.yaml",
    "/home/jamesontb/.config/hermes/config.yaml",
    "/home/jamesontb/honcho-server/docker-compose.yml",
]
UNIT_DIRS = [
    Path.home() / ".config/systemd/user",
    Path("/etc/systemd/system"),
    Path("/usr/lib/systemd/user"),
]

# Filenames referenced from live config/unit files.
REFERENCED_NAMES: set[str] = set()


def _collect_references() -> None:
    """Grep live config + systemd units for absolute paths under scratch dirs."""
    for pattern in LIVE_CONFIG_GLOBS:
        p = Path(pattern)
        if not p.exists():
            continue
        try:
            text = p.read_text(errors="replace")
        except OSError:
            continue
        for m in re.finditer(r"(/tmp/(?:opencode|scratchpad)/[\w.\-/]+)", text):
            REFERENCED_NAMES.add(m.group(1))
    for d in UNIT_DIRS:
        if not d.is_dir():
            continue
        for unit in d.rglob("*"):
            if not unit.is_file():
                continue
            try:
                text = unit.read_text(errors="replace")
            except OSError:
                continue
            for m in re.finditer(r"(/tmp/(?:opencode|scratchpad)/[\w.\-/]+)", text):
                REFERENCED_NAMES.add(m.group(1))


def _referenced_by_any(path: Path) -> bool:
    """True if this exact path is named in a live config or unit file."""
    s = str(path)
    return s in REFERENCED_NAMES


def scan(dirs: list[str], min_age_hours: float, now: float) -> list[dict]:
    rows: list[dict] = []
    for d in dirs:
        root = Path(d)
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if not p.is_file() or p.suffix not in SCRIPT_EXT:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            age_h = (now - st.st_mtime) / 3600.0
            if age_h < min_age_hours:
                continue
            referenced = _referenced_by_any(p)
            rows.append(
                {
                    "path": str(p),
                    "bytes": st.st_size,
                    "age_hours": round(age_h, 1),
                    "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                    "referenced_by_live_config": referenced,
                    # Unreferenced AND older than a day is a delete candidate.
                    "verdict": "KEEP(referenced)" if referenced
                    else ("DELETE-CANDIDATE" if age_h >= 24 else "KEEP(recent)"),
                }
            )
    rows.sort(key=lambda r: r["bytes"], reverse=True)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(prog="eph-inventory")
    ap.add_argument("--dir", action="append", dest="dirs", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-age-hours", type=float, default=0.0)
    args = ap.parse_args()

    dirs = args.dirs or DEFAULT_DIRS
    _collect_references()
    rows = scan(dirs, args.min_age_hours, time.time())

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0

    total = sum(r["bytes"] for r in rows)
    cands = [r for r in rows if r["verdict"] == "DELETE-CANDIDATE"]
    cand_bytes = sum(r["bytes"] for r in cands)

    print(f"scanned {len(dirs)} dirs -> {len(rows)} scripts, {total/1024:.0f} KiB total")
    print(f"delete candidates: {len(cands)} ({cand_bytes/1024:.0f} KiB)")
    print()
    for r in rows:
        mark = {"KEEP(referenced)": "R", "KEEP(recent)": ".", "DELETE-CANDIDATE": "X"}[r["verdict"]]
        print(f"  [{mark}] {r['bytes']:>8d}  {r['age_hours']:>6.1f}h  {r['path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())