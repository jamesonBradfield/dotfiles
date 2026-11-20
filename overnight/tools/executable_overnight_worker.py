#!/usr/bin/env python3
"""Overnight worker: drives an LFM lane through a task queue with CLI tools.

The model decides what to run; this harness only owns the loop, the
exec sandbox, and the logging. Every invocation is recorded so the
morning review is a transcript, not a guess.

Usage:
    overnight-worker --tasks FILE [--model NAME] [--dry-run] [--max-iters N]

Exit codes: 0 all tasks completed, 1 task aborted, 2 config error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SWAP = "http://127.0.0.1:8080/v1/chat/completions"
# LFM2.5 always emits a <think> block before any tool call; a small budget
# gets fully consumed by reasoning and the response comes back empty.
MAX_TOKENS = int(os.environ.get("OVERNIGHT_MAX_TOKENS", "8192"))
ROOT = Path("/home/jamesontb/overnight")
TOOLS_DIR = ROOT / "tools"
REPORTS = ROOT / "reports"
TRANSCRIPT = ROOT / "transcript.jsonl"

SYSTEM = """You are an overnight operations agent on a Linux box.

You run shell commands via the provided tools. You do NOT edit live
config directly. Your job is to investigate, run the supplied CLI
tools, read their output, and write a short findings report.

Rules:
- Prefer the provided CLI tools over hand-rolled shell.
- Never write to /home/jamesontb/llama-swap/config.yaml,
  /home/jamesontb/.config/hermes/config.yaml, or any systemd unit.
- Reading is fine. Propose changes in your report instead of making them.
- Write each task's conclusion with write_report.
- When a task is done, call task_done with a one-line summary.

META-BENCHMARKING (the important one):
You occupy ~27 GB of VRAM, so a candidate model cannot load while you
are resident. When you evaluate a candidate, just call:
    run_tool meta-bench --model <abs-path.gguf> --label <name>
The worker handles the whole cycle for you: it evicts you, runs the
suite, revives you, then returns the scorecard. You are NOT asked to do
anything while unloaded. After it returns:
  1. run_tool bench-history --model <name>   (per-case detail)
  2. write_report your ADOPT / HOLD / REJECT call with reasoning
  3. task_done
Be decisive. Routing reliability dominates; throughput is a tiebreaker.
Do not re-run meta-bench for a model you have already benched.

Be concise. No preamble, no restating the task.
- Keep your reasoning SHORT. You have a token budget; long thinking produces an
  empty reply and wastes an iteration. Decide, then act."""

TOOL_ENTRYPOINTS = {
    "eph-inventory": [sys.executable, str(TOOLS_DIR / "eph_inventory.py")],
    "cfg-audit": [sys.executable, str(TOOLS_DIR / "cfg_audit.py")],
    "proc-audit": [sys.executable, str(TOOLS_DIR / "proc_audit.py")],
    "vram-probe": [sys.executable, str(TOOLS_DIR / "vram_probe.py")],
    "meta-bench": [sys.executable, str(TOOLS_DIR / "meta_bench.py")],
    "bench-history": [sys.executable, str(TOOLS_DIR / "bench_history.py")],
    "web-consolidate": [sys.executable, str(TOOLS_DIR / "web_consolidate.py")],
    "reqcheck": [sys.executable, str(TOOLS_DIR / "reqcheck.py")],
    "svc-standard": [sys.executable, str(TOOLS_DIR / "svc_standard.py")],
    "journal-analytics": [sys.executable, str(TOOLS_DIR / "journal_analytics.py")],
    "lane-handover": [sys.executable, str(TOOLS_DIR / "lane_handover.py")],
}

# Meta-bench is long-running and would blow the loop's timeout budget, so it
# runs detached and the model polls bench-history for the result.
LONG_RUNNING = {"meta-bench", "web-consolidate"}


def tool_usage(name: str, base: list[str]) -> str:
    """Real --help text for a tool, so the model never guesses flags."""
    try:
        p = subprocess.run(base + ["--help"], capture_output=True, text=True, timeout=30)
        txt = (p.stdout or p.stderr).strip()
    except Exception:
        return "(help unavailable)"
    # argparse pads with whitespace; collapse so the schema stays small.
    return "\n".join(" ".join(l.split()) for l in txt.splitlines() if l.strip())[:900]


def build_tools() -> list[dict]:
    """Tool schemas with live usage text baked into each description."""
    enum = sorted(TOOL_ENTRYPOINTS)
    usage = {n: tool_usage(n, TOOL_ENTRYPOINTS[n]) for n in enum}
    usage_blob = "\n\n".join(f"### {n}\n{usage[n]}" for n in enum)

    return [
        {
            "type": "function",
            "function": {
                "name": "run_tool",
                "description": (
                    "Run one of the supplied CLI tools. The 'args' string must use "
                    "ONLY flags shown below -- do not invent flags.\n\n" + usage_blob
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "tool": {"type": "string", "enum": enum},
                        "args": {"type": "string", "description": "CLI args exactly as documented above, e.g. '--json'"},
                    },
                    "required": ["tool"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a slice of a text file. Keep slices small (offset/limit) - large reads blow up your context budget.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "offset": {"type": "integer", "description": "1-based start line, optional. Use it to page through big files."},
                        "limit": {"type": "integer", "description": "max lines, default 120, hard cap 200"},
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_report",
                "description": "Write findings for a task to its report file.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "slug": {"type": "string", "description": "e.g. '01-swap-audit'"},
                        "body": {"type": "string"},
                    },
                    "required": ["slug", "body"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "task_done",
                "description": "Mark the current task complete with a one-line summary.",
                "parameters": {
                    "type": "object",
                    "properties": {"summary": {"type": "string"}},
                    "required": ["summary"],
                },
            },
        },
    ]

READ_ALLOW = re.compile(r"^/(home/jamesontb|mnt/newvolume/(models|AI)|etc|proc/sys/vm|usr/share)/")


def log(obj: dict) -> None:
    obj["ts"] = dt.datetime.now().isoformat(timespec="seconds")
    with TRANSCRIPT.open("a") as fh:
        fh.write(json.dumps(obj) + "\n")


def run_tool(name: str, argstr: str, dry_run: bool) -> str:
    base = TOOL_ENTRYPOINTS.get(name)
    if not base:
        return f"ERR unknown tool {name!r}; available: {sorted(TOOL_ENTRYPOINTS)}"
    args = argstr.split() if argstr else []
    cmd = base + args
    log({"event": "exec", "tool": name, "args": args})
    if dry_run:
        return f"DRY-RUN would execute: {' '.join(cmd)}"
    if name == "meta-bench":
        return run_metabench_with_handover(args, dry_run)

    if name in LONG_RUNNING:
        # Detach: a cold 65k load plus the routing suite can take 30+ min.
        tag = re.sub(r"[^a-z0-9]+", "-", argstr.lower()).strip("-")[:40] or "run"
        outp = Path("/tmp/opencode") / f"metabench-{tag}.out"
        with outp.open("w") as fh:
            subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
        return (
            f"STARTED detached (pid logged). Output: {outp}\n"
            "This takes a long time (cold load + routing suite). Do NOT poll "
            "immediately and do NOT re-run it. Use bench-history to check for "
            "results later, then write the report once a result file appears."
        )

    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        return "ERR tool timed out after 300s"
    except OSError as e:
        return f"ERR could not execute {name}: {e}"
    out = p.stdout + (("\n--stderr--\n" + p.stderr) if p.stderr else "")
    return out[:12000] or f"(no output, rc={p.returncode})"


def run_metabench_with_handover(args: list[str], dry_run: bool) -> str:
    """Evict the agent lane, run the bench, revive, then report back.

    The agent lane holds ~27 GB of VRAM, so a candidate cannot load until
    the lane is released. During the bench the agent itself is unloaded,
    so this whole cycle is executed by the worker -- not the model. Only
    after revive does control return to the model to review the verdict.
    """
    handover = [sys.executable, str(TOOLS_DIR / "lane_handover.py")]
    lane = "--model LFM2.5-24B-A2B-Uncensored"
    steps = []

    if dry_run:
        return (f"DRY-RUN handover cycle:\n"
                f"  1. {handover[1]} evict {lane}\n"
                f"  2. {TOOLS_DIR/'meta_bench.py'} {' '.join(args)}\n"
                f"  3. {handover[1]} revive\n"
                f"  4. return scorecard to the model for review")

    log({"event": "handover_start", "args": args})

    # 1. release VRAM
    ev = subprocess.run(handover + ["evict", lane], capture_output=True, text=True, timeout=1200)
    steps.append("evict: " + (ev.stdout.strip().splitlines() or ["?"])[-1])
    log({"event": "handover_evict", "rc": ev.returncode, "out": ev.stdout[-300:]})

    # 2. bench the candidate with the lane gone
    try:
        mb = subprocess.run([sys.executable, str(TOOLS_DIR / "meta_bench.py")] + args,
                            capture_output=True, text=True, timeout=14400)
        bench_out = mb.stdout + (("\n--stderr--\n" + mb.stderr) if mb.stderr else "")
        bench_rc = mb.returncode
    except subprocess.TimeoutExpired:
        bench_out, bench_rc = "ERR meta-bench exceeded 4h", 124
    steps.append(f"bench rc={bench_rc}")
    log({"event": "handover_bench", "rc": bench_rc, "out": bench_out[-800:]})

    # 3. bring the agent back regardless of bench outcome
    rv = subprocess.run(handover + ["revive", lane], capture_output=True, text=True, timeout=2400)
    steps.append("revive: " + (rv.stdout.strip().splitlines() or ["?"])[-1])
    log({"event": "handover_revive", "rc": rv.returncode, "out": rv.stdout[-300:]})

    # 4. hand the verdict back for review
    return ("HANDOVER COMPLETE. Steps:\n  " + "\n  ".join(steps) +
            "\n\n=== SCORECARD ===\n" + bench_out[-6000:] +
            "\n\nReview this: call bench-history --model <name> for per-case detail, "
            "then write_report your ADOPT/HOLD/REJECT reasoning, then task_done.")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        return "ERR tool timed out after 300s"
    out = p.stdout + (("\n--stderr--\n" + p.stderr) if p.stderr else "")
    return out[:12000] or f"(no output, rc={p.returncode})"


def read_file(path: str, offset: int | None, limit: int, dry_run: bool) -> str:
    p = Path(path)
    if not READ_ALLOW.match(path):
        return f"ERR path not in allowlist: {path}"
    if dry_run:
        return f"DRY-RUN would read {path}"
    if not p.is_file():
        return f"ERR not a file: {path}"
    try:
        lines = p.read_text(errors="replace").splitlines()
    except OSError as e:
        return f"ERR {e}"
    start = max(0, (offset or 1) - 1)
    return "\n".join(lines[start : start + (limit or 120)])[:3000]


def write_report(slug: str, body: str, dry_run: bool, task_slug: str | None = None) -> str:
    """Write the report and the completion marker.

    `slug` is whatever the model passed; it names the human-readable report.
    `task_slug` is the AUTHORITATIVE id from the tasks.md heading, and it is
    the only thing allowed to name the .done marker.

    They used to be the same string, which silently broke resumability: the
    model wrote "01-config-audit", the marker became TASK-01-config-audit.done,
    and run_task looked for TASK-01.done -- so every task replayed forever,
    including the two that evict and revive the agent lane.
    """
    safe = re.sub(r"[^a-z0-9._-]+", "-", slug.lower()).strip("-")
    if not safe:
        return "ERR bad slug"
    dest = REPORTS / f"{safe}.md"
    if dry_run:
        return f"DRY-RUN would write {dest} ({len(body)} bytes)"
    REPORTS.mkdir(parents=True, exist_ok=True)
    dest.write_text(body)
    # Completion marker so a restarted worker skips this task.
    key = task_slug or slug
    (REPORTS / f"TASK-{key}.done").write_text(time.strftime("%Y-%m-%d %H:%M:%S"))
    log({"event": "report", "slug": safe, "task_slug": key, "bytes": len(body)})
    return f"wrote {dest} ({len(body)} bytes)"


def parse_tasks(path: Path) -> list[tuple[str, str]]:
    """Split the task file on '## NN' headings -> [(slug, text)]."""
    tasks: list[tuple[str, str]] = []
    cur_slug, buf = None, []
    for line in path.read_text().splitlines():
        m = re.match(r"^##\s+(\S+)\s*(.*)$", line)
        if m:
            if cur_slug:
                tasks.append((cur_slug, "\n".join(buf).strip()))
            cur_slug = m.group(1)
            buf = [f"# {m.group(2)}"]
        elif cur_slug:
            buf.append(line)
    if cur_slug:
        tasks.append((cur_slug, "\n".join(buf).strip()))
    return tasks


def chat(messages: list[dict], model: str, max_tokens: int) -> dict:
    body = {
        "model": model,
        "messages": messages,
        "tools": build_tools(),
        "max_tokens": max_tokens,
        "temperature": 0.1,
        "stream": False,
    }
    req = urllib.request.Request(
        SWAP, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


def run_task(slug: str, text: str, model: str, max_iters: int, dry_run: bool) -> dict:
    # Resumability: if this task already produced a report, don't redo it.
    # Matters because the unit runs with Restart=on-failure -- a crash must
    # not cause the whole queue to replay from the top.
    done_marker = REPORTS / f"TASK-{slug}.done"
    if done_marker.is_file():
        print(f"\n=== task {slug} === SKIPPED (already completed)", flush=True)
        log({"event": "task_skip", "slug": slug})
        return {"slug": slug, "ok": True, "iters": 0, "summary": "(already completed)"}

    print(f"\n=== task {slug} ===", flush=True)
    log({"event": "task_start", "slug": slug})
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": text + "\n\nStart now. Use the tools."},
    ]
    summary = None
    last_sig = ""
    repeats = 0
    reports_written = 0
    empties = 0
    for i in range(max_iters):
        try:
            resp = chat(messages, model, MAX_TOKENS)
        except (urllib.error.URLError, TimeoutError) as e:
            # Cold load on a 65k auto-fit lane takes minutes; back off and retry.
            print(f"  [{slug}] upstream wait: {str(e)[:80]}", flush=True)
            log({"event": "upstream_retry", "slug": slug, "err": str(e)[:200]})
            time.sleep(60)
            continue

        msg = resp["choices"][0]["message"]
        messages.append(msg)
        # Guard against reasoning-only responses: no tool call AND no text.
        if not msg.get("tool_calls") and not (msg.get("content") or "").strip():
            empties += 1
            log({"event": "empty_response", "slug": slug, "iter": i + 1, "empties": empties})
            print(f"  [{slug}] iter {i+1}: empty response (thinking ate budget?)", flush=True)
            if empties >= 2:
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Your previous replies were empty. Emit a tool call now. "
                            "Start with run_tool or write_report. Keep thinking short."
                        ),
                    }
                )
                empties = 0
            continue
        empties = 0

        calls = msg.get("tool_calls") or []
        if not calls:
            log({"event": "no_tool_calls", "slug": slug, "content": (msg.get("content") or "")[:500]})
            summary = (msg.get("content") or "").strip()[:200]
            break

        for c in calls:
            fn = c["function"]["name"]
            try:
                a = json.loads(c["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                a = {}
            if fn == "run_tool":
                res = run_tool(a.get("tool", ""), a.get("args", ""), dry_run)
            elif fn == "read_file":
                res = read_file(a.get("path", ""), a.get("offset"), min(a.get("limit", 120), 200), dry_run)
            elif fn == "write_report":
                res = write_report(a.get("slug", slug), a.get("body", ""), dry_run,
                                   task_slug=slug)
                if not dry_run and res.startswith("wrote "):
                    reports_written += 1
            elif fn == "task_done":
                # Require a written report first, so every task leaves an artifact.
                if not reports_written:
                    res = (
                        "ERR no report written yet for this task. Call write_report "
                        "with your findings, then call task_done again."
                    )
                    messages.append({"role": "tool", "tool_call_id": c["id"], "content": res})
                    log({"event": "done_without_report", "slug": slug})
                    continue
                summary = a.get("summary", "")
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": "ok"})
                log({"event": "task_done", "slug": slug, "summary": summary})
                return {"slug": slug, "ok": True, "iters": i + 1, "summary": summary}
            else:
                res = f"ERR unknown function {fn}"
            log({"event": "tool_result", "slug": slug, "fn": fn, "result": res[:1500]})
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": res})
        print(f"  [{slug}] iter {i+1}: {len(calls)} tool call(s)", flush=True)

        # Loop breaker: escalate rather than reset, so a model that ignores one
        # nudge gets a second, and never let it burn the whole budget.
        sig = json.dumps(
            sorted((c["function"]["name"], c["function"].get("arguments", "")[:120]) for c in calls),
            sort_keys=True,
        )
        if sig == last_sig:
            repeats += 1
            log({"event": "loop_break", "slug": slug, "iter": i + 1, "repeats": repeats})
            print(f"  [{slug}] iter {i+1}: LOOP x{repeats}", flush=True)
            if repeats == 1:
                messages.append({"role": "user", "content":
                    "STOP re-running that tool. You already have its output. "
                    "Call write_report now with what you found so far."})
            else:
                messages.append({"role": "user", "content":
                    "You are wedged. Do exactly these two calls, nothing else: "
                    "1) write_report (slug + body with findings so far) "
                    "2) task_done. No more exploration."})
        else:
            repeats = 0
        last_sig = sig

        # Budget guard: force a report before we run out of iterations.
        # Without this the model explores until max_iters and returns nothing.
        remaining = max_iters - (i + 1)
        if remaining <= 3 and not reports_written:
            messages.append({"role": "user", "content":
                f"{remaining} iterations left and NO report written. Call write_report "
                "NOW with findings so far, then task_done. Stop exploring."})

    log({"event": "task_end", "slug": slug, "summary": summary, "maxed": summary is None})
    return {"slug": slug, "ok": summary is not None, "iters": max_iters, "summary": summary}


def main() -> int:
    ap = argparse.ArgumentParser(prog="overnight-worker")
    ap.add_argument("--tasks", default=str(ROOT / "tasks.md"))
    ap.add_argument("--model", default="LFM2.5-24B-A2B-Uncensored")
    ap.add_argument("--max-iters", type=int, default=14)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", default=None, help="run a single task slug")
    args = ap.parse_args()

    tasks = parse_tasks(Path(args.tasks))
    if args.only:
        tasks = [t for t in tasks if t[0].startswith(args.only)]
    if not tasks:
        print("no tasks found", file=sys.stderr)
        return 2

    REPORTS.mkdir(parents=True, exist_ok=True)
    TRANSCRIPT.touch()
    log({"event": "run_start", "model": args.model, "tasks": [t[0] for t in tasks], "dry_run": args.dry_run})

    results = []
    for slug, text in tasks:
        try:
            results.append(run_task(slug, text, args.model, args.max_iters, args.dry_run))
        except KeyboardInterrupt:
            log({"event": "interrupted", "slug": slug})
            break

    summary_path = REPORTS / "SUMMARY.json"
    summary_path.write_text(json.dumps(results, indent=2))
    ok = sum(1 for r in results if r["ok"])
    print(f"\n=== {ok}/{len(results)} tasks completed -> {summary_path}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())