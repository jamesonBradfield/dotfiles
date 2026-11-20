#!/usr/bin/env python3
"""compare_models.py — Side-by-side comparison of lm-eval results for multiple models.

Usage:
    python3 compare_models.py \
        --results-dirs ./results_model_a ./results_model_b \
        --model-names "Qwen2.5-72B" "Llama-3.1-70B" \
        --output comparison.md \
        --latex comparison.tex
"""

import argparse
import json
import sys
from pathlib import Path


def find_result_files(results_dir: str) -> list[Path]:
    """Find results JSON files in a directory tree."""
    rdir = Path(results_dir)
    candidates = list(rdir.rglob("results.json"))
    if not candidates:
        candidates = [p for p in rdir.rglob("*.json") if p.name != "config.json"]
    return sorted(candidates)


def extract_scores(result_files: list[Path]) -> dict[tuple[str, str], dict]:
    """Extract {(task, metric): {"score": float, "stderr": float|None}}."""
    scores = {}
    for fpath in result_files:
        try:
            data = json.loads(fpath.read_text())
        except Exception:
            continue
        results = data.get("results", {})
        for task_name, metrics in results.items():
            if not isinstance(metrics, dict):
                continue
            for metric_key, value in metrics.items():
                if not isinstance(value, (int, float)):
                    continue
                if ",stderr" in metric_key:
                    continue
                metric_clean = metric_key.replace(",none", "")
                stderr_key = metric_key.replace(",none", ",stderr")
                stderr_val = metrics.get(stderr_key)
                if not isinstance(stderr_val, (int, float)):
                    stderr_val = None
                scores[(task_name, metric_clean)] = {
                    "score": value,
                    "stderr": stderr_val,
                }
    return scores


def format_score(val: float | int) -> str:
    if isinstance(val, float):
        if val <= 1.0:
            return f"{val * 100:.2f}"
        return f"{val:.2f}"
    return str(val)


def escape_latex(s: str) -> str:
    return s.replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")


def render_markdown(
    model_names: list[str],
    all_scores: list[dict[tuple[str, str], dict]],
    output_path: str,
):
    """Write a side-by-side Markdown comparison table."""
    # Collect all (task, metric) keys
    all_keys = set()
    for scores in all_scores:
        all_keys.update(scores.keys())
    sorted_keys = sorted(all_keys)

    lines = ["# Model Comparison\n"]

    # Header
    header_parts = ["| Task | Metric |"]
    sep_parts = ["|------|--------|"]
    for name in model_names:
        header_parts.append(f" {name} |")
        sep_parts.append("------:|")

    # Add delta column if exactly 2 models
    if len(model_names) == 2:
        header_parts.append(" Delta |")
        sep_parts.append("------:|")

    lines.append("".join(header_parts))
    lines.append("".join(sep_parts))

    for key in sorted_keys:
        task, metric = key
        parts = [f"| {task} | {metric} |"]
        scores_for_delta = []
        for scores in all_scores:
            if key in scores:
                s = scores[key]["score"]
                stderr = scores[key]["stderr"]
                score_str = format_score(s)
                if stderr is not None:
                    score_str += f" ±{format_score(stderr)}"
                parts.append(f" {score_str} |")
                scores_for_delta.append(s)
            else:
                parts.append(" — |")
                scores_for_delta.append(None)

        if len(model_names) == 2 and all(v is not None for v in scores_for_delta):
            delta = scores_for_delta[1] - scores_for_delta[0]
            if delta > 0.0001:
                parts.append(f" ↑ +{format_score(abs(delta))} |")
            elif delta < -0.0001:
                parts.append(f" ↓ -{format_score(abs(delta))} |")
            else:
                parts.append(" — |")
        elif len(model_names) == 2:
            parts.append(" — |")

        lines.append("".join(parts))

    lines.append("")
    Path(output_path).write_text("\n".join(lines))
    print(f"Markdown comparison written to: {output_path}")


def render_latex(
    model_names: list[str],
    all_scores: list[dict[tuple[str, str], dict]],
    output_path: str,
):
    """Write a LaTeX booktabs comparison table."""
    all_keys = set()
    for scores in all_scores:
        all_keys.update(scores.keys())
    sorted_keys = sorted(all_keys)

    n_models = len(model_names)
    col_spec = "ll" + "r" * n_models
    if n_models == 2:
        col_spec += "r"  # delta column

    lines = [
        r"\begin{table}[ht]",
        r"\centering",
        r"\caption{Model Comparison}",
        r"\label{tab:model_comparison}",
        r"\begin{tabular}{" + col_spec + "}",
        r"\toprule",
    ]

    header_parts = ["Task", "Metric"]
    for name in model_names:
        header_parts.append(escape_latex(name))
    if n_models == 2:
        header_parts.append(r"$\Delta$")
    lines.append(" & ".join(header_parts) + r" \\")
    lines.append(r"\midrule")

    # Find best score per key for bolding
    best: dict[tuple[str, str], float] = {}
    for key in sorted_keys:
        vals = []
        for scores in all_scores:
            if key in scores:
                vals.append(scores[key]["score"])
        if vals:
            best[key] = max(vals)

    for key in sorted_keys:
        task, metric = key
        parts = [escape_latex(task), escape_latex(metric)]
        scores_for_delta = []
        for scores in all_scores:
            if key in scores:
                s = scores[key]["score"]
                score_str = format_score(s)
                # Bold the best
                if len(all_scores) > 1 and s == best.get(key):
                    score_str = r"\textbf{" + score_str + "}"
                parts.append(score_str)
                scores_for_delta.append(s)
            else:
                parts.append("---")
                scores_for_delta.append(None)

        if n_models == 2 and all(v is not None for v in scores_for_delta):
            delta = scores_for_delta[1] - scores_for_delta[0]
            if delta > 0.0001:
                parts.append(f"$\\uparrow$ +{format_score(abs(delta))}")
            elif delta < -0.0001:
                parts.append(f"$\\downarrow$ -{format_score(abs(delta))}")
            else:
                parts.append("---")
        elif n_models == 2:
            parts.append("---")

        lines.append(" & ".join(parts) + r" \\")

    lines.append(r"\bottomrule")
    lines.append(r"\end{tabular}")
    lines.append(r"\end{table}")
    lines.append("")

    Path(output_path).write_text("\n".join(lines))
    print(f"LaTeX comparison written to: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Compare lm-eval results across multiple models."
    )
    parser.add_argument(
        "--results-dirs", nargs="+", required=True,
        help="Directories containing results for each model.",
    )
    parser.add_argument(
        "--model-names", nargs="+", required=True,
        help="Display names for each model (same order as --results-dirs).",
    )
    parser.add_argument("--output", default="comparison.md", help="Markdown output.")
    parser.add_argument("--latex", default=None, help="LaTeX output (optional).")
    args = parser.parse_args()

    if len(args.results_dirs) != len(args.model_names):
        sys.exit("ERROR: --results-dirs and --model-names must have the same length.")

    all_scores = []
    for rdir, name in zip(args.results_dirs, args.model_names):
        files = find_result_files(rdir)
        if not files:
            print(f"WARNING: No result files found for '{name}' in {rdir}")
            all_scores.append({})
            continue
        scores = extract_scores(files)
        print(f"{name}: {len(scores)} metrics from {len(files)} file(s)")
        all_scores.append(scores)

    render_markdown(args.model_names, all_scores, args.output)
    if args.latex:
        render_latex(args.model_names, all_scores, args.latex)


if __name__ == "__main__":
    main()
