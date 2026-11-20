#!/usr/bin/env python3
"""Cooperative VRAM handover: unload the agent lane so a bench can load.

llama-swap has no unload endpoint, so the only reliable lever is to
terminate the llama-server it spawned for the lane; llama-swap notices
the child exit and marks the model unloaded, and any later request
reloads it. That gives us exactly the handover the overnight flow needs:

    1. agent decides to bench a candidate
    2. agent calls self-evict   -> frees 27 GB of VRAM
    3. bench runs to completion
    4. agent calls self-revive  -> agent lane reloads
    5. agent reads the scorecard and writes the verdict

Read-only with respect to config; only touches processes.

Usage:
    lane-handover evict [--model NAME] [--timeout N]
    lane-handover revive [--model NAME] [--timeout N]
    lane-handover status
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SWAP = "http://127.0.0.1:8080/v1"


def swap_pids() -> list[int]:
    out = subprocess.run(["pgrep", "-x", "llama-swap"], capture_output=True, text=True)
    return [int(x) for x in out.stdout.split()]


def children_of(pid: int) -> list[tuple[int, str]]:
    """(pid, full cmdline) for direct children of pid."""
    out = subprocess.run(["ps", "-eo", "pid,ppid,cmd", "--no-headers"],
                         capture_output=True, text=True)
    rows = []
    for line in out.stdout.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        try:
            cpid, ppid = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if ppid == pid:
            rows.append((cpid, parts[2]))
    return rows


def model_status() -> dict[str, str]:
    try:
        with urllib.request.urlopen(f"{SWAP}/models", timeout=10) as r:
            data = json.loads(r.read())
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        return {}
    return {m["id"]: m.get("status", {}).get("value", "?") for m in data.get("data", [])}


def find_lane_server(match: str | None) -> tuple[int, str] | None:
    """Locate the llama-server child serving the given model (or any lane)."""
    for spid in swap_pids():
        for cpid, cmd in children_of(spid):
            if "llama-server" not in cmd:
                continue
            if match and match.lower() not in cmd.lower():
                continue
            return cpid, cmd
    return None


def vram_free_gb() -> float:
    total = 0.0
    for card in Path("/sys/class/drm").glob("card[0-9]*"):
        for key, neg in (("mem_info_vram_total", False), ("mem_info_vram_used", True)):
            f = card / "device" / key
            try:
                v = int(f.read_text().strip())
            except OSError:
                continue
            if neg:
                total -= v
            else:
                total += v
    return total / 2**30


def do_evict(match: str | None, timeout: int) -> int:
    before = vram_free_gb()
    hit = find_lane_server(match)
    if not hit:
        print(f"nothing loaded to evict (free VRAM {before:.1f}G)")
        return 0
    pid, cmd = hit
    print(f"evicting pid={pid} free_before={before:.1f}G")
    subprocess.run(["kill", str(pid)], check=False)
    # Wait for the release to actually land.
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(3)
        now = vram_free_gb()
        if now > before + 4:
            print(f"evicted: free VRAM {before:.1f}G -> {now:.1f}G")
            return 0
        if find_lane_server(match) is None:
            print(f"lane server gone; free VRAM {now:.1f}G")
            return 0
    print(f"WARN still waiting after {timeout}s; free VRAM {vram_free_gb():.1f}G")
    return 1


def do_revive(model: str, timeout: int) -> int:
    """Warm the lane back up with a minimal request."""
    print(f"reviving {model} (this triggers a cold load)")
    t0 = time.time()
    body = {"model": model, "messages": [{"role": "user", "content": "ok"}], "max_tokens": 1}
    req = urllib.request.Request(f"{SWAP}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read()
    except (urllib.error.URLError, OSError) as e:
        print(f"revive failed: {str(e)[:200]}")
        return 1
    print(f"revived in {time.time()-t0:.0f}s")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="lane-handover")
    ap.add_argument("action", choices=["evict", "revive", "status"])
    ap.add_argument("--model", default=None, help="substring of the model path")
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()

    if args.action == "status":
        st = model_status()
        lane = find_lane_server(args.model)
        print(f"free VRAM: {vram_free_gb():.1f}G")
        print("loaded lanes:", [k for k, v in st.items() if v == "loaded"] or "none")
        print("agent lane server:", f"pid={lane[0]}" if lane else "none")
        return 0
    if args.action == "evict":
        return do_evict(args.model, args.timeout)
    return do_revive(args.model or "LFM2.5-24B-A2B-Uncensored", args.timeout)


if __name__ == "__main__":
    sys.exit(main())