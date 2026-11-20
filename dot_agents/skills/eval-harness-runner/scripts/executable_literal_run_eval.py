#!/usr/bin/env python3
"""run_eval.py — Run lm-evaluation-harness against a local OpenAI-compatible endpoint.

Usage:
    python3 run_eval.py \
        --base-url http://127.0.0.1:8080/v1 \
        --model-name my-model \
        --model-type local-chat-completions \
        --tasks gsm8k,arc_challenge,hellaswag \
        --output-dir ./eval_output
"""

import argparse
import json
import os
import subprocess
import sys
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path


# ---------------------------------------------------------------------------
# Preset suites
# ---------------------------------------------------------------------------
SUITES: dict[str, list[str]] = {
    "code": ["humaneval", "mbpp", "bigcodebench"],
    "instruction": ["ifeval", "mt_bench"],
    "reasoning": ["gsm8k", "arc_challenge", "hellaswag", "mmlu"],
    "agentic": ["bfcl"],
    "full": [],  # populated dynamically as union of all above
}
SUITES["full"] = sorted(
    set(t for k, v in SUITES.items() if k != "full" for t in v)
)

# Tasks that need explicit few-shot settings
FEWSHOT_OVERRIDES: dict[str, int] = {
    "mmlu": 5,
}


def detect_model_name(base_url: str) -> str:
    """Query /v1/models and return the first model ID."""
    url = f"{base_url.rstrip('/')}/models"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        models = data.get("data", [])
        if not models:
            sys.exit(f"ERROR: No models listed at {url}")
        model_id = models[0]["id"]
        print(f"Detected model: {model_id}")
        return model_id
    except (urllib.error.URLError, ConnectionError) as exc:
        sys.exit(f"ERROR: Cannot reach endpoint at {url}: {exc}")


def detect_model_type(base_url: str, model_name: str) -> str:
    """Probe whether the endpoint supports chat completions or plain completions."""
    chat_url = f"{base_url.rstrip('/')}/chat/completions"
    payload = json.dumps({
        "model": model_name,
        "messages": [{"role": "user", "content": "hi"}],
        "max_tokens": 1,
    }).encode()
    req = urllib.request.Request(
        chat_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
        return "local-chat-completions"
    except Exception:
        return "local-completions"


def available_tasks() -> set[str]:
    """Return the set of tasks known to the installed lm-eval."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "lm_eval", "--tasks", "list"],
            capture_output=True, text=True, timeout=30,
        )
        raw = result.stdout + result.stderr
        return {line.strip().lower() for line in raw.splitlines() if line.strip()}
    except Exception:
        return set()


def resolve_tasks(requested: list[str]) -> list[str]:
    """Filter requested tasks to those actually available."""
    known = available_tasks()
    resolved = []
    for task in requested:
        # Try exact match first, then case-insensitive substring
        if task.lower() in known or any(task.lower() in k for k in known):
            resolved.append(task)
        else:
            print(f"WARNING: Task '{task}' not found in installed lm-eval — skipping.")
    if not resolved:
        sys.exit("ERROR: No valid tasks to run after filtering.")
    return resolved


def build_command(
    model_type: str,
    model_name: str,
    base_url: str,
    tasks: list[str],
    output_dir: str,
    num_fewshot: int | None = None,
    extra_args: list[str] | None = None,
) -> list[str]:
    """Build the lm_eval CLI command."""
    # Strip /v1 suffix for the base_url arg — lm-eval appends it
    api_base = base_url.rstrip("/")
    if api_base.endswith("/v1"):
        api_base = api_base[:-3]

    model_args = f"model={model_name},base_url={api_base},tokenizer_backend=none"

    cmd = [
        sys.executable, "-m", "lm_eval",
        "--model", model_type,
        "--model_args", model_args,
        "--tasks", ",".join(tasks),
        "--batch_size", "auto",
        "--output_path", output_dir,
        "--log_samples",
    ]

    if num_fewshot is not None:
        cmd.extend(["--num_fewshot", str(num_fewshot)])

    if extra_args:
        cmd.extend(extra_args)

    return cmd


def run(cmd: list[str]) -> int:
    """Execute the command, streaming output."""
    print(f"\n{'='*60}")
    print(f"Running: {' '.join(cmd)}")
    print(f"{'='*60}\n")
    result = subprocess.run(cmd)
    return result.returncode


def main():
    parser = argparse.ArgumentParser(
        description="Run lm-evaluation-harness against a local endpoint."
    )
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:8080/v1",
        help="Base URL of the OpenAI-compatible API (default: http://127.0.0.1:8080/v1)",
    )
    parser.add_argument(
        "--model-name", default=None,
        help="Model name/ID. Auto-detected from /v1/models if omitted.",
    )
    parser.add_argument(
        "--model-type", default=None,
        choices=["local-completions", "local-chat-completions"],
        help="Model type. Auto-detected if omitted.",
    )
    parser.add_argument(
        "--tasks", default=None,
        help="Comma-separated task names, or a suite name (code, instruction, reasoning, agentic, full).",
    )
    parser.add_argument(
        "--output-dir", default=None,
        help="Output directory. Defaults to ./eval_results_<timestamp>.",
    )
    parser.add_argument(
        "--num-fewshot", type=int, default=None,
        help="Global num_fewshot override. Per-task overrides (e.g. MMLU=5) still apply when unset.",
    )
    parser.add_argument(
        "extra_args", nargs="*",
        help="Additional arguments passed through to lm_eval.",
    )
    args = parser.parse_args()

    # Resolve model
    model_name = args.model_name or detect_model_name(args.base_url)

    # Resolve model type
    model_type = args.model_type or detect_model_type(args.base_url, model_name)
    print(f"Using model type: {model_type}")

    # Resolve tasks
    if not args.tasks:
        sys.exit("ERROR: --tasks is required. Provide task names or a suite: code, instruction, reasoning, agentic, full.")
    task_input = args.tasks.strip()
    if task_input.lower() in SUITES:
        raw_tasks = SUITES[task_input.lower()]
    else:
        raw_tasks = [t.strip() for t in task_input.split(",") if t.strip()]
    tasks = resolve_tasks(raw_tasks)
    print(f"Tasks to run: {tasks}")

    # Output directory
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = args.output_dir or f"./eval_results_{timestamp}"
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    # Determine few-shot: if user gave global override, use it.
    # Otherwise, run tasks with per-task overrides in separate invocations.
    fewshot_groups: dict[int | None, list[str]] = {}
    global_fs = args.num_fewshot
    for t in tasks:
        if global_fs is not None:
            fs = global_fs
        else:
            fs = FEWSHOT_OVERRIDES.get(t.lower())
        fewshot_groups.setdefault(fs, []).append(t)

    # Run each few-shot group
    all_ok = True
    for fs_val, group_tasks in fewshot_groups.items():
        cmd = build_command(
            model_type=model_type,
            model_name=model_name,
            base_url=args.base_url,
            tasks=group_tasks,
            output_dir=output_dir,
            num_fewshot=fs_val,
            extra_args=args.extra_args or None,
        )
        rc = run(cmd)
        if rc != 0:
            print(f"ERROR: lm_eval exited with code {rc} for tasks {group_tasks}")
            all_ok = False

    # Summary
    print(f"\n{'='*60}")
    if all_ok:
        print(f"All evaluations complete. Results saved to: {output_dir}")
        print(f"Next: run parse_results.py --results-dir {output_dir}")
    else:
        print("Some evaluations failed. Check output above.")
    print(f"{'='*60}")

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
