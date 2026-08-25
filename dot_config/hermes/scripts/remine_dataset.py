#!/usr/bin/env python3
"""Weekly re-mine of the Hermes state.db -> unsloth dataset pipeline.

Runs mine_state_db.py + generate_batch.py in C:/AI/unsloth-dataset,
parses the key numbers, and prints a compact status report (with deltas
vs the previous run). Intended as a cronjob no_agent script: stdout is
the deliverable.

First run has no baseline -> prints absolute counts only.
"""
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(r"C:/AI/unsloth-dataset")
STATE_FILE = Path(__file__).resolve().parent / "remine_state.json"

STEPS = ("mine_state_db.py", "generate_batch.py")


def run_step(step):
    """Run one pipeline step, return (exit_code, stdout)."""
    proc = subprocess.run(
        [sys.executable, step],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    return proc.returncode, proc.stdout + proc.stderr


def extract(pattern, text, default=0):
    m = re.search(pattern, text)
    return int(m.group(1)) if m else default


def main():
    now = datetime.now().strftime("%a %Y-%m-%d %H:%M")
    lines = [f"=== dataset re-mine ({now}) ==="]

    mine_code, mine_out = run_step(STEPS[0])
    gen_code, gen_out = run_step(STEPS[1])
    ok = mine_code == 0 and gen_code == 0
    if not ok:
        for step, code in zip(STEPS, (mine_code, gen_code)):
            if code != 0:
                lines.append(f"!! {step} FAILED (exit {code})")

    examples = extract(r"wrote (\d+) examples", gen_out)
    calls = extract(r"function_calls: (\d+)", gen_out)
    godot = extract(r"godot=(\d+)", gen_out)
    problems = extract(r"validation problems: (\d+)", gen_out)
    added = extract(r"added: (\d+)", mine_out)
    real_calls = extract(r"total function_calls in file: (\d+)", mine_out)
    godot_mcp = extract(r"godot-mcp calls: (\d+)", mine_out)  # not printed by pipeline; 0 default

    state = {"examples": examples, "calls": calls, "godot": godot,
             "real_calls": real_calls, "date": now}
    prev = {}
    if STATE_FILE.exists():
        try:
            prev = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    def delta(cur, key, suffix=""):
        if key in prev:
            d = cur - prev[key]
            if d > 0:
                return f" (was {prev[key]}, +{d})"
            if d < 0:
                return f" (was {prev[key]}, {d})"
            return f" (was {prev[key]})"
        return ""

    lines.append(f"examples:            {examples}{delta(examples, 'examples')}")
    lines.append(f"function_calls:      {calls}{delta(calls, 'calls')}")
    lines.append(f"godot discipline:    {godot}{delta(godot, 'godot')}")
    lines.append(f"real_trajectory calls: {real_calls}{delta(real_calls, 'real_calls')}")
    lines.append(f"new trajectories added: {added}")
    lines.append(f"validation problems: {problems}")

    if prev and godot > prev.get("godot", 0):
        lines.append(f"^^ godot traffic grew by {godot - prev.get('godot', 0)} examples — harvest working!")
    elif prev and godot == prev.get("godot", -1):
        lines.append("(no new godot traffic yet — keep using the godot-mcp toolkit in real sessions)")
    elif not prev:
        lines.append("(first run — baseline recorded, deltas start next run)")

    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
