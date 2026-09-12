#!/usr/bin/env python3
"""Tier-2 easy levers: zero-code config A/B on the MI25 (Vulkan1).
Sources: daimonionnn Vega toolkit (-fa 0, -ub 2048), RADV guide (nogttspill),
and our fork's own untested env knobs. Two models: MoE record + dense 9B."""
import csv, json, os, subprocess, time

B = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
MOE = "/mnt/newvolume/models/rocmfp4/LFM2.5-8B-A1B-ROCMFP4_FAST.gguf"
DENSE = "/mnt/newvolume/models/rocmfp4/Qwopus3.5-9B-v3-ROCMFP4_FAST.gguf"
OUT = "/home/jamesontb/benchmarks/lever-tests.csv"

CONFIGS = [
    ("baseline",                    {}, [], "fa on, ub 512"),
    ("fa-off",                      {}, ["-fa", "0"], ""),
    ("ub-2048",                     {}, ["-b", "2048", "-ub", "2048"], ""),
    ("fa-off+ub2048",               {}, ["-fa", "0", "-b", "2048", "-ub", "2048"], ""),
    ("nogttspill",                  {"RADV_PERFTEST": "nogttspill"}, [], ""),
    ("no-fusion",                   {"GGML_VK_DISABLE_FUSION": "1"}, [], ""),
    ("force-mmvvq",                 {"GGML_VK_FORCE_MMVQ": "1"}, [], ""),
    ("disable-f16",                 {"GGML_VK_DISABLE_F16": "1"}, [], ""),
]

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh:
        csv.writer(fh).writerow(["config", "model", "tg128", "pp512", "note"])

for label, env, extra, note in CONFIGS:
    for mname, path in (("MoE", MOE), ("dense", DENSE)):
        subprocess.run(["pkill", "-x", "llama-bench"]); time.sleep(2)
        e = dict(os.environ); e.update(env)
        for v in ("RADV_PERFTEST", "GGML_VK_DISABLE_FUSION", "GGML_VK_FORCE_MMVQ", "GGML_VK_DISABLE_F16"):
            if v not in env: e.pop(v, None)
        tg = pp = ""
        try:
            p = subprocess.run([B, "-m", path, "-ngl", "99", "-p", "512", "-n", "128", "-r", "3",
                                "-dev", "Vulkan1", "-o", "json"] + extra,
                               capture_output=True, text=True, timeout=1200, env=e)
            for t in json.loads(p.stdout):
                if t.get("n_prompt") == 512: pp = round(t.get("avg_ts", 0), 2)
                if t.get("n_gen") == 128:    tg = round(t.get("avg_ts", 0), 2)
            print(f"{label:16s} {mname:6s} tg={tg:>7} pp={pp:>8}   {note}", flush=True)
        except Exception as ex:
            tg = pp = "ERR"
            print(f"{label:16s} {mname:6s} ERROR {str(ex)[:90]}", flush=True)
        with open(OUT, "a", newline="") as fh:
            csv.writer(fh).writerow([label, mname, tg, pp, note])
print("ALL DONE")
