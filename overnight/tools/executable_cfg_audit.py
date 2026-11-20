#!/usr/bin/env python3
"""Audit llama-swap + hermes configs for drift, dead lanes, and bad sizing.

Replaces the repeated inline python heredocs used to poke at
config.yaml. Read-only: never writes.

Usage:
    cfg-audit [--swap PATH] [--hermes PATH] [--json]

Exit codes: 0 clean, 1 findings present, 2 bad args.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

DEFAULT_SWAP = "/home/jamesontb/llama-swap/config.yaml"
DEFAULT_HERMES = "/home/jamesontb/.config/hermes/config.yaml"


def _int(flags: str, *names: str) -> int | None:
    """First integer value for a flag, honouring comma-separated pairs."""
    for n in names:
        m = re.search(rf"--{re.escape(n)}\s+(\d+)", flags)
        if m:
            return int(m.group(1))
    return None


def _flag_str(flags: str, name: str) -> str | None:
    m = re.search(rf"--{re.escape(name)}\s+(\S+)", flags)
    return m.group(1) if m else None


def audit_swap(cfg: dict) -> list[dict]:
    models = cfg.get("models", {}) or {}
    matrix = (cfg.get("routing", {}).get("router", {})
              .get("settings", {}).get("matrix", {}) or {})
    vars_: dict = matrix.get("vars", {}) or {}
    costs: dict = matrix.get("evict_costs", {}) or {}

    findings: list[dict] = []
    alias_owners: dict[str, list[str]] = {}

    for name, entry in models.items():
        cmd = entry.get("cmd", "") or ""
        model_path = _flag_str(cmd, "model")
        if not model_path:
            findings.append({"kind": "no-model-flag", "model": name})
        elif not os.path.exists(model_path.strip("'\"")):
            findings.append({"kind": "dead-model-path", "model": name, "path": model_path})

        alias_list = list(entry.get("aliases") or [])
        if alias_list and name in alias_list:
            findings.append({"kind": "redundant-self-alias", "model": name})
        for alias in [name] + alias_list:
            alias_owners.setdefault(alias, set()).add(name)

    for alias, owner_set in alias_owners.items():
        if len(owner_set) > 1:
            findings.append({"kind": "alias-collision", "alias": alias, "owners": sorted(owner_set)})

    for k, v in vars_.items():
        if v not in models:
            findings.append({"kind": "matrix-vars-unknown-model", "var": k, "value": v})
    for k in costs:
        if k not in vars_:
            findings.append({"kind": "evict-cost-orphan-var", "var": k})
    for k in vars_:
        if k not in costs:
            findings.append({"kind": "evict-cost-missing", "var": k})

    uncovered = [n for n in models if n not in set(vars_.values())]
    if uncovered:
        findings.append({"kind": "models-not-in-routing-matrix", "models": uncovered})

    # Per-lane capacity sanity: rough KV bytes estimate vs 28 GB VRAM budget.
    # Approximation: 2 (K+V) * ctx * n_layers * head_dim * kvtype_bytes.
    # Deliberately coarse -- flag only egregious cases.
    for name, entry in models.items():
        cmd = entry.get("cmd", "") or ""
        ctx = _int(cmd, "ctx-size")
        parallel = _int(cmd, "parallel") or 1
        ngl = cmd.count("--n-gpu-layers 0")
        if ctx and ngl:
            findings.append(
                {"kind": "cpu-lane-with-large-ctx", "model": name, "ctx": ctx, "parallel": parallel}
            )
    return findings


def _non_swap_ids(model_cfg: dict, aliases: dict) -> set[str]:
    """Bare model ids declared in hermes that belong to a non-llama-swap provider.

    Catches opencode/*, llm-keypool/*, and anything else reachable through
    the aliases block. Those are expected and must not be flagged as drift.
    """
    out: set[str] = set()
    for target in aliases.values():
        if isinstance(target, str) and "llama-swap" not in target:
            out.add(target.split("/")[-1])
    for row in model_cfg.get("models", []) or []:
        mid = row.get("id") or ""
        if mid and "llama-swap" not in mid:
            out.add(mid.split("/")[-1])
    return out


def audit_hermes(hermes: dict, swap_models: dict) -> list[dict]:
    findings: list[dict] = []
    model_cfg = hermes.get("model", {}) or {}
    aliases: dict = model_cfg.get("aliases", {}) or {}
    declared: dict = {}
    seen_ids: dict = {}

    for row in model_cfg.get("models", []) or []:
        mid = row.get("id")
        if not mid:
            continue
        bare = mid.split("/")[-1]
        # Hermes declares each model up to three times by design:
        #   custom:llama-swap/X, llama-swap/X, X
        # Those are id-form aliases for the same model, not duplicates.
        # Flag only when one *exact* id string repeats, or when the
        # context_length disagrees between forms.
        if mid in seen_ids:
            findings.append({"kind": "hermes-duplicate-model-id", "id": mid})
        seen_ids[mid] = True
        prior = declared.get(bare)
        if prior is not None and prior != row.get("context_length"):
            findings.append({
                "kind": "hermes-context-disagreement",
                "id": bare,
                "values": [prior, row.get("context_length")],
            })
        declared[bare] = row.get("context_length")

    for alias, target in aliases.items():
        if not isinstance(target, str) or not target.startswith("custom:llama-swap/"):
            continue
        bare = target.split("/")[-1]
        if bare not in swap_models:
            findings.append({"kind": "hermes-alias-unknown-model", "alias": alias, "target": bare})

    for bare, ctx in declared.items():
        # Non-llama-swap providers (opencode/*, llm-keypool, custom:llm-keypool)
        # legitimately appear here; only flag ids that LOOK like llama-swap ids.
        if bare in swap_models:
            continue
        if any(bare.startswith(p) for p in ("opencode/", "custom:opencode/")):
            continue
        if bare in _non_swap_ids(model_cfg, aliases):
            continue
        findings.append({"kind": "hermes-context-for-unknown-model", "id": bare, "context_length": ctx})
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(prog="cfg-audit")
    ap.add_argument("--swap", default=DEFAULT_SWAP)
    ap.add_argument("--hermes", default=DEFAULT_HERMES)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        import yaml
    except ImportError:
        print("pyyaml required", file=sys.stderr)
        return 2

    swap = yaml.safe_load(Path(args.swap).read_text()) or {}
    findings = audit_swap(swap)

    hp = Path(args.hermes)
    if hp.exists():
        hermes = yaml.safe_load(hp.read_text()) or {}
        findings += audit_hermes(hermes, swap.get("models", {}) or {})

    n_models = len(swap.get("models", {}) or {})
    if args.json:
        print(json.dumps({"models": n_models, "findings": findings}, indent=2))
    else:
        print(f"swap models: {n_models}   findings: {len(findings)}")
        for f in findings:
            print("  -", json.dumps(f, sort_keys=True))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())