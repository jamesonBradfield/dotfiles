#!/usr/bin/env python3
"""MTP draft-depth sweep on the KAT dual-GPU config (best split ts 4,14).
Hypothesis: fork's default --spec-draft-n-max 16 wastes ~11 always-rejected
drafts/step; acceptance profile says 3-4 is the sweet spot.
Runs: no-MTP control, then n-max 3, 5, 8."""
import json, os, subprocess, time, urllib.request, csv, re

SRV = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server"
M = "/mnt/newvolume/models/rocmfp4/KAT-Coder-V2.5-Dev-MTP-ROCMFP4_FAST.gguf"
OUT = "/home/jamesontb/benchmarks/kat-mtp-nmax.csv"
LOG = "/tmp/kat-nmax.log"
PROMPT = {"messages": [{"role": "user", "content": "Write a Rust function that reverses a linked list."}],
          "max_tokens": 128, "temperature": 0.2}

def run(nmax, label):
    subprocess.run(["pkill", "-x", "llama-server"]); time.sleep(3)
    cmd = [SRV, "--port", "8097", "-m", M, "-ngl", "99", "-c", "8192", "--parallel", "1",
           "--no-webui", "-fa", "on", "-dev", "Vulkan0,Vulkan1", "-sm", "layer",
           "-ts", "4,14", "-ctk", "q8_0", "-ctv", "q8_0"]
    if nmax: cmd += ["--spec-type", "draft-mtp", "--spec-draft-n-max", str(nmax)]
    lp = subprocess.Popen(cmd, stdout=open(LOG, "w"), stderr=subprocess.STDOUT)
    tg = acc = ""
    try:
        ok = False
        for _ in range(90):
            if "model loaded" in open(LOG, errors="ignore").read(): ok = True; break
            if lp.poll() is not None: break
            time.sleep(4)
        if not ok:
            print(f"{label:16s} LOAD FAILED", flush=True)
            with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, nmax, "", "LOAD FAILED"])
            return
        time.sleep(2)
        req = urllib.request.Request("http://127.0.0.1:8097/v1/chat/completions",
                                     data=json.dumps(PROMPT).encode(),
                                     headers={"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(req, timeout=600))
        tg = round(d["timings"]["predicted_per_second"], 2)
        time.sleep(1)
        m = re.findall(r"draft acceptance = ([\d.]+).*?mean acceptance length =\s*([\d.]+)", open(LOG, errors="ignore").read())
        acc = f"acc={m[-1][0]} len={m[-1][1]}" if m else "no-stats"
        print(f"{label:16s} n-max={str(nmax):4s} tg={tg} t/s  {acc}", flush=True)
    except Exception as e:
        print(f"{label:16s} ERROR {str(e)[:100]}", flush=True)
    finally:
        with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, nmax, tg, acc])
        lp.terminate(); time.sleep(2)
        if lp.poll() is None: lp.kill()
        time.sleep(3)

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh: csv.writer(fh).writerow(["config", "n_max", "tg128", "draft"])

run(None, "control-noMTP")
for n in (3, 5, 8):
    run(n, f"mtp-nmax{n}")
print("ALL DONE")
