#!/usr/bin/env python3
"""Regression + feature tests for totem-poll declarative sources.

Run: python3 ~/overnight/tools/tests/test_totem_sources.py
Exit 0 = all assertions passed. Leaves no specs or state behind.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = os.path.expanduser("~/overnight/tools/totem-poll")
NAME = f"wt-test-{os.getpid()}"
SPEC = Path(os.path.expanduser(f"~/.config/totem/{NAME}.json"))
STATE = Path(os.path.expanduser(f"~/.local/state/totem/{NAME}.json"))

fails: list[str] = []


def check(label: str, cond: bool, detail: str = "") -> None:
    print(f"{'PASS' if cond else 'FAIL'}  {label}" + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        fails.append(label)


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([TOOL, *args], capture_output=True, text=True)


def init(*args: str) -> subprocess.CompletedProcess:
    return run("init", NAME, *args, "--force")


def cleanup() -> None:
    for p in (SPEC, STATE):
        p.unlink(missing_ok=True)


def main() -> int:
    cleanup()
    tmp = Path(tempfile.mkdtemp(prefix="wt-src-"))
    stage = tmp / "stage"
    rows = tmp / "rows.jsonl"
    log = tmp / "job.log"
    done_log = tmp / "done.log"

    stage.write_text("generate\n")
    rows.write_text("".join('{"i":%d}\n' % i for i in range(130)))
    log.write_text("starting\nstage=generate\nworking\n")
    done_log.write_text("stage=probe\ndone=1\n")

    # ---- 1. validation gates ------------------------------------------------
    r = init("--emit", "x{stage}")
    check("rejects a spec with no source and no probe", r.returncode != 0, r.stderr.strip())
    r = init("--emit", "x", "--stack", "a,b", "--count-lines", str(rows))
    check("rejects --stack without a stage source", r.returncode != 0, r.stderr.strip())
    r = init("--emit", "x{stage}", "--stack", "a,b", "--dry-run",
             "--stage-file", str(stage))
    check("--dry-run writes nothing", r.returncode == 0 and not SPEC.exists(),
          f"rc={r.returncode} exists={SPEC.exists()}")
    check("--dry-run prints the spec", '"stage_file"' in r.stdout, r.stdout[:120])

    # ---- 2. declarative sources, no shell -----------------------------------
    spec = {
        "emit": "[{stage} {_stage_n}/{_stage_m}] rows={rows} vram={card2} unit={unit}",
        "stack": "wait,generate,merge,probe",
        "sources": [
            {"kind": "stage_file", "path": str(stage)},
            {"kind": "count", "path": str(rows), "key": "rows", "bucket": 25},
            {"kind": "vram", "card": "card2"},
            {"kind": "unit", "name": "definitely-not-a-unit-xyz.service", "key": "unit"},
            {"kind": "log", "path": str(log), "lines": 50},
        ],
        "alerts": "ABORT:|unit=inactive",
        "stale_ticks": 2,
        "interval": "20m", "repeat": 3, "deliver": "origin", "noise": ["vram"],
        "timeout": 10,
    }
    SPEC.write_text(json.dumps(spec))
    check("spec has no probe key (pure declarative)", "probe" not in json.loads(SPEC.read_text()))

    first = run("tick", NAME).stdout.strip()
    check("first tick emits", bool(first), first)
    check("stage from --stage-file", "generate 2/4" in first, first)
    check("bucketed line count 130 -> 125", "rows=125" in first, first)
    check("vram rendered in GiB", "vram=" in first and "GiB" in first, first)
    check("inactive unit emits ALERT", first.startswith("ALERT") and "unit=inactive" in first, first)

    second = run("tick", NAME).stdout.strip()
    check("identical tick is silent", second == "", second)

    # ---- 3. progress and stage change --------------------------------------
    stage.write_text("merge\n")
    rows.write_text("".join('{"i":%d}\n' % i for i in range(260)))
    third = run("tick", NAME).stdout.strip()
    check("stage change emits with new position", "merge 3/4" in third, third)
    check("counter rebuckets to 250", "rows=250" in third, third)

    # ---- 4. stale after N idle ticks ---------------------------------------
    st = json.loads(STATE.read_text())
    st["idle"] = 2
    st["stale_stage"] = ""
    STATE.write_text(json.dumps(st))
    stale = run("tick", NAME).stdout.strip()
    check("stale fires at the limit",
          stale.startswith("STALE") and " idle ticks" in stale and "no change" in stale, stale)
    again = run("tick", NAME).stdout.strip()
    check("stale fires once per stage", again == "", again)

    # ---- 4b. stale_repeat re-arms a dead stage ----------------------------
    spec["stale_repeat"] = 1
    SPEC.write_text(json.dumps(spec))
    st = json.loads(STATE.read_text())
    st["idle"], st["stale_said"] = 4, 3
    STATE.write_text(json.dumps(st))
    rep = run("tick", NAME).stdout.strip()
    check("stale repeats after stale_repeat idle ticks", rep.startswith("STALE"), rep)
    spec.pop("stale_repeat")
    SPEC.write_text(json.dumps(spec))

    # ---- 4c. optional placeholder keeps a separator -----------------------
    SPEC.write_text(json.dumps({
        "emit": "card2={a}{b?}", "sources": [],
        "probe": "printf 'a=0GiB\\nb=exit=1\\n'",
        "stale_ticks": 0, "interval": "20m", "repeat": 1, "deliver": "origin",
        "noise": [], "stack": [], "timeout": 10,
    }))
    STATE.unlink(missing_ok=True)
    sp = run("tick", NAME).stdout.strip()
    check("optional placeholder keeps a separator", sp == "card2=0GiB exit=1", sp)

    # ---- 5. done regex over --log ------------------------------------------
    spec["sources"] = [s for s in spec["sources"] if s["kind"] != "log"]
    spec["sources"].append({"kind": "log", "path": str(done_log), "lines": 50})
    spec["done"] = "(?m)^done=1$"
    SPEC.write_text(json.dumps(spec))
    STATE.unlink(missing_ok=True)
    doneline = run("tick", NAME).stdout.strip()
    check("done matched from --log tail", doneline.startswith("DONE"), doneline)
    check("finished totem stays silent", run("tick", NAME).stdout.strip() == "")

    # ---- 6. probe overrides a source key -----------------------------------
    SPEC.write_text(json.dumps({
        "emit": "rows={rows}", "sources": [{"kind": "count", "path": str(rows),
                                            "key": "rows", "bucket": 25}],
        "probe": "echo rows=7", "stale_ticks": 0, "interval": "20m", "repeat": 1,
        "deliver": "origin", "noise": [], "stack": [], "timeout": 10,
    }))
    STATE.unlink(missing_ok=True)
    mixed = run("tick", NAME).stdout.strip()
    check("probe value wins over source value", "rows=7" in mixed, mixed)

    cleanup()
    print(f"\n{len(fails)} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
