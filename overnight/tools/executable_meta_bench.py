#!/usr/bin/env python3
"""Run a candidate GGUF through the standard suite and emit a verdict.

This is the meta-bench primitive. It is deterministic: it runs the
existing routing + throughput probes against a candidate and produces a
normalized scorecard the agent can reason about. The agent makes the
call on whether to adopt; this tool only produces evidence.

Usage:
    meta-bench --model PATH [--label NAME] [--ctx N] [--parallel N]
               [--suite routing|throughput|both] [--json]

Exit codes: 0 completed, 1 server failed to start, 2 bad args.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BENCH_BIN = Path("/mnt/newvolume/AI/llama-spark/build-vulkan/bin/llama-server")
PROBE_DIR = Path("/home/jamesontb/spark-probe")
RUN_TPS = Path("/home/jamesontb/run_tps.py")
ROUTING = Path("/home/jamesontb/bench9.py")
DEFAULT_PORT = 18299

# Scoring weights. Tool routing dominates because that is the whole point
# of the agent lane; throughput is a tiebreaker, not a driver.
W_ROUTING = 0.70
W_SPEED = 0.20
W_THOUGHT = 0.10


def _post(port: int, body: dict, timeout: int = 600) -> dict:
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def start_server(model: Path, port: int, ctx: int, parallel: int, log: Path) -> subprocess.Popen:
    # State the batch: llama.cpp defaults to n_batch=2048, and a cache smaller than
    # the batch is the corruption class of brokkr-forge
    # reports/RESULTS_turbo_kv_quality_defect.md. Refuse rather than guess.
    if ctx < 2048:
        raise SystemExit(f"meta-bench: --ctx {ctx} < 2048 (default n_batch). "
                         "Pass --ctx >= 2048 or state a batch explicitly.")
    cmd = [
        str(BENCH_BIN), "--model", str(model), "--port", str(port),
        "--batch-size", "2048", "--ubatch-size", "512",
        "--fit-target", "2048", "--fit-ctx", str(ctx),
        "-fa", "on", "--no-webui",
        "--cache-type-k", "q4_0", "--cache-type-v", "q4_0",
        "--jinja", "--reasoning-budget", "1024",
        "--temp", "0.1", "--top-k", "50", "--repeat-penalty", "1.05",
    ]
    if parallel > 1:
        cmd += ["--parallel", str(parallel)]
    log.write_text("")
    return subprocess.Popen(cmd, stdout=log.open("w"), stderr=subprocess.STDOUT)


def wait_ready(port: int, proc: subprocess.Popen, log: Path, timeout: int = 900) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(10)
    return False


def routing_score(port: int) -> dict:
    """Run bench9.py, parse its per-case lines into a scorecard."""
    if not ROUTING.is_file():
        return {"error": "bench9.py missing"}
    p = subprocess.run([sys.executable, str(ROUTING), str(port), "meta"],
                       capture_output=True, text=True, timeout=3600)
    out = p.stdout
    cases, ok, total = [], 0, 0
    for line in out.splitlines():
        m = re.match(r"\s*\[(ok|MISS|\s*)\s+(\S+)\s*\]\s+(.*?)\s+exp=(\S+)\s+->\s+(\S+)", line)
        if m:
            hit = m.group(1).strip() == "ok"
            cases.append({"case": m.group(2), "pass": hit,
                          "expect": m.group(4), "chose": m.group(5)})
            total += 1
            ok += hit
    m = re.search(r"routing:\s*(\d+)/(\d+)", out)
    if m:
        ok, total = int(m.group(1)), int(m.group(2))
    return {"passed": ok, "total": total, "cases": cases, "raw": out[-4000:]}


def throughput(port: int) -> dict:
    """Median tokens/sec over the two trimmed-prompt probes."""
    if not RUN_TPS.is_file():
        return {"error": "run_tps.py missing"}
    p = subprocess.run([sys.executable, str(RUN_TPS), str(port), "meta", "0.1", "0.95", "50"],
                       capture_output=True, text=True, timeout=3600)
    rates = [float(m) for m in re.findall(r"tps=\s*([\d.]+)", p.stdout)]
    return {"tps_samples": rates, "tps_median": sorted(rates)[len(rates)//2] if rates else 0.0}


def scored_thinking(port: int) -> dict:
    """Does it emit reasoning we can see, and does it still answer?"""
    try:
        r = _post(port, {"messages": [{"role": "user", "content": "What is 17*23? Answer with just the number."}],
                         "max_tokens": 512, "temperature": 0.1}, timeout=180)
        m = r["choices"][0]["message"]
        think = (m.get("reasoning_content") or "").strip()
        ans = (m.get("content") or "").strip()
        return {"has_reasoning": bool(think), "reasoning_chars": len(think),
                "answered": bool(ans), "answer_preview": ans[:80]}
    except Exception as e:
        return {"error": str(e)[:200]}


def verdict(sc: dict) -> dict:
    """Summarise a run. NO adopt/reject.

    This function used to return ADOPT/HOLD/REJECT plus a weighted score.
    It no longer does, and deliberately: see known-issues.md#12. The same
    weights, two runs, and 5/8 vs 7/8 on one model -- the suite's variance is
    larger than its signal, so a weighted verdict is a confident-sounding
    artefact rather than a finding. It is also three of eight cases that
    expect `tool_search`, a feature deliberately out of scope (Kanban owns
    that chain), and throughput is prefill-bound on a ~7.5k prompt and so is
    not comparable between models.

    What it returns instead is the evidence, plus an explicit warning that a
    single run is not a result. The judgement of whether a model is worth
    running belongs to a human or the agent reading these numbers, not to a
    weighting nobody argued for.
    """
    routing = sc.get("routing", {})
    total_cases = routing.get("total") or 0
    tps = sc.get("throughput", {}).get("tps_median", 0.0)
    rt = (routing.get("passed", 0) / total_cases) if total_cases else 0.0
    think = sc.get("thinking", {})

    notes = [
        "single run; known-issues.md#8 -- do not treat as a result",
        "throughput is prefill-bound on a ~7.5k prompt, not comparable between models",
    ]
    if total_cases:
        notes.append("3 of 8 cases expect tool_search, which is out of scope (Kanban owns it)")
    else:
        notes.append("routing suite returned NO results -- the model emitted no tool calls at all")

    return {"routing_frac": round(rt, 3), "tps": tps,
            "verdict": None, "score": None,
            "verdict_withheld": True,
            "why": "withheld: the suite cannot support a verdict; see known-issues.md#12",
            "caveats": notes}


def main() -> int:
    ap = argparse.ArgumentParser(prog="meta-bench")
    ap.add_argument("--model", required=True, help="path to candidate GGUF")
    ap.add_argument("--label", default=None)
    ap.add_argument("--ctx", type=int, default=65536)
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--suite", choices=["routing", "throughput", "both"], default="both")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    model = Path(args.model).expanduser()
    if not model.is_file():
        print(f"ERR no such model: {model}", file=sys.stderr)
        return 2
    label = args.label or model.stem

    log = Path("/tmp/opencode/meta_bench_server.log")
    log.parent.mkdir(parents=True, exist_ok=True)

    # Free the port if a prior run left a server behind.
    subprocess.run(["bash", "-c",
                    f"ps -eo pid,cmd | grep 'llama-server.*--port {args.port}' | grep -v grep | "
                    f"awk '{{print $1}}' | xargs -r kill"], check=False)

    t0 = time.time()
    proc = start_server(model, args.port, args.ctx, args.parallel, log)
    print(f"[meta-bench] {label}: cold load (this can take minutes)...", flush=True)
    if not wait_ready(args.port, proc, log):
        print("[meta-bench] server failed to start:", file=sys.stderr)
        print(log.read_text()[-1500:], file=sys.stderr)
        proc.kill()
        return 1
    load_s = round(time.time() - t0, 1)
    print(f"[meta-bench] ready in {load_s}s", flush=True)

    scorecard = {"label": label, "model": str(model), "ctx": args.ctx,
                 "ubatch": 512, "batch": 2048,
                 "parallel": args.parallel, "cold_load_s": load_s}

    try:
        scorecard["thinking"] = scored_thinking(args.port)
        if args.suite in ("throughput", "both"):
            scorecard["throughput"] = throughput(args.port)
            print(f"[meta-bench] throughput: {scorecard['throughput'].get('tps_median')} t/s", flush=True)
        if args.suite in ("routing", "both"):
            scorecard["routing"] = routing_score(args.port)
            print(f"[meta-bench] routing: {scorecard['routing'].get('passed')}/"
                  f"{scorecard['routing'].get('total')}", flush=True)
        scorecard["verdict"] = verdict(scorecard)
    finally:
        proc.kill()
        proc.wait(timeout=30)

    if args.json:
        print(json.dumps(scorecard, indent=2))
    else:
        v = scorecard["verdict"]
        print(f"\n=== {label}")
        print(f"  routing {v['routing_frac']:.0%}  tps {v['tps']}")
        print(f"  verdict: WITHHELD -- {v['why']}")
        for c in v.get("caveats", []):
            print(f"    - {c}")
    Path("/home/jamesontb/overnight/reports").mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    Path(f"/home/jamesontb/overnight/reports/metabench-{slug}.json").write_text(
        json.dumps(scorecard, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())