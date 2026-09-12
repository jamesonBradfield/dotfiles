#!/usr/bin/env python3
"""
Sustained-load wake-up test for the V320.

Question: is the 343 t/s / 775 MHz state a *cold* DPM state that climbs under
sustained load (which would explain why the 459 t/s figure came after hours of
ingest), or is it a persistent governor state?

Runs llama-bench repeatedly (same flags as quant-experiment.sh cell B1) and samples
all three clock domains - sclk, mclk AND socclk (mclk cannot exceed socclk on Vega).

    python3 ~/benchmarks/v320-wakeup.py 3 3      # 3 laps x 3 reps

Prints per-lap t/s plus a 30-second bucketed trajectory of clocks and power.
Read-only: changes no settings.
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

LAPS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
REPS = int(sys.argv[2]) if len(sys.argv) > 2 else 3

Q = "/home/jamesontb/benchmarks/quant-experiment.sh"
MODEL = "/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-Genesis-V7-Q2_0_ROCMFPX.gguf"
DEV = "/sys/class/drm/card1/device"
HW = sorted(glob.glob(os.path.join(DEV, "hwmon", "hwmon*")))
HW = HW[0] if HW else ""
OUT = "/home/jamesontb/benchmarks/v320-wakeup.samples"

txt = open(Q).read()
m = re.search(r"^FORK=(.+)$", txt, re.M)
fork = m.group(1).strip().strip('"').strip("'") if m else ""
BENCH = next((c for c in [os.path.join(fork, "llama-bench"), "/usr/bin/llama-bench"]
              if os.access(c, os.X_OK)), None)
if not BENCH:
    sys.exit("no llama-bench")


def rd(p):
    try:
        return open(p).read().strip()
    except Exception:
        return ""


def active(dom):
    s = rd(os.path.join(DEV, f"pp_dpm_{dom}"))
    return next((ln.split("Mhz")[0].split()[-1] for ln in s.splitlines() if "*" in ln), "?")


def snap():
    return {"pw": rd(os.path.join(HW, "power1_input")),
            "busy": rd(os.path.join(DEV, "gpu_busy_percent")),
            "sclk": active("sclk"), "mclk": active("mclk"), "socclk": active("socclk"),
            "edge": rd(os.path.join(HW, "temp1_input")),
            "jn": rd(os.path.join(HW, "temp2_input"))}


samples, stop, start = [], threading.Event(), time.time()


def sampler():
    while not stop.is_set():
        samples.append((time.time() - start, snap()))
        stop.wait(1.0)


print(f"=== wake-up test: {LAPS} laps x -r {REPS} ===")
print(f"  bench {BENCH}")
t = threading.Thread(target=sampler, daemon=True)
t.start()

results = []
for lap in range(1, LAPS + 1):
    lap_start = time.time() - start
    rows = []
    p = subprocess.Popen([BENCH, "-m", MODEL, "-p", "6144", "-n", "128", "-r", str(REPS),
                          "-ngl", "99", "-fa", "on", "-dev", "Vulkan1"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in p.stdout:
        if re.search(r"(pp6144|tg128)", line):
            rows.append(line.rstrip())
    p.wait()
    got = {}
    for r in rows:
        for k in ("pp6144", "tg128"):
            if k in r:
                mm = re.search(r"\|\s*([0-9.]+)\s*±", r)
                if mm:
                    got[k] = float(mm.group(1))
    results.append((lap, round(time.time() - start - lap_start), got))
    print(f"  lap {lap} (t={time.time()-start:.0f}s): " +
          ", ".join(f"{k} {v}" for k, v in got.items()) if got else f"  lap {lap}: no result")

stop.set()
t.join(timeout=3)

with open(OUT, "w") as f:
    f.write("t busy pw sclk mclk socclk edge jn\n")
    for tt, s in samples:
        f.write(f"{tt:.0f} {s['busy']} {s['pw']} {s['sclk']} {s['mclk']} {s['socclk']} {s['edge']} {s['jn']}\n")

print(f"\n=== per-lap results ===")
for lap, dur, got in results:
    print(f"  lap {lap} ({dur}s): pp6144 {got.get('pp6144','?')}   tg128 {got.get('tg128','?')}")

loaded = [(tt, s) for tt, s in samples if s["busy"].isdigit() and int(s["busy"]) > 50]
print(f"\n=== 30s trajectory under load ({len(loaded)} loaded samples of {len(samples)}) ===")
print("   bucket   busy   power   sclk(dom)      mclk(dom)     socclk(dom)   jn")
buckets = collections.defaultdict(list)
for tt, s in loaded:
    buckets[int(tt // 30)].append(s)
for b in sorted(buckets):
    ss = buckets[b]
    pw = [int(s["pw"]) / 1e6 for s in ss if s["pw"].isdigit()]
    sc = collections.Counter(s["sclk"] for s in ss).most_common(1)[0][0]
    mc = collections.Counter(s["mclk"] for s in ss).most_common(1)[0][0]
    soc = collections.Counter(s["socclk"] for s in ss).most_common(1)[0][0]
    jn = statistics.mean(int(s["jn"]) / 1000 for s in ss if s["jn"].isdigit())
    bs = statistics.mean(int(s["busy"]) for s in ss if s["busy"].isdigit())
    print(f"   {b*30:>4}-{b*30+30:<4} {bs:>3.0f}%  {statistics.mean(pw):>5.0f}W  {sc:>8}      {mc:>8}      {soc:>8}     {jn:.0f}C")
print(f"\n  samples: {OUT}")
