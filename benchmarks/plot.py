#!/usr/bin/env python3
"""Parse llama-bench JSON results into CSV + SVG chart. Stdlib only."""
import json, glob, os, csv, sys
from statistics import mean

OUT = os.path.expanduser("~/benchmarks")
raw = []  # (label, dev, test, avg_ts, size_gb, params_b)

for jf in sorted(glob.glob(os.path.join(OUT, "*.json"))):
    label_dev = os.path.basename(jf)[:-5]
    label, _, dev = label_dev.rpartition(".")
    try:
        data = json.load(open(jf))
    except Exception:
        continue
    for obj in data:
        if obj.get("n_gen", 0) == 0 and obj.get("n_prompt", 0) == 0:
            continue
        t = "pp" if obj.get("n_gen", 0) == 0 else "tg"
        raw.append((label, dev, t, obj.get("avg_ts", 0),
                    round(obj.get("model_size", 0) / 1e9, 2),
                    round(obj.get("model_n_params", 0) / 1e9, 1)))

if not raw:
    print("no results yet")
    sys.exit(1)

rows = []
for (label, dev, t), grp in [(k, [r for r in raw if (r[0], r[1], r[2]) == k])
                             for k in sorted({(r[0], r[1], r[2]) for r in raw})]:
    rows.append({"label": label, "dev": dev, "test": t,
                 "tps": round(mean(r[3] for r in grp), 2),
                 "size_gb": grp[0][4], "params_b": grp[0][5],
                 "reps": len(grp)})

csv_path = os.path.join(OUT, "results.csv")
with open(csv_path, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["label", "dev", "test", "tps", "size_gb", "params_b", "reps"])
    w.writeheader()
    for r in rows:
        w.writerow(r)

for r in rows:
    if r["test"] == "tg":
        print(f"{r['label']:14s} {r['dev']:5s} tg {r['tps']:8.2f} tok/s  ({r['size_gb']:.1f}GB, {r['params_b']}B, {r['reps']} rep)")
if not any(r["test"] == "tg" for r in rows):
    for r in rows:
        print(r)
    sys.exit(0)

# --- SVG: decode t/s vs model size, colored by config
tg = [r for r in rows if r["test"] == "tg"]
W, H = 1100, 640
L, R, T, B = 90, 20, 30, 60
maxx = max(r["size_gb"] for r in tg) * 1.15
maxy = max(r["tps"] for r in tg) * 1.15

def X(v): return L + (v / maxx) * (W - L - R)
def Y(v): return H - B - (v / maxy) * (H - T - B)

colors = {"V0": "#e63946", "V1": "#457b9d", "BOTH": "#2a9d8f"}
parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}">',
         f'<rect width="{W}" height="{H}" fill="#111418"/>']
for i in range(0, int(maxx) + 1, max(1, int(maxx // 8))):
    parts.append(f'<line x1="{X(i)}" y1="{H-B}" x2="{X(i)}" y2="{T}" stroke="#2a2f36"/>'
                 f'<text x="{X(i)}" y="{H-B+18}" fill="#8b949e" font-size="11" text-anchor="middle">{i}</text>')
for i in range(0, int(maxy) + 1, max(1, int(maxy // 8))):
    parts.append(f'<line x1="{L}" y1="{Y(i)}" x2="{W-R}" y2="{Y(i)}" stroke="#2a2f36"/>'
                 f'<text x="{L-8}" y="{Y(i)+4}" fill="#8b949e" font-size="11" text-anchor="end">{i}</text>')
parts.append(f'<text x="{L+(W-L-R)/2}" y="{H-14}" fill="#c9d1d9" font-size="13" text-anchor="middle">quantized size (GB)</text>')
parts.append(f'<text x="24" y="{T+(H-T-B)/2}" fill="#c9d1d9" font-size="13" transform="rotate(-90 24 {T+(H-T-B)/2})" text-anchor="middle">tokens/sec (decode)</text>')
for r in tg:
    cx, cy = X(r["size_gb"]), Y(r["tps"])
    c = colors.get(r["dev"], "#ccc")
    parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="7" fill="{c}" opacity="0.9">'
                 f'<title>{r["label"]} [{r["dev"]}] {r["tps"]} t/s ({r["size_gb"]}GB)</title></circle>')
    if r["dev"] == "BOTH" or r["tps"] > 20 or r["size_gb"] > 14:
        parts.append(f'<text x="{cx+9:.1f}" y="{cy-6:.1f}" fill="#c9d1d9" font-size="10">{r["label"]}</text>')
lx = L + 10
for dev, c in colors.items():
    parts.append(f'<circle cx="{lx}" cy="22" r="6" fill="{c}"/><text x="{lx+12}" y="26" fill="#c9d1d9" font-size="12">{dev}</text>')
    lx += 130
parts.append('</svg>')
svg_path = os.path.join(OUT, "chart.svg")
open(svg_path, "w").write("\n".join(parts))
print(f"\nCSV: {csv_path}\nSVG: {svg_path}")
