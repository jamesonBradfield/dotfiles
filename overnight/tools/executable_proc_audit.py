#!/usr/bin/env python3
"""Report processes holding RAM/VRAM that belong to no live service.

Replaces the hand-rolled /proc/VmSwap loops used to find the three
stale llama-server PIDs. Read-only.

Usage:
    proc-audit [--min-swap-mb N] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

UNIT_HINTS = re.compile(r"llama-swap|hermes|gateway|docker|containerd|systemd|supervisor")


def vram_used() -> dict[str, int]:
    out = {}
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        f = card / "device/mem_info_vram_used"
        if f.exists():
            out[card.name] = int(f.read_text().strip())
    return out


def owning_unit(pid: int) -> str | None:
    """Best-effort: match /proc/<pid>/cgroup against systemd unit slice."""
    try:
        cg = Path(f"/proc/{pid}/cgroup").read_text()
    except OSError:
        return None
    m = re.search(r"([^/]+\.(?:service|scope))", cg)
    return m.group(1) if m else None


def proc_row(pid: int) -> dict | None:
    status = Path(f"/proc/{pid}/status")
    if not status.exists():
        return None
    kv: dict[str, int] = {}
    for line in status.read_text(errors="replace").splitlines():
        k, _, v = line.partition(":")
        m = re.search(r"(\d+)", v)
        if m:
            kv[k.strip()] = int(m.group(1)) * 1024
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        cmd = ""
    return {
        "pid": pid,
        "cmd": cmd[:110],
        "rss_mb": kv.get("VmRSS", 0) // 1048576,
        "swap_mb": kv.get("VmSwap", 0) // 1048576,
        "unit": owning_unit(pid),
    }


def main() -> int:
    ap = argparse.ArgumentParser(prog="proc-audit")
    ap.add_argument("--min-swap-mb", type=int, default=64)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    rows = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        if int(entry.name) == os.getpid():
            continue
        r = proc_row(int(entry.name))
        if not r:
            continue
        if r["swap_mb"] < args.min_swap_mb and r["rss_mb"] < 300:
            continue
        # Orphan heuristic: swap-heavy, no systemd unit, not an expected daemon.
        r["orphan_candidate"] = (
            r["swap_mb"] >= args.min_swap_mb
            and not r["unit"]
            and not UNIT_HINTS.search(r["cmd"])
        )
        rows.append(r)

    rows.sort(key=lambda r: r["swap_mb"], reverse=True)
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, _, v = line.partition(":")
        mem[k] = int(v.strip().split()[0]) * 1024

    payload = {
        "mem_total_gb": round(mem.get("MemTotal", 0) / 2**30, 1),
        "mem_available_gb": round(mem.get("MemAvailable", 0) / 2**30, 1),
        "swap_total_gb": round(mem.get("SwapTotal", 0) / 2**30, 1),
        "swap_free_gb": round(mem.get("SwapFree", 0) / 2**30, 1),
        "vram_used": {k: round(v / 2**30, 2) for k, v in vram_used().items()},
        "processes": rows[:40],
        "orphan_candidates": [r for r in rows if r["orphan_candidate"]],
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"RAM {payload['mem_total_gb']}G total, {payload['mem_available_gb']}G available")
    print(f"SWAP {payload['swap_total_gb']}G total, {payload['swap_free_gb']}G free")
    print(f"VRAM {payload['vram_used']}")
    print(f"\nprocesses (top {len(payload['processes'])}):")
    for r in payload["processes"]:
        flag = "ORPHAN?" if r["orphan_candidate"] else "       "
        print(f"  {flag} pid={r['pid']:<8} rss={r['rss_mb']:>5}M swap={r['swap_mb']:>5}M unit={r['unit'] or '-'}  {r['cmd']}")
    print(f"\norphan candidates: {len(payload['orphan_candidates'])}")
    for r in payload["orphan_candidates"]:
        print(f"  pid={r['pid']} swap={r['swap_mb']}M {r['cmd']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())