#!/usr/bin/env python3
"""
Thermal / power soak logger for the dual-GPU LLM box.

Answers the two questions that decide whether an enclosure is safe and whether
the V320's 110 W PowerTune cap is binding:

  1. DRIFT  - do temps keep climbing over the run, or plateau? (first-3 vs last-3 mean)
  2. CAP    - how much of the run is the card riding its power cap? (binding detector)
  3. CLOCK  - which sclk state is it stuck in vs the states that exist?

Run it with the enclosure CLOSED and the ingest rig as the load:

    python3 ~/benchmarks/thermal-soak.py 30 before-enclosure
    python3 ~/benchmarks/thermal-soak.py 45 upp-220w

Writes ~/benchmarks/thermal-soak-<tag>.csv and prints a summary.
Does not touch any hardware setting. Read-only.
"""

import csv
import glob
import os
import statistics
import sys
import time
from datetime import datetime

CARDS = {"card1": "V320", "card2": "7700XT"}
SAMPLE_S = 10


def rd(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return ""


def num(path, div=1.0):
    v = rd(path)
    try:
        return float(v.split()[0]) / div
    except Exception:
        return None


def find_hwmon(dev):
    hits = sorted(glob.glob(os.path.join(dev, "hwmon", "hwmon*")))
    return hits[0] if hits else None


def power_w(hw):
    if not hw:
        return None
    for f in ("power1_average", "power1_input"):
        v = num(os.path.join(hw, f), 1e6)
        if v is not None:
            return v
    return None


def cap_w(hw):
    return num(os.path.join(hw, "power1_cap"), 1e6) if hw else None


def temp_c(hw, n):
    v = num(os.path.join(hw, f"temp{n}_input"), 1000.0)
    return v


def active_clock(dev, which="sclk"):
    txt = rd(os.path.join(dev, f"pp_dpm_{which}"))
    for line in txt.splitlines():
        if "*" in line:
            return line.split("Mhz")[0].strip().split()[-1] + "Mhz"
    return "?"


def all_states(dev, which="sclk"):
    txt = rd(os.path.join(dev, f"pp_dpm_{which}"))
    out = []
    for line in txt.splitlines():
        for tok in line.replace("|", " ").split():
            if tok.endswith("Mhz"):
                out.append(tok)
    return out


def cpu_temp():
    for name in glob.glob("/sys/class/hwmon/hwmon*"):
        if rd(os.path.join(name, "name")) in ("k10temp", "zenpower"):
            return num(os.path.join(name, "temp1_input"), 1000.0)
    return None


def fan_rpms():
    out = {}
    for name in glob.glob("/sys/class/hwmon/hwmon*"):
        if rd(os.path.join(name, "name")) != "nct6798":
            continue
        for f in sorted(glob.glob(os.path.join(name, "fan*_input"))):
            v = num(f)
            if v:
                out[os.path.basename(f).replace("_input", "")] = int(v)
    return out


def busy(dev):
    return num(os.path.join(dev, "gpu_busy_percent"))


def main():
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    tag = sys.argv[2] if len(sys.argv) > 2 else "run"
    out_csv = os.path.expanduser(f"~/benchmarks/thermal-soak-{tag}.csv")

    devs, hwmons, caps = {}, {}, {}
    for c in CARDS:
        dev = f"/sys/class/drm/{c}/device"
        devs[c] = dev
        hwmons[c] = find_hwmon(dev)
        caps[c] = cap_w(hwmons[c])

    print(f"=== soak: {minutes:.0f} min @ {SAMPLE_S}s, tag={tag} ===")
    print(f"=== csv: {out_csv}")
    for c in CARDS:
        print(f"  {c} ({CARDS[c]}): hwmon={hwmons[c]}  power_cap={caps[c]} W"
              + (f"  sclk states={','.join(all_states(devs[c]))}" if False else ""))
    print(f"  sclk states V320: {','.join(all_states(devs['card1']))}")
    print(f"  sclk states 7700XT: {','.join(all_states(devs['card2']))}")
    print(f"  fans now: {fan_rpms()}")
    print()

    rows = []
    deadline = time.time() + minutes * 60
    try:
        while time.time() < deadline:
            t = datetime.now().strftime("%H:%M:%S")
            row = {"time": t, "cpu_c": cpu_temp()}
            for c in CARDS:
                hw, dev = hwmons[c], devs[c]
                row[f"{c}_w"] = power_w(hw)
                row[f"{c}_cap"] = caps[c]
                row[f"{c}_busy"] = busy(dev)
                row[f"{c}_edge"] = temp_c(hw, 1)
                row[f"{c}_junction"] = temp_c(hw, 2)
                row[f"{c}_hbm"] = temp_c(hw, 3)
                row[f"{c}_sclk"] = active_clock(dev, "sclk")
                row[f"{c}_mclk"] = active_clock(dev, "mclk")
            rows.append(row)
            v = rows[-1]
            print(f"  {t}  cpu {v['cpu_c']:.0f}C | "
                  f"V320 {v['card1_w'] or 0:5.0f}W/{v['card1_cap'] or 0:.0f}W "
                  f"busy {v['card1_busy'] or 0:3.0f}% {v['card1_sclk']:>9} "
                  f"edge {v['card1_edge']:.0f} jn {v['card1_junction']:.0f} hbm {v['card1_hbm']:.0f} | "
                  f"7700 {v['card2_w'] or 0:5.0f}W busy {v['card2_busy'] or 0:3.0f}% "
                  f"{v['card2_sclk']:>9} jn {v['card2_junction']:.0f}", flush=True)
            time.sleep(SAMPLE_S)
    except KeyboardInterrupt:
        print("\n  interrupted - summarising what we have")

    if not rows:
        print("no samples"); return

    fields = list(rows[0].keys())
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{r[k]:.2f}" if isinstance(r[k], float) else r[k]) for k in fields})

    def col(k):
        return [r[k] for r in rows if isinstance(r.get(k), (int, float))]

    print(f"\n=== summary ({len(rows)} samples, {(time.time() - (deadline - minutes*60))/60:.1f} min) ===")
    for c in CARDS:
        pw, cap = col(f"{c}_w"), col(f"{c}_cap")
        jc, ed, hb = col(f"{c}_junction"), col(f"{c}_edge"), col(f"{c}_hbm")
        bs = col(f"{c}_busy")
        clocks = [r[f"{c}_sclk"] for r in rows]
        if not pw:
            continue
        capv = statistics.mean(cap) if cap else 0
        near = [p for p in pw if capv and p >= capv * 0.95]
        print(f"\n  {c} ({CARDS[c]})")
        print(f"    power   mean {statistics.mean(pw):.1f} W   max {max(pw):.1f} W   cap {capv:.0f} W")
        pct = 100.0 * len(near) / len(pw)
        verdict = "BINDING" if pct > 70 else ("riding it often" if pct > 40 else "not binding")
        print(f"    at-cap  {len(near)}/{len(pw)} samples within 5% of cap ({pct:.0f}%) -> {verdict}")
        if jc:
            print(f"    temps   edge {min(ed):.0f}-{max(ed):.0f}C   junction {min(jc):.0f}-{max(jc):.0f}C   hbm {min(hb):.0f}-{max(hb):.0f}C")
            n = max(3, len(jc) // 10)
            drift = statistics.mean(jc[-n:]) - statistics.mean(jc[:n])
            print(f"    DRIFT   junction first-{n} mean {statistics.mean(jc[:n]):.1f}C -> "
                  f"last-{n} mean {statistics.mean(jc[-n:]):.1f}C  ({drift:+.1f}C)"
                  f"  -> {'STILL CLIMBING, do not close it up' if drift > 3 else 'plateaued'}")
        if bs:
            print(f"    busy    mean {statistics.mean(bs):.0f}%  (load validity check)")
        dist = {}
        for k in clocks:
            dist[k] = dist.get(k, 0) + 1
        top = ", ".join(f"{k}:{100*v/len(clocks):.0f}%" for k, v in sorted(dist.items(), key=lambda x: -x[1]))
        print(f"    sclk    {top}")
    print(f"\n  csv written: {out_csv}")


if __name__ == "__main__":
    main()
