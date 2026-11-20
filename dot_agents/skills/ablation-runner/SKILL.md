---
name: ablation-runner
description: >
  Orchestrates ablation studies for GRPO (Group Relative Policy Optimization) training runs.
  Discovers reward signals from a training script, generates the full combinatorial ablation
  matrix (solo + pairwise + full), runs multi-seed evaluations on AMD ROCm GPUs, and produces
  a statistical comparison table with Cohen's d effect sizes. Use when: "ablation study",
  "ablation", "ablate", "reward signal contribution", "which reward matters",
  "decompose rewards", "training matrix", "multi-seed evaluation",
  "statistical significance of training", "isolate reward signals".
---

# Ablation Runner

Orchestrate a rigorous ablation study over composed reward signals in a GRPO training pipeline.

## Trigger Phrases

ablation study · ablation · ablate · reward signal contribution · which reward matters · decompose rewards · training matrix · multi-seed evaluation · statistical significance of training · isolate reward signals

## Overview

Given a GRPO training script that composes N reward signals, this skill:

1. **Discovers** the reward functions, hyperparameters, model path, and output directory.
2. **Generates** the ablation matrix: N solo + N×(N−1)/2 pairwise + 1 full = N + N(N−1)/2 + 1 configurations, each repeated across K seeds (default 3).
3. **Creates** per-cell training scripts, a sequential launcher, and an analysis script.
4. **Presents** the plan as an artifact for user approval before any execution.

## Workflow

### Step 1 — Discover the Training Config

Read the user's training script. Extract:

| Field | How to find it |
|-------|---------------|
| Reward functions / verifiers | Functions passed to `reward_funcs=`, `reward_fn=`, or a list/dict of callables |
| Hyperparameters | `GRPOConfig(...)`, `GRPOTrainer(...)` kwargs, or top-level variables (`lr`, `batch_size`, `num_train_epochs`, `max_steps`, etc.) |
| Model path | `model_name_or_path`, `model=`, or first positional arg to `AutoModelForCausalLM.from_pretrained()` |
| Output directory | `output_dir=` in config or script args |
| GPU target | Check for `HIP_VISIBLE_DEVICES`, `CUDA_VISIBLE_DEVICES`, or ROCm markers |

Confirm findings with the user before proceeding.

### Step 2 — Generate the Ablation Matrix

Run the matrix generator:

```bash
python ~/.agents/skills/ablation-runner/scripts/generate_ablation_matrix.py \
  --rewards "format_reward,correctness_reward,reasoning_reward" \
  --seeds 3 \
  --output-dir /path/to/output/ablation \
  --output matrix.json
```

This produces a JSON manifest listing every (signal-combination, seed) cell.

> [!IMPORTANT]
> The matrix grows combinatorially. For N=4 signals with K=3 seeds → 33 runs. For N=5 → 48 runs. Show the user the total run count and estimated wall time before proceeding.

### Step 3 — Create Per-Cell Training Scripts

For each cell in the matrix, the agent should create a modified copy of the original training script that:

- Enables **only** the specified reward signals for that cell.
- Sets `seed=<seed_value>` and `torch.manual_seed()`.
- Writes checkpoints to `<base_output>/ablation/<signal_combo>_seed<N>/`.
- Appends per-step metrics to a JSONL log at `<base_output>/ablation/<signal_combo>_seed<N>/metrics.jsonl`.

The modification strategy depends on how the original script composes rewards:

- **List-based** (`reward_funcs=[fn1, fn2, fn3]`): filter the list to the enabled subset.
- **Dict/weighted** (`{"fn1": 0.5, "fn2": 0.3}`): zero out disabled weights or remove keys.
- **Conditional**: wrap each reward call in an `if signal_name in enabled_signals:` guard.

### Step 4 — Launch

Use the launcher script:

```bash
bash ~/.agents/skills/ablation-runner/scripts/run_ablation.sh \
  --matrix matrix.json \
  --script-dir /path/to/generated_scripts/ \
  --gpu 0
```

The launcher:
- Runs cells **sequentially** (single-GPU constraint).
- Captures stdout/stderr to `<cell_dir>/run.log`.
- Records elapsed time per run.
- Writes `completion_manifest.json` when finished.
- **Supports resuming** — skips cells whose `completion_manifest.json` entry shows `"status": "completed"`.

### Step 5 — Analyze Results

```bash
python ~/.agents/skills/ablation-runner/scripts/analyze_ablation.py \
  --results-dir /path/to/output/ablation \
  --output ablation_results.md
```

The analysis script:
- Reads `metrics.jsonl` from every cell directory.
- Computes **mean ± std** across seeds for each metric per configuration.
- Computes **Cohen's d** effect size between each ablation and the full-signals run.
- Performs **delta analysis** — ranks which signals contribute most to final reward.
- Outputs a formatted Markdown table to stdout and saves to the specified file.

### Step 6 — Present the Plan

Before executing anything, create an artifact containing:
- The discovered config summary
- The ablation matrix (table form)
- Estimated total runs and wall time
- The file tree that will be generated

Request user approval (`RequestFeedback: true`).

## Key Constraints

- **AMD ROCm GPUs**: Use `HIP_VISIBLE_DEVICES`, never `CUDA_VISIBLE_DEVICES`.
- **Single GPU**: All runs are sequential on one device.
- **Reproducibility**: Every run sets `seed`, `torch.manual_seed()`, `torch.cuda.manual_seed_all()`.
- **Resumability**: The launcher tracks completion state and skips finished runs.
- **No hardcoded project names**: All scripts are parameterized.

## Scripts

| Script | Path | Purpose |
|--------|------|---------|
| `generate_ablation_matrix.py` | `scripts/generate_ablation_matrix.py` | Builds the combinatorial matrix JSON |
| `run_ablation.sh` | `scripts/run_ablation.sh` | Sequential launcher with resume support |
| `analyze_ablation.py` | `scripts/analyze_ablation.py` | Statistical analysis + Markdown table |

## Reference

For ablation study methodology and statistical considerations, see [`references/ablation_methodology.md`](references/ablation_methodology.md).
