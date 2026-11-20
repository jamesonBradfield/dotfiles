#!/usr/bin/env python3
"""Estimate per-lane VRAM footprint from llama-swap flags.

Flags lanes whose weights + KV estimate exceed the combined VRAM
budget, which is how a config passes a smoke test and then spills
to host RAM at 02:00.

Usage:
    vram-probe [--budget-gb 28] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SWAP_CFG = "/home/jamesontb/llama-swap/config.yaml"

# llama.cpp KV bytes/token ~= 2 * n_layer * n_embd_k_gqa * bytes
# n_embd_k_gqa approximated from head_count_kv * key_length when present.
DEFAULT_KV_BYTES_PER_TOKEN = 2 * 32 * 128  # ~8KiB/token at f16, typical 7B-14B MoE
KV_TYPE_BYTES = {"f32": 4, "f16": 2, "bf16": 2, "q8_0": 1, "q4_0": 0.5,
                 "q4_1": 0.5, "iq4_nl": 0.5, "turbo2": 0.31, "turbo3": 0.41, "turbo4": 0.53}


def flag_int(cmd: str, *names: str) -> int | None:
    for n in names:
        m = re.search(rf"--{re.escape(n)}\s+(\d+)", cmd)
        if m:
            return int(m.group(1))
    return None


def flag_str(cmd: str, name: str) -> str | None:
    m = re.search(rf"--{re.escape(n)}\S*\s+(\S+)", cmd, re.I) if False else re.search(rf"--{re.escape(name)}\s+(\S+)", cmd)
    return m.group(1) if m else None


def file_gb(path: str | None) -> float:
    if not path:
        return 0.0
    p = Path(path.strip("'\""))
    try:
        return p.stat().st_size / 2**30
    except OSError:
        return 0.0


def estimate(name: str, entry: dict, budget_gb: float) -> dict:
    cmd = entry.get("cmd", "") or ""
    weights = file_gb(flag_str(cmd, "model"))
    # Auto-fit lanes express context via --fit-ctx, not --ctx-size.
    ctx = flag_int(cmd, "ctx-size") or flag_int(cmd, "fit-ctx") or 0
    parallel = flag_int(cmd, "parallel") or 1
    ctk = (flag_str(cmd, "cache-type-k") or flag_str(cmd, "ctk") or "f16").lower()
    ctv = (flag_str(cmd, "cache-type-v") or flag_str(cmd, "ctv") or "f16").lower()
    k_b, v_b = KV_TYPE_BYTES.get(ctk, 2), KV_TYPE_BYTES.get(ctv, 2)

    per_tok = DEFAULT_KV_BYTES_PER_TOKEN * (k_b + v_b) / 2 / 2
    kv_gb = (ctx * parallel * per_tok) / 2**30

    offload_cpu = "--n-gpu-layers 0" in cmd
    kv_off = not ("--no-kv-offload 1" in cmd or "-nkvo 1" in cmd)
    total = weights + (kv_gb if kv_off and not offload_cpu else 0.0)

    findings = []
    if offload_cpu:
        findings.append("cpu-only lane (weights on host RAM)")
    if total > budget_gb:
        findings.append(f"est {total:.1f}G > {budget_gb}G budget -> expect host spill")
    if "tensor-split" in cmd:
        findings.append("explicit tensor-split: verify both GPUs actually engaged")
    if "--fit-target" in cmd:
        findings.append("auto-fit: verify cold-load lands in a reasonable time")

    return {
        "model": name,
        "weights_gb": round(weights, 2),
        "ctx": ctx, "parallel": parallel, "cache_k": ctk, "cache_v": ctv,
        "kv_gb": round(kv_gb, 2),
        "est_total_gb": round(total, 2),
        "over_budget": total > budget_gb,
        "notes": findings,
    }


def main() -> int:
    ap = argparse.ArgumentParser(prog="vram-probe")
    ap.add_argument("--swap-config", default=SWAP_CFG)
    ap.add_argument("--budget-gb", type=float, default=28.0)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        import yaml
    except ImportError:
        print("pyyaml required", file=sys.stderr)
        return 2

    cfg = yaml.safe_load(Path(args.swap_config).read_text()) or {}
    rows = [estimate(n, e, args.budget_gb) for n, e in (cfg.get("models", {}) or {}).items()]

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0

    over = [r for r in rows if r["over_budget"]]
    print(f"lanes: {len(rows)}   over {args.budget_gb}G budget: {len(over)}\n")
    for r in sorted(rows, key=lambda x: -x["est_total_gb"]):
        flag = "OVER" if r["over_budget"] else "ok  "
        print(f"  [{flag}] {r['model'][:40]:40s} w={r['weights_gb']:>5.1f} kv={r['kv_gb']:>5.1f} "
              f"ctx={r['ctx']:>6}x{r['parallel']} {r['cache_k']}/{r['cache_v']} tot={r['est_total_gb']:>5.1f}")
        for n in r["notes"]:
            print(f"          - {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())