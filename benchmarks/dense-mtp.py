#!/usr/bin/env python3
"""Salvage dense models on the MI25 via speculation: MTP amortizes per-weight
dequant ALU cost across the tokens verified in one pass. Dense 9B (Dirk-Q4_K_M
with embedded MTP head) on Vulkan1: no-MTP baseline vs MTP n-max 3/5."""
import json, os, re, subprocess, time, urllib.request, csv

SRV = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server"
FALLBACK = "/mnt/newvolume/models/Qwen3.8-9B-Q4_K_M.gguf"
OUT = "/home/jamesontb/benchmarks/dense-mtp.csv"
LOG = "/tmp/dense-mtp.log"
PROMPT = {"messages": [{"role": "user", "content": "Explain how a hash map resolves collisions."}],
          "max_tokens": 128, "temperature": 0.2}

# resolve the Dirk-9B path from llama-swap's config (it carries the MTP head)
M = FALLBACK
try:
    cfg = open("/home/jamesontb/llama-swap/config.yaml").read()
    m = re.search(r"Dirk-Qwen3\.8-9B-Q4_K_M:.*?--model\s+(\S+\.gguf)", cfg, re.S)
    if m and os.path.exists(m.group(1)): M = m.group(1)
except Exception: pass
print("model:", M, flush=True)

def run(nmax, label):
    subprocess.run(["pkill", "-x", "llama-server"]); time.sleep(3)
    cmd = [SRV, "--port", "8098", "-m", M, "-ngl", "99", "-c", "32768", "--parallel", "1",
           "--no-webui", "-fa", "on", "-dev", "Vulkan1", "-ctk", "q8_0", "-ctv", "q8_0"]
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
            print(f"{label:14s} LOAD FAILED", flush=True)
            with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, nmax, "", "LOAD FAILED"])
            return
        time.sleep(2)
        req = urllib.request.Request("http://127.0.0.1:8098/v1/chat/completions",
                                     data=json.dumps(PROMPT).encode(),
                                     headers={"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(req, timeout=600))
        tg = round(d["timings"]["predicted_per_second"], 2)
        time.sleep(1)
        m = re.findall(r"draft acceptance = ([\d.]+).*?mean acceptance length =\s*([\d.]+)", open(LOG, errors="ignore").read())
        acc = f"acc={m[-1][0]} len={m[-1][1]}" if m else "no-stats"
        print(f"{label:14s} n-max={str(nmax):5s} tg={tg} t/s  {acc}", flush=True)
    except Exception as e:
        print(f"{label:14s} ERROR {str(e)[:110]}", flush=True)
    finally:
        with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, nmax, tg, acc])
        lp.terminate(); time.sleep(2)
        if lp.poll() is None: lp.kill()
        time.sleep(3)

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh: csv.writer(fh).writerow(["config", "n_max", "tg128", "draft"])

run(None, "dense-noMTP")
run(3, "dense-mtp3")
run(5, "dense-mtp5")
print("ALL DONE")
