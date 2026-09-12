#!/usr/bin/env python3
"""MCLK OC diagnostic at 1000 MHz (was 945). Three configs, each with an MCLK sampler:
  Q8 dense  - bandwidth-bound   (945 MHz baseline 25.41 t/s)
  FP4 dense - transaction-bound (945 MHz baseline 35.44 t/s)
  MoE 8B-A1B- fixed-cost-bound  (945 MHz baseline 143.7 t/s)
Prediction matrix: Q8 scales & FP4 flat => transaction-bound confirmed (kernel is the fix).
                   both scale            => memory speed is a broad lever.
                   neither scales        => the limit is upstream of memory entirely."""
import json, os, subprocess, threading, time, csv

B = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
HW = "/sys/class/drm/card1/device/hwmon/hwmon1"
D = "/sys/class/drm/card1/device"
OUT = "/home/jamesontb/benchmarks/mclk-1000.csv"
MODELS = [("Q8 dense (bandwidth)", "/mnt/newvolume/models/Qwen3.5-9B-The-Defiant-Fable-Uncnr-Heretic-NEO-MAX-MTP-Q8_0.gguf", 25.41),
          ("FP4 dense (transaction)", "/mnt/newvolume/models/rocmfp4/Qwopus3.5-9B-v3-ROCMFP4_FAST.gguf", 35.44),
          ("MoE 8B-A1B (fixed-cost)", "/mnt/newvolume/models/rocmfp4/LFM2.5-8B-A1B-ROCMFP4_FAST.gguf", 143.7)]

def sampler(log):
    while not log["stop"]:
        try:
            m = [l for l in open(f"{D}/pp_dpm_mclk") if "*" in l]
            log["mclk"].add(m[0].split()[1] if m else "?")
            log["pw"].append(float(open(f"{HW}/power1_input").read()) / 1e6)
            log["tj"].append(float(open(f"{HW}/temp2_input").read()) / 1000)
        except Exception: pass
        time.sleep(1)

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh:
        csv.writer(fh).writerow(["config", "tg128", "pp512", "baseline_945", "delta_pct", "mclk_states_seen", "max_power_W", "max_junction_C"])

for label, path, base in MODELS:
    subprocess.run(["pkill", "-x", "llama-bench"]); time.sleep(2)
    log = {"stop": False, "mclk": set(), "pw": [], "tj": []}
    th = threading.Thread(target=sampler, args=(log,), daemon=True); th.start()
    tg = pp = None
    try:
        p = subprocess.run([B, "-m", path, "-ngl", "99", "-p", "512", "-n", "128", "-r", "3",
                            "-dev", "Vulkan1", "-o", "json"], capture_output=True, text=True, timeout=1500)
        for t in json.loads(p.stdout):
            if t.get("n_prompt") == 512: pp = round(t.get("avg_ts", 0), 2)
            if t.get("n_gen") == 128:    tg = round(t.get("avg_ts", 0), 2)
    except Exception as e:
        print(f"{label}: ERROR {str(e)[:90]}", flush=True)
    finally:
        log["stop"] = True; time.sleep(0.3)
    d = f"{(tg/base-1)*100:+.1f}%" if isinstance(tg, float) else "-"
    seen = "|".join(sorted(log["mclk"], key=lambda s: float(s.replace('Mhz','')) if 'Mhz' in s else 0))
    print(f"{label:26s} tg={tg} ({d} vs 945MHz)  pp={pp}  mclk={seen}  "
          f"maxP={max(log['pw'],default=0):.0f}W maxT={max(log['tj'],default=0):.0f}C", flush=True)
    with open(OUT, "a", newline="") as fh:
        csv.writer(fh).writerow([label, tg, pp, base, d, seen, round(max(log['pw'], default=0), 1), round(max(log['tj'], default=0), 1)])
print("ALL DONE")
