#!/usr/bin/env python3
"""
Live HBM-temperature-vs-memory-clock correlator, for the "the VRAM is overheating so it
drops out of 945MHz" theory.

Samples card1 every INTERVAL seconds while the ingest runs, logs to CSV, and reports
whether mclk state movements actually track memory temperature:

    python3 ~/benchmarks/v320-hbm-watch.py [interval_s]

Writes ~/benchmarks/v320-hbm-watch.csv and APPENDS a summary line per sample to
~/benchmarks/v320-hbm-watch.log. Read-only.

Reading it: if the theory holds you will see mclk fall to 500/167 while mem temp is
HIGH and rising (approaching the card's 95C HBM limit), and recover as it falls.
If mclk wanders between 500/800/945 while mem temp sits flat around 45-55C, the clock
changes are the governor's, not thermal.
"""
import glob
import os
import statistics
import sys
import time
from datetime import datetime

DEV = "/sys/class/drm/card1/device"
HW = sorted(glob.glob(os.path.join(DEV, "hwmon", "hwmon*")))
HW = HW[0] if HW else ""
CSV = "/home/jamesontb/benchmarks/v320-hbm-watch.csv"
LOG = "/home/jamesontb/benchmarks/v320-hbm-watch.log"
INTERVAL = int(sys.argv[1]) if len(sys.argv) > 1 else 30


def rd(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except Exception:
        return ""


def active(dom):
    for ln in rd(os.path.join(DEV, f"pp_dpm_{dom}")).splitlines():
        if "*" in ln:
            return ln.split("Mhz")[0].strip().split()[-1]
    return "?"


def num(p, d=1.0):
    try:
        return float(rd(p).split()[0]) / d
    except Exception:
        return None


def sample():
    return {
        "t": datetime.now().strftime("%H:%M:%S"),
        "sclk": active("sclk"), "mclk": active("mclk"), "socclk": active("socclk"),
        "pw": num(os.path.join(HW, "power1_input"), 1e6),
        "edge": num(os.path.join(HW, "temp1_input"), 1000),
        "jn": num(os.path.join(HW, "temp2_input"), 1000),
        "mem": num(os.path.join(HW, "temp3_input"), 1000),
        "busy": rd(os.path.join(DEV, "gpu_busy_percent")),
    }


if not os.path.exists(CSV):
    with open(CSV, "w") as f:
        f.write("time,sclk,mclk,socclk,power_w,edge_c,jn_c,mem_c,busy\n")


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)
    with open(LOG, "a") as f:
        f.write(f"[{datetime.now():%H:%M:%S}] {m}\n")


log(f"=== hbm-watch up: sampling every {INTERVAL}s -> {CSV} ===")
rows = []
idle_pairs = []      # (mem_temp, mclk) for correlation

while True:
    s = sample()
    try:
        with open(CSV, "a") as f:
            f.write(f"{s['t']},{s['sclk']},{s['mclk']},{s['socclk']},{s['pw']},"
                    f"{s['edge']},{s['jn']},{s['mem']},{s['busy']}\n")
    except Exception:
        pass
    rows.append(s)
    if s["mclk"].isdigit() and s["mem"] is not None and s["busy"].isdigit() and int(s["busy"]) > 30:
        idle_pairs.append((s["mem"], int(s["mclk"])))

    # rolling view
    hot = [r for r in rows[-40:] if r["mem"] is not None and r["mem"] >= 80]
    tail = rows[-40:]
    if len(tail) >= 4 and idle_pairs:
        hi = [m for t, m in idle_pairs if t >= statistics.median([x[0] for x in idle_pairs])]
        lo = [m for t, m in idle_pairs if t < statistics.median([x[0] for x in idle_pairs])]
        note = ""
        if hi and lo:
            mh, ml = statistics.mean(hi), statistics.mean(lo)
            note = f" | mclk when hotter: {mh:.0f} vs cooler: {ml:.0f}"
            if mh < ml - 100:
                note += "  <- clock FALLS with heat: theory holds"
            elif mh >= ml - 100:
                note += "  <- clock does not fall with heat: not thermal"
    else:
        note = ""
    log(f"mclk {s['mclk']:>4} sclk {s['sclk']:>4} soc {s['socclk']:>4} | mem {s['mem']}C "
        f"jn {s['jn']}C edge {s['edge']}C | {s['pw']}W busy {s['busy']}% | "
        f"samples {len(rows)}, peak mem {max((r['mem'] or 0) for r in rows):.0f}C{note}")
    time.sleep(INTERVAL)
