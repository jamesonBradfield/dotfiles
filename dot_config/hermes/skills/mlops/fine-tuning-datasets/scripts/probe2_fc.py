#!/usr/bin/env python3
"""
Format-fidelity probe (Tier 1b): training-distribution test for FC fine-tunes.

When a held-out FC eval scores 0/N, the cause is usually a DISTRIBUTION GAP,
not a dead fine-tune (held-out tool names unseen in training, ambiguous real
queries, missing <tools> schema). This probe tests what the fine-tune WAS
trained to do: given a natural-language task + <tools> schema (both exactly
as in training), emit a well-formed <tool_call> envelope.

Construction (deterministic, identical for both models):
  - sample N rows from train_hf.jsonl (fresh seed)
  - system + user messages up to the FIRST function_call (system already
    carries the <tools> XML — no injection needed); GT = that first call
  - both models see byte-identical prompts -> fair A/B

Metrics (same parser as eval_fc_heldout.py):
  fired         - any <tool_call> envelope / bare-JSON call
  name_match    - called function == GT name
  args_ok       - all GT arg keys present in the emitted call
  format_exact  - output is ONLY the <tool_call> envelope
  kind          - 'tags' (trained Hermes envelope) vs 'json' (native bare
                  JSON) — THE differentiator: both models may fire, only a
                  format-trained fine-tune emits kind='tags'.

Usage:
  python probe2_fc.py --tag finetune --gguf <ft-quant>.gguf
  python probe2_fc.py --tag base     --gguf <base-quant>.gguf
  # same --limit/--seed for both tags; CSV per tag: probe2-fc-<tag>.csv

Measured 2026-08-20 (qwen3.8-9b-hf-fc vs base, 45 rows, seed 42, both
Q4_0_ROCMFP4_FAST): fine-tune 43/45=95.6% all metrics (43 tags);
base 39/45=86.7% (39 json). Publish both this AND the held-out 0/45
trigger-generalization number — the two together are the honest story.
"""
import argparse
import csv
import importlib.util
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "eval_fc_heldout", os.path.join(HERE, "eval_fc_heldout.py"))
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

TRAIN = os.path.join(HERE, "train_hf.jsonl")


def load_train_rows(limit, seed):
    rows = []
    for line in open(TRAIN, encoding="utf-8"):
        ex = json.loads(line)
        conv = ex["conversations"]
        roles = [m["from"] for m in conv]
        if "function_call" not in roles:
            continue
        target = roles.index("function_call")
        if target == 0:
            continue
        rows.append({"id": ex.get("id", ""), "conversations": conv[:target + 1]})
    rng = random.Random(seed)
    if limit and limit < len(rows):
        rows = rng.sample(rows, limit)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--gguf", required=True)
    ap.add_argument("--limit", type=int, default=45)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    rows = load_train_rows(args.limit, args.seed)
    csv_path = os.path.join(HERE, f"probe2-fc-{args.tag}.csv")

    print(f"== serving {args.tag}: {args.gguf}")
    ev.killservers()
    proc = ev.serve(args.gguf)
    try:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "gt_name", "fired", "name_match", "args_ok",
                        "format_exact", "kind", "pred_name"])
            n = n_fire = n_name = n_args = n_fmt = 0
            for r in rows:
                msgs, gt = ev.eval_prompt(r["conversations"])
                if msgs is None:
                    continue
                out = ev.chat(msgs)
                name, got_args, fmt_exact, kind = ev.parse_output(out)
                fired = name is not None
                name_match = fired and name == gt["name"]
                need = set(gt["args"].keys())
                args_ok = fired and name == gt["name"] and need.issubset(
                    set(got_args.keys()) if isinstance(got_args, dict) else set())
                n += 1
                n_fire += fired
                n_name += name_match
                n_args += args_ok
                n_fmt += fmt_exact
                w.writerow([r["id"], gt["name"], fired, name_match,
                            args_ok, fmt_exact, kind, name or ""])
                f.flush()
        tot = max(n, 1)
        print(f"\n== {args.tag} training-distribution summary ({n} probes) ==")
        print(f"  fired          {n_fire:3d}/{n:3d}  {100.0*n_fire/tot:5.1f}%")
        print(f"  name_match     {n_name:3d}/{n:3d}  {100.0*n_name/tot:5.1f}%")
        print(f"  args_ok        {n_args:3d}/{n:3d}  {100.0*n_args/tot:5.1f}%")
        print(f"  format_exact   {n_fmt:3d}/{n:3d}  {100.0*n_fmt/tot:5.1f}%")
        print(f"  csv: {csv_path}")
    finally:
        proc.terminate()
        ev.killservers()


if __name__ == "__main__":
    main()
