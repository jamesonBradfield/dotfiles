#!/usr/bin/env python3
"""
One benchmark cell WITH power / clock / temperature telemetry.

    python3 bench-with-telemetry.py --card 1 --model /path/model.gguf --dev Vulkan1 \
        --tag baseline --flags "-p 6144 -n 128 -r 3 -ngl 99 -fa on"

Prints the llama-bench rows plus a load summary: power cap, power range, max temps, and
the sclk/mclk HISTOGRAM. That histogram is what separates a fast card from an unthrottled
one -- a card can be pinned at its cap with headroom, or stuck in a low governor state
(seen here: 775 MHz core / 167 MHz HBM while 100% busy), and t/s alone shows neither.

Read-only: changes nothing about the card's configuration.

Baked-in lessons:
  * sampling runs on its OWN TIMER (a thread), never off the bench's stdout -- llama-bench
    prints a handful of lines per run, so a stdout-driven sampler captures ~5 points.
  * Vega10 exposes power1_input and NOT power1_average; a power1_average-only loop
    prints nothing at all (silent, not zero).
  * always record clock states beside t/s: the same file/device/cap measured 459 vs 341
    t/s in two boot sessions purely from governor state.
"""
import argparse
import collections
import glob
import os
import re
import shlex
import statistics
import subprocess
import sys
import threading
import time


def rd(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return ""


def num(path, div=1.0):
    try:
        return float(rd(path).split()[0]) / div
    except Exception:
        return None


def find_bench(explicit=None):
    if explicit and os.access(explicit, os.X_OK):
        return explicit
    pats = ["/mnt/newvolume/AI/*/build*/bin/llama-bench",
            "/mnt/newvolume/AI/*/llama-bench",
            "/usr/local/bin/llama-bench", "/usr/bin/llama-bench"]
    for p in pats:
        hits = sorted(glob.glob(p))
        if hits and os.access(hits[-1], os.X_OK):
            return hits[-1]
    return None


def find_hwmon(card):
    dev = f"/sys/class/drm/card{card}/device"
    best = None
    for h in sorted(glob.glob(os.path.join(dev, "hwmon", "hwmon*"))):
        if rd(os.path.join(h, "power1_cap")):
            if rd(os.path.join(h, "name")) == "amdgpu":
                return h
            best = best or h
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", default="1", help="drm card index (this rig: 1=V320/MI25, 2=7700XT)")
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", default="run")
    ap.add_argument("--flags", default="-p 6144 -n 128 -r 3 -ngl 99 -fa on")
    ap.add_argument("--bench", default=None, help="explicit llama-bench path")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--outdir", default=os.path.expanduser("~/benchmarks"))
    a = ap.parse_args()

    bench = find_bench(a.bench)
    if not bench:
        sys.exit("no llama-bench found -- pass --bench <path>")
    dev = f"/sys/class/drm/card{a.card}/device"
    hw = find_hwmon(a.card)
    if not hw:
        sys.exit(f"no hwmon with power1_cap under {dev}")
    samples_path = os.path.join(a.outdir, f"telemetry-{a.tag}.samples")
    flags = shlex.split(a.flags)
    print(f"  bench : {bench}")
    print(f"  model : {os.path.basename(a.model)}")
    print(f"  card  : {a.card}  hwmon {hw}")
    print(f"  flags : {' '.join(flags)}")
    print(f"  uptime: {rd('/proc/uptime') or '?'}")

    def snap():
        def act(which):
            for ln in rd(os.path.join(dev, f"pp_dpm_{which}")).splitlines():
                if "*" in ln:
                    return ln.split("Mhz")[0].split()[-1]
            return "?"
        return {"cap": num(os.path.join(hw, "power1_cap"), 1e6),
                "pw": num(os.path.join(hw, "power1_input"), 1e6),
                "busy": rd(os.path.join(dev, "gpu_busy_percent")),
                "sclk": act("sclk"), "mclk": act("mclk"),
                "edge": num(os.path.join(hw, "temp1_input"), 1000.0),
                "jn": num(os.path.join(hw, "temp2_input"), 1000.0),
                "mem": num(os.path.join(hw, "temp3_input"), 1000.0)}

    samples, stop, t0 = [], threading.Event(), time.time()

    def sampler():
        while not stop.is_set():
            samples.append((time.time() - t0, snap()))
            stop.wait(a.interval)

    th = threading.Thread(target=sampler, daemon=True)
    th.start()
    p = subprocess.Popen([bench, "-m", a.model] + flags, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in p.stdout:
        line = line.rstrip()
        if re.search(r"(pp\d+|tg\d+|build:|error|failed)", line) and not line.startswith("ggml_vulkan"):
            print("  " + line)
    p.wait()
    time.sleep(2)
    stop.set()
    th.join(timeout=3)

    with open(samples_path, "w") as f:
        f.write("t cap_uW power_uW busy sclk mclk edge_uC jn_uC mem_uC\n")
        for t, s in samples:
            f.write(f"{t:.1f} {s['cap']} {s['pw']} {s['busy']} {s['sclk']} {s['mclk']} "
                    f"{(s['edge'] or 0)*1000:.0f} {(s['jn'] or 0)*1000:.0f} {(s['mem'] or 0)*1000:.0f}\n")

    loaded = [(t, s) for t, s in samples if s["busy"].isdigit() and int(s["busy"]) > 50]
    print(f"\n  telemetry: {len(samples)} samples, {len(loaded)} under load")
    if loaded:
        pw = [s["pw"] for _, s in loaded if s["pw"]]
        caps = [s["cap"] for _, s in loaded if s["cap"]]
        cap = statistics.mean(caps) if caps else 0
        if pw:
            over = [v for v in pw if cap and v > cap * 1.05]
            print(f"    cap {cap:.0f} W   power {min(pw):.0f}-{max(pw):.0f} W (mean {statistics.mean(pw):.0f} W)"
                  f"   over-cap samples: {len(over)}/{len(pw)}")
        for key, lim in (("edge", 85), ("jn", 105), ("mem", 95)):
            vals = [s[key] for _, s in loaded if s[key]]
            if vals:
                print(f"    {key:5s} max {max(vals):.0f} C   (limit ~{lim} C)")
        for which in ("sclk", "mclk"):
            c = collections.Counter(s[which] for _, s in loaded)
            print(f"    {which} histogram: " + ", ".join(f"{k}MHz:{v}" for k, v in c.most_common()))
    print(f"    samples: {samples_path}")


if __name__ == "__main__":
    main()
