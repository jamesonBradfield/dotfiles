#!/usr/bin/env python3
"""Spawn-verify a llama-swap launcher bat exactly as llama-swap invokes it.

Usage:
  python spawn-verify.py --bat F:/AI/llama-prism/llama-swap-bonsai-launcher.bat \
      --model F:/models/Model.gguf --port 9101 \
      --flags "-c 131072 -ngl 99 --flash-attn on -ctk q8_0 -ctv q8_0" \
      --reasoning-budget 1024

Checks, in order:
  1. bat + sibling llama-server.exe + model all exist; bat uses %~dp0 and
     references llama-server.exe (so the exe that runs is the sibling in the
     SAME build dir — a bat placed in the wrong build dir launches the wrong
     fork and passes --help but crashes at load).
  2. Spawns `cmd.exe /c "<bat> --port <port> -m <model> <flags> -np 1"` — the
     exact shape llama-swap uses (plain cmd, no bash env; the bat sets HIP env).
  3. Waits for /health (up to 120 s), then one tiny chat completion and reports
     content + decode tps. For thinking models pass --reasoning-budget so the
     script can warn when max_tokens would be swallowed by the budget.
  4. taskkill /T /F the whole tree (cmd + spawned server) regardless of outcome.

Exit 0 = PASS, 1 = FAIL. Stdlib only — no deps. Windows-only (taskkill).
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

DEFAULT_FLAGS = "-c 2048 -ngl 99 --flash-attn on"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bat", required=True, help="path to the launcher .bat (Windows-form path)")
    ap.add_argument("--model", required=True, help="path to the model GGUF (Windows-form path)")
    ap.add_argument("--port", type=int, default=9101)
    ap.add_argument("--flags", default=DEFAULT_FLAGS, help="server flags (minus -m/-port/-np)")
    ap.add_argument("--max-tokens", type=int, default=1500)
    ap.add_argument("--prompt", default="Reply with exactly: OK")
    ap.add_argument("--reasoning-budget", type=int, default=0,
                    help="if the server runs --reasoning-budget N, pass N here; "
                         "max_tokens must exceed it or content comes back empty")
    a = ap.parse_args()

    fails = []
    exe = os.path.join(os.path.dirname(a.bat), "llama-server.exe")
    for p, label in [(a.bat, "launcher bat"), (exe, "sibling llama-server.exe"), (a.model, "model")]:
        if not os.path.exists(p):
            fails.append(f"MISSING {label}: {p}")

    try:
        bat_txt = open(a.bat, encoding="utf-8", errors="replace").read()
    except OSError as e:
        bat_txt = ""
        fails.append(f"cannot read bat: {e}")
    if "llama-server.exe" not in bat_txt:
        fails.append(f"bat does not reference llama-server.exe: {a.bat}")
    if "%~dp0" not in bat_txt:
        fails.append("bat does not use %~dp0 (would launch wrong exe from wrong cwd)")

    if fails:
        print("FAIL (static)")
        for f in fails:
            print("  -", f)
        sys.exit(1)

    cmd = f'cmd.exe /c "{a.bat} --port {a.port} -m {a.model} {a.flags} -np 1"'
    proc = subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def http_ok():
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{a.port}/health", timeout=3) as r:
                return r.status == 200
        except Exception:
            return False

    t0 = time.time()
    up = False
    while time.time() - t0 < 120:
        if http_ok():
            up = True
            break
        if proc.poll() is not None:
            fails.append(f"spawn: bat exited early, code {proc.returncode} "
                         f"(0xC0000409 = exe crash at warmup, e.g. wrong build for the quant)")
            break
        time.sleep(2)
    if not up:
        fails.append("spawn: /health never came up within 120s")

    if up:
        body = json.dumps({"model": "t",
                           "messages": [{"role": "user", "content": a.prompt}],
                           "max_tokens": a.max_tokens, "temperature": 0}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{a.port}/v1/chat/completions",
                                     data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                d = json.load(r)
            msg = d["choices"][0]["message"]
            content = msg.get("content", "")
            tps = d.get("timings", {}).get("predicted_per_second")
            print(f"content: {content!r}")
            print(f"decode tps: {tps}")
            if a.reasoning_budget and a.max_tokens <= a.reasoning_budget:
                fails.append(f"max_tokens ({a.max_tokens}) <= reasoning-budget "
                             f"({a.reasoning_budget}): content will be empty on thinking models")
            if not content.strip():
                fails.append("completion: empty content")
            if not tps or tps < 5:
                fails.append(f"completion: implausible tps {tps}")
        except Exception as e:
            fails.append(f"completion failed: {e}")

    subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)

    print("RESULT:", "PASS" if not fails else "FAIL")
    for f in fails:
        print("  -", f)
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
