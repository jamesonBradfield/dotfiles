#!/usr/bin/env python3
"""ROCmFPX gfx900 (MI25) vs RDNA3 (7700XT) characterization for upstream PR.
Appends one CSV row per (model, device) so progress survives; skips done combos."""
import json, os, subprocess, csv, time, sys

BENCH = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
D = "/mnt/newvolume/models/rocmfp4"
OUT = "/home/jamesontb/benchmarks/fpx-matrix.csv"
FIELDS = ["file", "params", "size_gib", "device", "pp512", "tg128", "err"]

# Phase 1: controlled format families (same model, 5 layouts)
P1 = []
for fam in ["LFM2.5-8B-A1B", "LFM2.5-1.2B-Instruct"]:
    for fmt in ["Q2_0_ROCMFPX", "Q3_0_ROCMFPX", "Q6_0_ROCMFPX", "ROCMFP4_FAST", "ROCMFP4_FAST_COHERENT"]:
        P1.append(f"{fam}-{fmt}.gguf")
P1 += ["Phi-4-mini-instruct-Q2_0_ROCMFPX.gguf", "Phi-4-mini-instruct-Q2_0_ROCMFPX_IMATRIX.gguf",
       "Phi-4-mini-instruct-ROCMFP4_FAST.gguf", "Phi-4-mini-instruct-ROCMFP4_FAST_EVEN.gguf"]

# Phase 2: the interesting single models (big / MoE / own fine-tunes)
P2 = ["Qwen3.6-27B-Q2_0_ROCMFPX.gguf",           # dense 27B on MI25 — the headline question
      "Qwen3.6-35B-A3B-MTP-Q2_0_ROCMFPX.gguf",   # 35B MoE on a 16GB card
      "Qwen3.6-35B-A3B-Genesis-V7-Q2_0_ROCMFPX.gguf",
      "LFM2.5-8B-A1B-Opus-Distil-Q6_0_ROCMFPX.gguf",
      "Ornith-1.5-9B-Q6_0_ROCMFPX.gguf",
      "qwen3.8-9b-hf-fc-v29-armB2-175-Q4_0_ROCMFP4_FAST.gguf",
      "Qwopus3.5-9B-v3-ROCMFP4_FAST.gguf"]

TODO = [(f, d) for f in P1 + P2 for d in ("Vulkan1", "Vulkan0")]

done = set()
if os.path.exists(OUT):
    with open(OUT) as fh:
        for r in csv.DictReader(fh):
            done.add((r["file"], r["device"]))

new = not os.path.exists(OUT)
fh = open(OUT, "a", newline="")
w = csv.DictWriter(fh, FIELDS)
if new:
    w.writeheader()

for fname, dev in TODO:
    if (fname, dev) in done:
        continue
    path = os.path.join(D, fname)
    if not os.path.exists(path):
        w.writerow({"file": fname, "device": dev, "err": "missing"}); fh.flush(); continue
    row = {"file": fname, "device": dev}
    label = "MI25" if dev == "Vulkan1" else "7700XT"
    try:
        p = subprocess.run([BENCH, "-m", path, "-ngl", "99", "-p", "512", "-n", "128",
                            "-r", "2", "-dev", dev, "-o", "json"],
                           capture_output=True, text=True, timeout=1200)
        data = json.loads(p.stdout)
        for t in data:
            if t.get("n_prompt", 0) == 512: row["pp512"] = round(t.get("avg_ts", 0), 2)
            if t.get("n_gen", 0) == 128:    row["tg128"] = round(t.get("avg_ts", 0), 2)
            row["params"] = t.get("model_params", "")
            row["size_gib"] = round(t.get("model_size", 0) / 2**30, 2)
        if "tg128" not in row: row["err"] = (p.stderr or p.stdout)[-200:].replace("\n", " ")
    except Exception as e:
        row["err"] = str(e)[:180].replace("\n", " ")
        subprocess.run(["pkill", "-x", "llama-bench"])
    w.writerow(row); fh.flush()
    print(f"{label:6s} {fname[:52]:52s} tg={row.get('tg128','-')} pp={row.get('pp512','-')} {row.get('err','')[:60]}", flush=True)

fh.close()
print("ALL DONE")
