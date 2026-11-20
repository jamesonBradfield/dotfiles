#!/usr/bin/env python3
"""Generate the combinatorial ablation matrix for a GRPO reward-signal study.

Given a comma-separated list of reward signal names, produces every combination
needed for a proper ablation:

  - N   solo   runs  (each signal alone)
  - C(N,2) pairwise runs
  - …higher-order combos up to N-1 (optional, controlled by --max-order)
  - 1   full   run   (all signals)

Each configuration is repeated across K random seeds.

Output: a JSON manifest consumed by run_ablation.sh.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
from pathlib import Path


def build_matrix(
    rewards: list[str],
    seeds: list[int],
    max_order: int | None = None,
) -> list[dict]:
    """Return the list of ablation cells.

    Each cell is a dict:
        {
            "cell_id": "format_reward+correctness_reward_seed42",
            "enabled_signals": ["format_reward", "correctness_reward"],
            "seed": 42,
            "order": 2,            # number of enabled signals
            "is_full": false
        }
    """
    n = len(rewards)
    if max_order is None:
        max_order = n  # include full

    cells: list[dict] = []

    for order in range(1, max_order + 1):
        for combo in itertools.combinations(rewards, order):
            for seed in seeds:
                combo_tag = "+".join(combo)
                cell_id = f"{combo_tag}_seed{seed}"
                cells.append(
                    {
                        "cell_id": cell_id,
                        "enabled_signals": list(combo),
                        "seed": seed,
                        "order": order,
                        "is_full": order == n,
                    }
                )

    return cells


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate ablation matrix for GRPO reward signals."
    )
    parser.add_argument(
        "--rewards",
        required=True,
        help="Comma-separated reward signal names (e.g. 'format,correctness,reasoning').",
    )
    parser.add_argument(
        "--seeds",
        type=str,
        default="42,123,7",
        help="Comma-separated seed values (default: '42,123,7').",
    )
    parser.add_argument(
        "--num-seeds",
        type=int,
        default=None,
        help="Alternative: generate this many seeds starting from 42. Overrides --seeds.",
    )
    parser.add_argument(
        "--max-order",
        type=int,
        default=None,
        help="Maximum combination order. Default: N (all signals = full ablation).",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="./ablation",
        help="Base output directory for ablation runs (written into the manifest).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="matrix.json",
        help="Path to write the matrix JSON file (default: matrix.json).",
    )
    args = parser.parse_args()

    rewards = [r.strip() for r in args.rewards.split(",") if r.strip()]
    if len(rewards) < 2:
        print("ERROR: Need at least 2 reward signals for an ablation study.", file=sys.stderr)
        sys.exit(1)

    if args.num_seeds is not None:
        seeds = list(range(42, 42 + args.num_seeds))
    else:
        seeds = [int(s.strip()) for s in args.seeds.split(",")]

    cells = build_matrix(rewards, seeds, args.max_order)

    # Summary counts
    n = len(rewards)
    k = len(seeds)
    n_configs = sum(1 for _ in range(1, (args.max_order or n) + 1)
                    for _ in itertools.combinations(rewards, _))
    # Fix: recount properly
    n_configs = len(cells) // k

    manifest = {
        "meta": {
            "rewards": rewards,
            "seeds": seeds,
            "num_rewards": n,
            "num_seeds": k,
            "num_configs": n_configs,
            "total_runs": len(cells),
            "max_order": args.max_order or n,
            "output_dir": os.path.abspath(args.output_dir),
        },
        "cells": cells,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2) + "\n")

    print(f"Ablation matrix generated: {out_path}")
    print(f"  Reward signals:   {n} → {rewards}")
    print(f"  Seeds:            {k} → {seeds}")
    print(f"  Configurations:   {n_configs}")
    print(f"  Total runs:       {len(cells)}")
    print(f"  Output directory:  {manifest['meta']['output_dir']}")


if __name__ == "__main__":
    main()
