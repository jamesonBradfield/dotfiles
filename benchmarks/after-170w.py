#!/usr/bin/env python3
"""Measure the 170 W cap's effect on the two reference configs, sampling clocks/power.
Baselines at 110 W: dense 9B FP4_FAST = 35.4-35.6 t/s, MoE 8B-A1B FP4_FAST = 143.7 t/s."""
import json, os, subprocess, threading, time, csv

B = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
HW = "/sys/class/drm/card1/device/hwmon/hwmon1"
D = "/sys/class/drm/card1/device"
OUT = "/home/jamesontb/benchmarks/after-170w.csv"
MODELS = [("MoE 8B-A1B", "/mnt/newvolume/models/rocmfp4/LFM2.5-8B-A1B-ROCMFP4_FAST.gguf", 143.7),
          ("dense 9B",   "/mnt/newvolume/models/rocmfp4/Qwopus3.5-9B-v3-ROCMFP4_FAST.gguf", 35.4)]

def sampler(log):
    while not log["stop"]:
        try:
            s = [l for l in open(f"{D}/pp_dpm_sclk") if "*" in l]
            p = float(open(f"{HW}/power1_input").read()) / 1e6
            t = float(open(f"{HW}/temp2_input").read()) / 1000
            log["rows"].append((s[0].split()[1] if s else "?", p, t))
        except Exception: pass
        time.sleep(1)

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh: csv.writer(fh).writerow(["model","tg128","pp512","was_110W","sclk_states","max_power_W","max_junction_C","cap_W"])

for label, path, baseline in MODELS:
    subprocess.run(["pkill","-x","llama-bench"]); time.sleep(2)
    log = {"stop": False, "rows": []}
    th = threading.Thread(target=sampler, args=(log,), daemon=True); th.start()
    tg = pp = None
    try:
        p = subprocess.run([B,"-m",path,"-ngl","99","-p","512","-n","128","-r","3","-dev","Vulkan1","-o","json"],
                           capture_output=True, text=True, timeout=1500)
        for t in json.loads(p.stdout):
            if t.get("n_prompt")==512: pp = round(t.get("avg_ts",0),2)
            if t.get("n_gen")==128: tg = round(t.get("avg_ts",0),2)
    except Exception as e:
        print(f"{label}: ERROR {str(e)[:100]}", flush=True)
    finally:
        log["stop"] = True; time.sleep(0.3)
    rows = log["rows"]
    clk = sorted({r[0] for r in rows if r[0] != "0:300Mhz"})
    pmax = max((r[1] for r in rows), default=0); tmax = max((r[2] for r in rows), default=0)
    try: cap = int(open(f"{HW}/power1_cap").read())//1000000
    except Exception: cap = "?"
    delta = f"{(tg/baseline-1)*100:+.1f}%" if isinstance(tg, float) else "-"
    print(f"{label:12s} tg={tg} t/s (110W was {baseline}, {delta})  pp={pp}  sclk={clk}  maxP={pmax:.0f}W maxT={tmax:.0f}C cap={cap}W", flush=True)
    with open(OUT, "a", newline="") as fh:
        csv.writer(fh).writerow([label, tg, pp, baseline, "|".join(clk), round(pmax,1), round(tmax,1), cap])
print("ALL DONE")
