#!/usr/bin/env python3
"""Salvage experiment: is the MI25's dense-model ceiling dequant-ALU-bound or power-starved?
For one model, bench Q8_0 (have) vs freshly quantized Q4_0 / Q5_0 (pure-ALU dequant, no tables),
with fork engine AND stock engine, while sampling sclk/power/temp to catch throttling."""
import csv, json, os, subprocess, threading, time

FORKB = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
STOCKB = "/usr/bin/llama-bench"
SRC = "/mnt/newvolume/models/Qwen3.5-9B-The-Defiant-Fable-Uncnr-Heretic-NEO-MAX-MTP-Q8_0.gguf"
Q4 = "/mnt/newvolume/models/salvage-9B-Q4_0.gguf"
Q5 = "/mnt/newvolume/models/salvage-9B-Q5_0.gguf"
OUT = "/home/jamesontb/benchmarks/salvage-formats.csv"
HW = "/sys/class/drm/card1/device/hwmon/hwmon1"

def sample(log):
    try:
        sclk = f"{HW}/../pp_dpm_sclk"
        while not log["stop"]:
            try:
                act = [l for l in open(sclk) if "*" in l]
                try:
                    p = float(open(f"{HW}/power1_input").read()) / 1e6
                except Exception:
                    p = float(open(f"{HW}/power1_average").read()) / 1e6
                t = float(open(f"{HW}/temp2_input").read()) / 1000
                log["rows"].append((act[0].split()[1] if act else "?", round(p, 1), round(t, 1)))
            except Exception: pass
            time.sleep(2)
    except Exception: pass

def bench(binary, model, label, dev="Vulkan1"):
    subprocess.run(["pkill", "-x", "llama-bench"]); time.sleep(2)
    log = {"stop": False, "rows": []}
    th = threading.Thread(target=sample, args=(log,), daemon=True); th.start()
    try:
        p = subprocess.run([binary, "-m", model, "-ngl", "99", "-p", "512", "-n", "128", "-r", "2",
                            "-dev", dev, "-o", "json"], capture_output=True, text=True, timeout=1500)
        pp = tg = ""
        for t in json.loads(p.stdout):
            if t.get("n_prompt") == 512: pp = round(t.get("avg_ts", 0), 2)
            if t.get("n_gen") == 128:    tg = round(t.get("avg_ts", 0), 2)
    except Exception as e:
        pp = tg = f"ERR {str(e)[:60]}"
    finally:
        log["stop"] = True; time.sleep(0.2)
    rows = log["rows"]
    clk = sorted({r[0] for r in rows})
    pmax = max((r[1] for r in rows), default=0); tmax = max((r[2] for r in rows), default=0)
    sz = os.path.getsize(model) / 1e9
    gbs = f"{sz*tg:.0f}" if isinstance(tg, float) else "-"
    print(f"{label:22s} tg={tg:>7} pp={pp:>8}  {sz:.2f}G  eff={gbs:>5} GB/s  sclk={clk}  pmax={pmax}W tmax={tmax}C", flush=True)
    with open(OUT, "a", newline="") as fh:
        csv.writer(fh).writerow([label, tg, pp, round(sz, 2), gbs, "|".join(clk), pmax, tmax])

# 0) produce the pure-ALU formats (from Q8 source; validated requant recipe per fork docs)
for out, mode in ((Q4, "Q4_0"), (Q5, "Q5_0")):
    if not os.path.exists(out):
        print(f"quantizing -> {os.path.basename(out)} ...", flush=True)
        subprocess.run(["llama-quantize", "--allow-requantize", SRC, out, mode],
                       capture_output=True, text=True, timeout=3600)
        print("  done:", os.path.exists(out), os.path.getsize(out) if os.path.exists(out) else "", flush=True)

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh:
        csv.writer(fh).writerow(["config", "tg128", "pp512", "size_gb", "eff_gbs", "sclk_states", "pmax_w", "tmax_c"])

for label, model in (("Q8_0 (have)", SRC), ("Q4_0 (new)", Q4), ("Q5_0 (new)", Q5)):
    if os.path.exists(model):
        bench(FORKB, model, f"fork {label}")
        bench(STOCKB, model, f"stock {label}")
print("ALL DONE")
