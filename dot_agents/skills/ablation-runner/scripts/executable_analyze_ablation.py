#!/usr/bin/env python3
"""Analyze ablation study results and produce a statistical comparison table.

Reads metrics.jsonl files from each cell directory under the ablation output tree,
computes mean ± std across seeds, Cohen's d effect sizes against the full-signals
baseline, and delta analysis to rank signal contributions.

Usage:
    python analyze_ablation.py \
        --results-dir /path/to/output/ablation \
        --output ablation_results.md \
        [--metric reward] \
        [--final-n 50]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict
from pathlib import Path


# ── Helpers ───────────────────────────────────────────────────────────────────

def load_metrics(metrics_path: Path) -> list[dict]:
    """Load a JSONL metrics file, returning a list of step dicts."""
    rows = []
    with open(metrics_path) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


def final_metric(rows: list[dict], metric_key: str, final_n: int) -> float | None:
    """Extract the mean of the last `final_n` steps for `metric_key`."""
    values = [r[metric_key] for r in rows if metric_key in r and r[metric_key] is not None]
    if not values:
        return None
    tail = values[-final_n:]
    return sum(tail) / len(tail)


def cohens_d(group_a: list[float], group_b: list[float]) -> float | None:
    """Compute Cohen's d between two groups.

    Positive d means group_a > group_b.
    Uses pooled standard deviation.
    """
    if len(group_a) < 2 or len(group_b) < 2:
        return None

    mean_a = sum(group_a) / len(group_a)
    mean_b = sum(group_b) / len(group_b)

    var_a = sum((x - mean_a) ** 2 for x in group_a) / (len(group_a) - 1)
    var_b = sum((x - mean_b) ** 2 for x in group_b) / (len(group_b) - 1)

    pooled_std = math.sqrt(((len(group_a) - 1) * var_a + (len(group_b) - 1) * var_b)
                           / (len(group_a) + len(group_b) - 2))
    if pooled_std == 0:
        return 0.0

    return (mean_a - mean_b) / pooled_std


def effect_size_label(d: float | None) -> str:
    """Interpret Cohen's d magnitude."""
    if d is None:
        return "—"
    ad = abs(d)
    if ad < 0.2:
        return "negligible"
    elif ad < 0.5:
        return "small"
    elif ad < 0.8:
        return "medium"
    else:
        return "large"


def parse_cell_id(cell_id: str) -> tuple[list[str], int]:
    """Parse a cell_id like 'format+correctness_seed42' into (signals, seed)."""
    match = re.match(r"^(.+)_seed(\d+)$", cell_id)
    if not match:
        raise ValueError(f"Cannot parse cell_id: {cell_id}")
    signals = match.group(1).split("+")
    seed = int(match.group(2))
    return signals, seed


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze GRPO ablation study results.")
    parser.add_argument(
        "--results-dir",
        required=True,
        help="Root ablation output directory containing cell subdirectories.",
    )
    parser.add_argument(
        "--output",
        default="ablation_results.md",
        help="Path for the output Markdown report (default: ablation_results.md).",
    )
    parser.add_argument(
        "--metric",
        default="reward",
        help="Primary metric key to compare (default: 'reward').",
    )
    parser.add_argument(
        "--metrics",
        default=None,
        help="Comma-separated list of additional metrics to include in the table.",
    )
    parser.add_argument(
        "--final-n",
        type=int,
        default=50,
        help="Number of final steps to average for the terminal metric value (default: 50).",
    )
    args = parser.parse_args()

    results_dir = Path(args.results_dir)
    if not results_dir.is_dir():
        print(f"ERROR: Results directory not found: {results_dir}", file=sys.stderr)
        sys.exit(1)

    primary_metric = args.metric
    extra_metrics = [m.strip() for m in args.metrics.split(",") if m.strip()] if args.metrics else []
    all_metrics = [primary_metric] + extra_metrics

    # ── Discover cells ────────────────────────────────────────────────────────
    # Group by configuration (signal combo), collecting per-seed values
    configs: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    config_signals: dict[str, list[str]] = {}
    config_order: dict[str, int] = {}

    cell_dirs = sorted(
        [d for d in results_dir.iterdir() if d.is_dir() and not d.name.startswith(".")],
        key=lambda d: d.name,
    )

    if not cell_dirs:
        print(f"ERROR: No cell directories found in {results_dir}", file=sys.stderr)
        sys.exit(1)

    for cell_dir in cell_dirs:
        metrics_file = cell_dir / "metrics.jsonl"
        if not metrics_file.exists():
            print(f"  WARN: No metrics.jsonl in {cell_dir.name}, skipping.", file=sys.stderr)
            continue

        try:
            signals, seed = parse_cell_id(cell_dir.name)
        except ValueError as e:
            print(f"  WARN: {e}, skipping.", file=sys.stderr)
            continue

        config_tag = "+".join(signals)
        config_signals[config_tag] = signals
        config_order[config_tag] = len(signals)

        rows = load_metrics(metrics_file)
        for mk in all_metrics:
            val = final_metric(rows, mk, args.final_n)
            if val is not None:
                configs[config_tag][mk].append(val)

    if not configs:
        print("ERROR: No valid results found.", file=sys.stderr)
        sys.exit(1)

    # ── Identify the full-signals baseline ────────────────────────────────────
    max_order = max(config_order.values())
    full_configs = [c for c, o in config_order.items() if o == max_order]
    if len(full_configs) != 1:
        print(f"WARNING: Expected 1 full config, found {len(full_configs)}: {full_configs}",
              file=sys.stderr)
    full_config = full_configs[0] if full_configs else None

    full_values: dict[str, list[float]] = {}
    if full_config:
        full_values = dict(configs[full_config])

    # ── Build the results table ───────────────────────────────────────────────
    # Sort: solo first (order=1), then pairwise, ..., then full
    sorted_configs = sorted(configs.keys(), key=lambda c: (config_order[c], c))

    # ── Compute statistics ────────────────────────────────────────────────────
    table_rows: list[dict] = []
    for config_tag in sorted_configs:
        row: dict = {
            "config": config_tag,
            "signals": config_signals[config_tag],
            "order": config_order[config_tag],
            "is_full": config_tag == full_config,
        }
        for mk in all_metrics:
            vals = configs[config_tag].get(mk, [])
            if vals:
                mean = sum(vals) / len(vals)
                std = (sum((v - mean) ** 2 for v in vals) / max(len(vals) - 1, 1)) ** 0.5
                row[f"{mk}_mean"] = mean
                row[f"{mk}_std"] = std
                row[f"{mk}_n"] = len(vals)

                # Cohen's d vs full baseline
                if full_config and config_tag != full_config and mk in full_values:
                    d = cohens_d(full_values[mk], vals)
                    row[f"{mk}_cohens_d"] = d
                    row[f"{mk}_effect"] = effect_size_label(d)
                else:
                    row[f"{mk}_cohens_d"] = None
                    row[f"{mk}_effect"] = "baseline" if config_tag == full_config else "—"
            else:
                row[f"{mk}_mean"] = None
                row[f"{mk}_std"] = None
                row[f"{mk}_n"] = 0
                row[f"{mk}_cohens_d"] = None
                row[f"{mk}_effect"] = "—"

        table_rows.append(row)

    # ── Delta analysis: which signal contributes most? ────────────────────────
    # For each signal S, the "leave-one-out" delta is:
    #   full_mean - mean(config with all signals except S)
    # A large positive delta means removing S hurts performance → S is important.
    delta_analysis: list[dict] = []
    if full_config and primary_metric in full_values:
        full_mean = sum(full_values[primary_metric]) / len(full_values[primary_metric])
        all_signals = config_signals[full_config]

        for signal in all_signals:
            # Find the config that has all signals except this one
            leave_out = sorted([s for s in all_signals if s != signal])
            leave_out_tag = "+".join(leave_out)

            if leave_out_tag in configs and primary_metric in configs[leave_out_tag]:
                loo_vals = configs[leave_out_tag][primary_metric]
                loo_mean = sum(loo_vals) / len(loo_vals)
                delta = full_mean - loo_mean
                d = cohens_d(full_values[primary_metric], loo_vals)
                delta_analysis.append({
                    "signal": signal,
                    "delta": delta,
                    "cohens_d": d,
                    "effect": effect_size_label(d),
                    "full_mean": full_mean,
                    "leave_out_mean": loo_mean,
                })
            else:
                # If leave-one-out config wasn't run (e.g. only 2 signals),
                # use solo run instead
                solo_tag = signal
                if solo_tag in configs and primary_metric in configs[solo_tag]:
                    solo_vals = configs[solo_tag][primary_metric]
                    solo_mean = sum(solo_vals) / len(solo_vals)
                    delta = full_mean - solo_mean
                    d = cohens_d(full_values[primary_metric], solo_vals)
                    delta_analysis.append({
                        "signal": signal,
                        "delta": delta,
                        "cohens_d": d,
                        "effect": effect_size_label(d),
                        "full_mean": full_mean,
                        "solo_mean": solo_mean,
                        "note": "compared vs solo (leave-one-out config not found)",
                    })

        delta_analysis.sort(key=lambda x: abs(x.get("delta", 0)), reverse=True)

    # ── Format Markdown ───────────────────────────────────────────────────────
    lines: list[str] = []
    lines.append("# Ablation Study Results\n")
    lines.append(f"**Primary metric:** `{primary_metric}`  ")
    lines.append(f"**Final-N averaging window:** {args.final_n} steps  ")
    if full_config:
        lines.append(f"**Full baseline:** `{full_config}`  ")
    lines.append("")

    # Main comparison table
    lines.append("## Configuration Comparison\n")

    # Build header
    header_parts = ["Configuration", "Order", "N"]
    for mk in all_metrics:
        header_parts.append(f"{mk} (mean ± std)")
        header_parts.append(f"Cohen's d ({mk})")
        header_parts.append("Effect Size")
    lines.append("| " + " | ".join(header_parts) + " |")
    lines.append("| " + " | ".join(["---"] * len(header_parts)) + " |")

    for row in table_rows:
        label = f"**{row['config']}**" if row["is_full"] else row["config"]
        parts = [label, str(row["order"]), str(row.get(f"{all_metrics[0]}_n", 0))]
        for mk in all_metrics:
            mean = row.get(f"{mk}_mean")
            std = row.get(f"{mk}_std")
            d = row.get(f"{mk}_cohens_d")
            eff = row.get(f"{mk}_effect", "—")

            if mean is not None:
                parts.append(f"{mean:.4f} ± {std:.4f}")
            else:
                parts.append("—")
            parts.append(f"{d:+.3f}" if d is not None else ("—" if not row["is_full"] else "baseline"))
            parts.append(eff)

        lines.append("| " + " | ".join(parts) + " |")

    lines.append("")

    # Delta analysis table
    if delta_analysis:
        lines.append("## Signal Contribution Ranking (Delta Analysis)\n")
        lines.append("Ranked by absolute impact on the primary metric when removed.\n")
        lines.append("| Rank | Signal | Δ (full − ablated) | Cohen's d | Effect Size |")
        lines.append("| --- | --- | --- | --- | --- |")
        for i, da in enumerate(delta_analysis, 1):
            d_val = f"{da['cohens_d']:+.3f}" if da["cohens_d"] is not None else "—"
            lines.append(
                f"| {i} | `{da['signal']}` | {da['delta']:+.4f} | {d_val} | {da['effect']} |"
            )
        lines.append("")

        # Interpretation
        lines.append("### Interpretation\n")
        if delta_analysis:
            top = delta_analysis[0]
            lines.append(
                f"- **Most impactful signal:** `{top['signal']}` "
                f"(Δ = {top['delta']:+.4f}, Cohen's d = "
                f"{top['cohens_d']:+.3f}" if top["cohens_d"] is not None else "—"
            )
            lines.append(f"  {top['effect']} effect size)")
            if len(delta_analysis) > 1:
                bottom = delta_analysis[-1]
                lines.append(
                    f"- **Least impactful signal:** `{bottom['signal']}` "
                    f"(Δ = {bottom['delta']:+.4f})"
                )
        lines.append("")

    # Legend
    lines.append("## Effect Size Reference\n")
    lines.append("| Cohen's d | Interpretation |")
    lines.append("| --- | --- |")
    lines.append("| |d| < 0.2 | Negligible |")
    lines.append("| 0.2 ≤ |d| < 0.5 | Small |")
    lines.append("| 0.5 ≤ |d| < 0.8 | Medium |")
    lines.append("| |d| ≥ 0.8 | Large |")
    lines.append("")
    lines.append("> Positive Cohen's d means the full model outperforms the ablated variant.\n")

    report = "\n".join(lines)

    # ── Output ────────────────────────────────────────────────────────────────
    print(report)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report)
    print(f"\nReport saved to: {out_path}", file=sys.stderr)

    # Also dump raw stats as JSON for downstream consumption
    json_path = out_path.with_suffix(".json")
    raw_output = {
        "table_rows": table_rows,
        "delta_analysis": delta_analysis,
        "meta": {
            "primary_metric": primary_metric,
            "all_metrics": all_metrics,
            "final_n": args.final_n,
            "full_config": full_config,
        },
    }
    json_path.write_text(json.dumps(raw_output, indent=2, default=str) + "\n")
    print(f"Raw JSON saved to: {json_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
