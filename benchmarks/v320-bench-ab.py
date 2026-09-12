#!/usr/bin/env python3
"""
Bench the V320 (card1) on the Genesis Q2_0_ROCMFPX file using the exact same flags
as quant-experiment.sh cell B1, while sampling power / clocks / temps on a fixed timer
(independent of how often llama-bench prints).

    python3 ~/benchmarks/v320-bench-ab.py 170w

Writes ~/benchmarks/v320-ab-<tag>.samples and prints the bench rows + a load summary.
Read-only: changes nothing about the card's configuration.
"""
import collections
import glob
import os
import re
import statistics
import subprocess
import sys
import threading
import time

TAG = sys.argv[1] if len(sys.argv) > 1 else "run"
Q = "/home/jamesontb/benchmarks/quant-experiment.sh"
MODEL = "/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-Genesis-V7-Q2_0_ROCMFPX.gguf"
FLAGS = ["-p", "6144", "-n", "128", "-r", "3", "-ngl", "99", "-fa", "on", "-dev", "Vulkan1"]
DEV = "/sys/class/drm/card1/device"
SAMPLES = f"/home/jamesontb/benchmarks/v320-ab-{TAG}.samples"
INTERVAL = 1.0

txt = open(Q).read()
m = re.search(r"^FORK=(.+)$", txt, re.M)
fork = m.group(1).strip().strip('"').strip("'") if m else "/mnt/newvolume/AI/llama-rocmfpx"
cands = [os.path.join(fork, "llama-bench"), os.path.join(fork, "build/bin/llama-bench"),
         "/usr/bin/llama-bench"]
BENCH = next((c for c in cands if os.access(c, os.X_OK)), None)
HW = sorted(glob.glob(os.path.join(DEV, "hwmon", "hwmon*")))
HW = HW[0] if HW else ""
print(f"  bench: {BENCH}")
print(f"  model: {os.path.basename(MODEL)}  flags: {' '.join(FLAGS)}")
print(f"  hwmon: {HW}")
if not BENCH:
    sys.exit("no llama-bench found")


def rd(p):
    try:
        return open(p).read().strip()
    except Exception:
        return ""


def snap():
    s = rd(os.path.join(DEV, "pp_dpm_sclk"))
    act = next((ln.split("Mhz")[0].split()[-1] for ln in s.splitlines() if "*" in ln), "?")
    ms = rd(os.path.join(DEV, "pp_dpm_mclk"))
    actm = next((ln.split("Mhz")[0].split()[-1] for ln in ms.splitlines() if "*" in ln), "?")
    return {"cap": rd(os.path.join(HW, "power1_input")) and rd(os.path.join(HW, "power1_cap")),
            "pw": rd(os.path.join(HW, "power1_input")),
            "busy": rd(os.path.join(DEV, "gpu_busy_percent")),
            "sclk": act, "mclk": actm,
            "edge": rd(os.path.join(HW, "temp1_input")),
            "jn": rd(os.path.join(HW, "temp2_input")),
            "hbm": rd(os.path.join(HW, "temp3_input"))}


samples = []
stop = threading.Event()
start = time.time()


def sampler():
    while not stop.is_set():
        samples.append((time.time() - start, snap()))
        stop.wait(INTERVAL)


th = threading.Thread(target=sampler, daemon=True)
th.start()

print(f"\n=== running with cap {snap()['cap']} uW ===\n")
rows = []
p = subprocess.Popen([BENCH, "-m", MODEL] + FLAGS, stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT, text=True, bufsize=1)
for line in p.stdout:
    line = line.rstrip()
    if re.search(r"(pp6144|tg128|build:|error|failed)", line) and not line.startswith("ggml_vulkan"):
        rows.append(line)
        print("  " + line)
p.wait()
time.sleep(2)
stop.set()
th.join(timeout=3)

with open(SAMPLES, "w") as f:
    f.write("t cap_uW power_uW busy sclk mclk edge_uC jn_uC hbm_uC\n")
    for t, s in samples:
        f.write(f"{t:.1f} {s['cap']} {s['pw']} {s['busy']} {s['sclk']} {s['mclk']} "
                f"{s['edge']} {s['jn']} {s['hbm']}\n")


def f(v, d=1.0):
    try:
        return float(v) / d
    except Exception:
        return None


loaded = [(t, s) for t, s in samples if s["busy"].isdigit() and int(s["busy"]) > 50]
print(f"\n=== V320 during the run ({len(samples)} samples, {len(loaded)} under load) ===")
if loaded:
    pw = [f(s["pw"], 1e6) for _, s in loaded if f(s["pw"]) is not None]
    cap = statistics.mean(f(s["cap"], 1e6) for _, s in loaded if f(s["cap"]))
    over = [v for v in pw if v > 115]
    print(f"  cap {cap:.0f} W   power {min(pw):.0f}-{max(pw):.0f} W (mean {statistics.mean(pw):.0f} W)")
    print(f"  samples above the old 110 W wall: {len(over)}/{len(pw)}"
          f"   {'<- cap moved, headroom is being drawn' if over else '<- never exceeded 110 W'}")
    print(f"  edge max {max(f(s['edge'],1000) for _,s in loaded):.0f} C   "
          f"junction max {max(f(s['jn'],1000) for _,s in loaded):.0f} C   "
          f"hbm max {max(f(s['hbm'],1000) for _,s in loaded):.0f} C   (limits 85/105/95)")
    cs = collections.Counter(s["sclk"] for _, s in loaded)
    cm = collections.Counter(s["mclk"] for _, s in loaded)
    print("  sclk under load: " + ", ".join(f"{k}Mhz:{v}" for k, v in cs.most_common()))
    print("  mclk under load: " + ", ".join(f"{k}Mhz:{v}" for k, v in cm.most_common()))
else:
    print("  no loaded samples captured")
print(f"  samples file: {SAMPLES}")
