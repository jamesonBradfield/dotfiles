---
name: eval-harness-runner
description: >-
  Run EleutherAI lm-evaluation-harness benchmarks against a local OpenAI-compatible
  endpoint and produce publication-ready results tables. Use when: benchmark, evaluate
  model, run benchmarks, HumanEval, MBPP, GSM8K, IFEval, MMLU, lm-eval, evaluation
  harness, standard benchmarks, academic benchmarks, paper benchmarks, external
  benchmarks, compare models, model comparison, benchmark suite, ARC-Challenge,
  HellaSwag, BigCodeBench, MT-Bench, BFCL.
---

## Prerequisites

**Search for an existing harness and existing results before installing anything.** A box
that already has a bespoke harness needs no `lm-eval`, and running the vendor tool instead
produces a second, incomparable measurement series.

```bash
ls -la */benchmarks/run_*eval*.py 2>/dev/null            # bespoke runners (often stdlib-only)
ls -d */reports/*_runs/ */results/ 2>/dev/null           # existing result directories
ls */reports/*_runs/*.json 2>/dev/null | wc -l           # count FILES; never trust an index file
grep -rlE "^(import|from) (lm_eval|bfcl)" --include=*.py . | head   # which harnesses need packages
```

If results exist, report their count, models and dates, and ask whether the question is
already answered. Only when neither a harness nor results exist does
`check_prerequisites.sh` apply. Dropping a task as "unavailable" because `lm-eval` lacks it
is the standing error this section prevents: on this box BFCL had 77 completed run files
and 7,712 graded rows while a session reported it "never executed".

Run [`scripts/check_prerequisites.sh`](scripts/check_prerequisites.sh) first. It verifies `lm-eval` is installed and installs it if missing. Confirm the script exits 0 before proceeding.

## Detect endpoint

Query the model endpoint to get the served model name:

```bash
curl -s "${BASE_URL:-http://127.0.0.1:8080}/v1/models"
```

Extract the model ID from the response. If the endpoint is unreachable, stop and tell the user.

Detect whether the endpoint supports chat completions (`/v1/chat/completions`) or plain completions (`/v1/completions`) by probing both. Use `local-chat-completions` for chat, `local-completions` for plain. Default to `local-chat-completions` when both work.

## Select benchmarks

Offer the user a **suite** unless they named specific tasks:

| Suite | Tasks |
|---|---|
| **Code Agent** | `humaneval`, `mbpp`, `bigcodebench` (if available) |
| **Instruction Following** | `ifeval`, `mt_bench` (if available) |
| **Reasoning** | `gsm8k`, `arc_challenge`, `hellaswag`, `mmlu` (5-shot) |
| **Agentic** | `bfcl` (if available), plus any user-specified tasks |
| **Full Publication** | All of the above |

Before running, validate each task exists in the installed `lm-eval` version:

```bash
lm_eval --tasks list 2>/dev/null | grep -i <task_name>
```

Drop unavailable tasks with a warning rather than failing the run.

## Run evaluation

Execute via [`scripts/run_eval.py`](scripts/run_eval.py):

```bash
python3 ~/.agents/skills/eval-harness-runner/scripts/run_eval.py \
  --base-url "${BASE_URL}" \
  --model-name "${MODEL_NAME}" \
  --model-type local-chat-completions \
  --tasks "${TASK_LIST}" \
  --output-dir "${OUTPUT_DIR}" \
  --num-fewshot 5          # only for MMLU; omit for others
```

The script handles `--batch_size auto`, `--log_samples`, and structured output paths. Expect long runtimes for large suites — run as a background task.

## Parse results

After the run completes, generate tables with [`scripts/parse_results.py`](scripts/parse_results.py):

```bash
python3 ~/.agents/skills/eval-harness-runner/scripts/parse_results.py \
  --results-dir "${OUTPUT_DIR}" \
  --output eval_results.md \
  --latex eval_results.tex
```

This produces:
- **Markdown table** with task, metric, score, stderr
- **LaTeX table** using `booktabs` style (`\toprule`, `\midrule`, `\bottomrule`)

## Comparative evaluation

For side-by-side model comparison, use [`scripts/compare_models.py`](scripts/compare_models.py):

```bash
python3 ~/.agents/skills/eval-harness-runner/scripts/compare_models.py \
  --results-dirs dir_model_a dir_model_b \
  --model-names "Model A" "Model B" \
  --output comparison.md \
  --latex comparison.tex
```

Generates delta columns with direction arrows (↑/↓) for each metric.

## Verification

Confirm success by checking:
1. JSON result files exist in `${OUTPUT_DIR}`
2. The markdown table renders correctly (view it)
3. If LaTeX was generated, confirm it compiles (no unescaped underscores)

## Reference

For benchmark descriptions and BibTeX citations, see [`references/benchmark_reference.md`](references/benchmark_reference.md).
