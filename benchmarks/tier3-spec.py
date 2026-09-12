#!/usr/bin/env python3
"""Tier-3: our fork's untested speculative-decoding knobs on the best dual config.
Reference: KAT dual ts 4,14, MTP n-max 3 = 66.3 t/s, no-MTP = 56.3 t/s.
Tests: p-min sweep, n-min, strict-qwen verification, and ngram-based drafting
(no draft-model compute at all — attractive for repetitive code)."""
import json, os, re, subprocess, time, urllib.request, csv

SRV = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server"
KAT = "/mnt/newvolume/models/rocmfp4/KAT-Coder-V2.5-Dev-MTP-ROCMFP4_FAST.gguf"
TIEL = "/home/jamesontb/Downloads/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf"
OUT = "/home/jamesontb/benchmarks/tier3-spec.csv"
LOG = "/tmp/tier3.log"
PROMPT = {"messages": [{"role": "user", "content": "Write a Rust function that reverses a linked list."}],
          "max_tokens": 128, "temperature": 0.2}

CASES = [
    ("kat-mtp-nmax3",        KAT,  ["-dev", "Vulkan0,Vulkan1", "-sm", "layer", "-ts", "4,14"],
                             ["--spec-type", "draft-mtp", "--spec-draft-n-max", "3"]),
    ("kat-mtp-pmin50",       KAT,  ["-dev", "Vulkan0,Vulkan1", "-sm", "layer", "-ts", "4,14"],
                             ["--spec-type", "draft-mtp", "--spec-draft-n-max", "5", "--spec-draft-p-min", "0.50"]),
    ("kat-mtp-nmin1",        KAT,  ["-dev", "Vulkan0,Vulkan1", "-sm", "layer", "-ts", "4,14"],
                             ["--spec-type", "draft-mtp", "--spec-draft-n-max", "8", "--spec-draft-n-min", "1"]),
    ("kat-ngram-mapk",       KAT,  ["-dev", "Vulkan0,Vulkan1", "-sm", "layer", "-ts", "4,14"],
                             ["--spec-type", "ngram-map-k", "--spec-ngram-map-k-size-n", "8",
                              "--spec-ngram-map-k-size-m", "4", "--spec-ngram-map-k-min-hits", "2"]),
    ("tiel-mtp-nmax3",       TIEL, ["-dev", "Vulkan1"],
                             ["--spec-type", "draft-mtp", "--spec-draft-n-max", "3"]),
    ("tiel-ngram-mapk",      TIEL, ["-dev", "Vulkan1"],
                             ["--spec-type", "ngram-map-k", "--spec-ngram-map-k-size-n", "8",
                              "--spec-ngram-map-k-size-m", "4", "--spec-ngram-map-k-min-hits", "2"]),
]

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh: csv.writer(fh).writerow(["case", "tg", "draft"])

for label, model, devflags, specflags in CASES:
    subprocess.run(["pkill", "-x", "llama-server"]); time.sleep(3)
    if not os.path.exists(model):
        print(f"{label:20s} MODEL MISSING"); continue
    cmd = [SRV, "--port", "8100", "-m", model, "-ngl", "99", "-c", "8192", "--parallel", "1",
           "--no-webui", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"] + devflags + specflags
    lp = subprocess.Popen(cmd, stdout=open(LOG, "w"), stderr=subprocess.STDOUT)
    tg = acc = ""
    try:
        ok = False
        for _ in range(100):
            if "model loaded" in open(LOG, errors="ignore").read(): ok = True; break
            if lp.poll() is not None: break
            time.sleep(4)
        if not ok:
            print(f"{label:20s} LOAD FAILED: {open(LOG,errors='ignore').read()[-160:]}", flush=True)
            with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, "", "LOAD FAILED"])
            continue
        time.sleep(2)
        req = urllib.request.Request("http://127.0.0.1:8100/v1/chat/completions",
                                     data=json.dumps(PROMPT).encode(),
                                     headers={"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(req, timeout=900))
        tg = round(d["timings"]["predicted_per_second"], 2)
        time.sleep(1)
        m = re.findall(r"draft acceptance = ([\d.]+).*?mean acceptance length =\s*([\d.]+)", open(LOG, errors="ignore").read())
        acc = f"acc={m[-1][0]} len={m[-1][1]}" if m else "no-stats"
        print(f"{label:20s} tg={tg:>7} t/s  {acc}", flush=True)
    except Exception as e:
        print(f"{label:20s} ERROR {str(e)[:110]}", flush=True)
    finally:
        with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, tg, acc])
        lp.terminate(); time.sleep(2)
        if lp.poll() is None: lp.kill()
        time.sleep(3)
print("ALL DONE")
