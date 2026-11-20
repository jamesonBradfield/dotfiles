#!/usr/bin/env python3
"""parse_results.py — Parse lm-eval JSON results into Markdown and LaTeX tables.

Usage:
    python3 parse_results.py --results-dir ./eval_results --output eval_results.md --latex eval_results.tex
"""

import argparse
import json
import sys
from pathlib import Path


def find_result_files(results_dir: str) -> list[Path]:
    """Find all results JSON files in the output directory tree."""
    rdir = Path(results_dir)
    # lm-eval writes results as results.json inside model-timestamped subdirectories
    candidates = list(rdir.rglob("results.json"))
    if not candidates:
        # Also check for any .json with "results" key
        candidates = [
            p for p in rdir.rglob("*.json")
            if p.name != "config.json"
        ]
    return sorted(candidates)


def extract_rows(result_files: list[Path]) -> list[dict]:
    """Extract task/metric/score rows from result files."""
    rows = []
    seen = set()
    for fpath in result_files:
        try:
            data = json.loads(fpath.read_text())
        except (json.JSONDecodeError, OSError) as exc:
            print(f"WARNING: Could not parse {fpath}: {exc}", file=sys.stderr)
            continue

        results = data.get("results", {})
        for task_name, metrics in results.items():
            if not isinstance(metrics, dict):
                continue
            for metric_key, value in metrics.items():
                # Skip non-numeric and metadata fields
                if metric_key.startswith("alias") or metric_key.endswith(",none") is False:
                    pass  # allow through for filtering below
                if not isinstance(value, (int, float)):
                    continue
                # Skip stderr entries here; we'll pair them below
                if ",stderr" in metric_key:
                    continue

                # Build the canonical metric name
                metric_clean = metric_key.replace(",none", "")
                dedup_key = (task_name, metric_clean)
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)

                # Look for stderr companion
                stderr_key = metric_key.replace(",none", ",stderr")
                if stderr_key not in metrics:
                    # try alternate patterns
                    stderr_key = f"{metric_clean},stderr"
                stderr_val = metrics.get(stderr_key)
                if isinstance(stderr_val, (int, float)):
                    stderr_val = round(stderr_val, 4)
                else:
                    stderr_val = None

                rows.append({
                    "task": task_name,
                    "metric": metric_clean,
                    "score": round(value, 4) if isinstance(value, float) else value,
                    "stderr": stderr_val,
                })
    return rows


def load_previous_results(prev_path: str | None) -> dict[tuple[str, str], float]:
    """Load previous results for delta comparison. Returns {(task,metric): score}."""
    if not prev_path or not Path(prev_path).exists():
        return {}
    try:
        data = json.loads(Path(prev_path).read_text())
    except Exception:
        return {}
    prev = {}
    results = data.get("results", {})
    for task_name, metrics in results.items():
        for metric_key, value in metrics.items():
            if not isinstance(value, (int, float)):
                continue
            if ",stderr" in metric_key:
                continue
            metric_clean = metric_key.replace(",none", "")
            prev[(task_name, metric_clean)] = value
    return prev


def format_score(val: float | int) -> str:
    """Format a score for display."""
    if isinstance(val, float):
        if val <= 1.0:
            return f"{val * 100:.2f}"  # Convert 0-1 to percentage
        return f"{val:.2f}"
    return str(val)


def render_markdown(rows: list[dict], prev: dict, output_path: str):
    """Write a Markdown results table."""
    has_prev = bool(prev)
    lines = ["# Evaluation Results\n"]

    header = "| Task | Metric | Score | Stderr |"
    separator = "|------|--------|------:|-------:|"
    if has_prev:
        header += " Prev | Delta |"
        separator += "-----:|------:|"

    lines.append(header)
    lines.append(separator)

    for row in sorted(rows, key=lambda r: (r["task"], r["metric"])):
        score_str = format_score(row["score"])
        stderr_str = f"±{format_score(row['stderr'])}" if row["stderr"] is not None else "—"
        line = f"| {row['task']} | {row['metric']} | {score_str} | {stderr_str} |"

        if has_prev:
            key = (row["task"], row["metric"])
            if key in prev:
                prev_val = prev[key]
                prev_str = format_score(prev_val)
                delta = row["score"] - prev_val
                if delta > 0.0001:
                    arrow = f"↑ +{format_score(abs(delta))}"
                elif delta < -0.0001:
                    arrow = f"↓ -{format_score(abs(delta))}"
                else:
                    arrow = "—"
                line += f" {prev_str} | {arrow} |"
            else:
                line += " — | — |"

        lines.append(line)

    lines.append("")
    Path(output_path).write_text("\n".join(lines))
    print(f"Markdown table written to: {output_path}")


def escape_latex(s: str) -> str:
    """Escape underscores and other LaTeX-special chars in text."""
    return s.replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")


def render_latex(rows: list[dict], prev: dict, output_path: str):
    """Write a LaTeX booktabs table."""
    has_prev = bool(prev)

    lines = [
        r"\begin{table}[ht]",
        r"\centering",
        r"\caption{Evaluation Results}",
        r"\label{tab:eval_results}",
    ]

    ncols = "llrr"
    header_cols = r"Task & Metric & Score & Stderr"
    if has_prev:
        ncols += "rr"
        header_cols += r" & Prev & $\Delta$"

    lines.append(r"\begin{tabular}{" + ncols + "}")
    lines.append(r"\toprule")
    lines.append(header_cols + r" \\")
    lines.append(r"\midrule")

    for row in sorted(rows, key=lambda r: (r["task"], r["metric"])):
        score_str = format_score(row["score"])
        stderr_str = f"$\\pm${format_score(row['stderr'])}" if row["stderr"] is not None else "---"
        parts = [
            escape_latex(row["task"]),
            escape_latex(row["metric"]),
            score_str,
            stderr_str,
        ]

        if has_prev:
            key = (row["task"], row["metric"])
            if key in prev:
                prev_val = prev[key]
                prev_str = format_score(prev_val)
                delta = row["score"] - prev_val
                if delta > 0.0001:
                    delta_str = f"$\\uparrow$ +{format_score(abs(delta))}"
                elif delta < -0.0001:
                    delta_str = f"$\\downarrow$ -{format_score(abs(delta))}"
                else:
                    delta_str = "---"
                parts.extend([prev_str, delta_str])
            else:
                parts.extend(["---", "---"])

        lines.append(" & ".join(parts) + r" \\")

    lines.append(r"\bottomrule")
    lines.append(r"\end{tabular}")
    lines.append(r"\end{table}")
    lines.append("")

    Path(output_path).write_text("\n".join(lines))
    print(f"LaTeX table written to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Parse lm-eval results into tables.")
    parser.add_argument("--results-dir", required=True, help="Directory containing lm-eval JSON results.")
    parser.add_argument("--output", default="eval_results.md", help="Markdown output file.")
    parser.add_argument("--latex", default=None, help="LaTeX output file (optional).")
    parser.add_argument("--previous", default=None, help="Path to a previous results.json for delta comparison.")
    args = parser.parse_args()

    result_files = find_result_files(args.results_dir)
    if not result_files:
        sys.exit(f"ERROR: No result files found in {args.results_dir}")

    print(f"Found {len(result_files)} result file(s):")
    for f in result_files:
        print(f"  {f}")

    rows = extract_rows(result_files)
    if not rows:
        sys.exit("ERROR: No scoreable results extracted.")

    print(f"Extracted {len(rows)} metric rows.")

    prev = load_previous_results(args.previous)
    render_markdown(rows, prev, args.output)

    if args.latex:
        render_latex(rows, prev, args.latex)


if __name__ == "__main__":
    main()
