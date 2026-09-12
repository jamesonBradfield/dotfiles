#!/usr/bin/env python3
"""Attack the MoE fixed-cost bottleneck directly: Vulkan submission knobs on the
record config (8B-A1B FP4_FAST, 143.7 t/s). Old GCN may benefit from the graphics
queue or from disabling async submission (both env vars verified present in backend)."""
import json, os, subprocess, time, csv

B = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
M = "/mnt/newvolume/models/rocmfp4/LFM2.5-8B-A1B-ROCMFP4_FAST.gguf"
OUT = "/home/jamesontb/benchmarks/vk-knobs.csv"
CONFIGS = [
    ("baseline", {}),
    ("gfx-queue", {"GGML_VK_ALLOW_GRAPHICS_QUEUE": "1"}),
    ("no-async", {"GGML_VK_DISABLE_ASYNC": "1"}),
    ("both", {"GGML_VK_ALLOW_GRAPHICS_QUEUE": "1", "GGML_VK_DISABLE_ASYNC": "1"}),
]

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh: csv.writer(fh).writerow(["config", "tg128", "pp512"])

for label, env in CONFIGS:
    subprocess.run(["pkill", "-x", "llama-bench"]); time.sleep(2)
    e = dict(os.environ); e.update(env)
    for var in ("GGML_VK_ALLOW_GRAPHICS_QUEUE", "GGML_VK_DISABLE_ASYNC"):
        e.pop(var, None) if var not in env else None
    e.update(env)
    try:
        p = subprocess.run([B, "-m", M, "-ngl", "99", "-p", "512", "-n", "128", "-r", "3",
                            "-dev", "Vulkan1", "-o", "json"], capture_output=True, text=True,
                           timeout=1200, env=e)
        pp = tg = ""
        for t in json.loads(p.stdout):
            if t.get("n_prompt") == 512: pp = round(t.get("avg_ts", 0), 2)
            if t.get("n_gen") == 128:    tg = round(t.get("avg_ts", 0), 2)
        print(f"{label:12s} tg={tg} t/s  pp={pp}", flush=True)
    except Exception as ex:
        tg = pp = f"ERR {str(ex)[:60]}"
        print(f"{label:12s} ERROR {str(ex)[:80]}", flush=True)
    with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, tg, pp])
print("ALL DONE")
