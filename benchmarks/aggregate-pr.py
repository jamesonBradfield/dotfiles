#!/usr/bin/env python3
"""Aggregate all benchmark CSVs into a markdown table for the upstream PR README."""
import csv, os, glob

B = "/home/jamesontb/benchmarks"
rows = {}   # (model, fmt) -> {device: (tg, pp)}

def norm(name):
    n = name.replace(".gguf", "").strip()
    for suf in ("-ROCMFP4_FAST_COHERENT", "-ROCMFP4_FAST_EVEN", "-ROCMFP4_FAST", "-Q4_0_ROCMFP4_FAST_COHERENT",
                "-Q2_0_ROCMFPX_IMATRIX", "_ROCMFPX", "-Q2_0_ROCMFPX", "-Q3_0_ROCMFPX", "-Q6_0_ROCMFPX",
                "-Q8_0_ROCMFPX", "_ROCMFP4_FAST", "-Q2_K", "-Q4_K_M"):
        if n.endswith(suf):
            return n[:-len(suf)].strip("-"), suf.strip("-_")
    return n, "stock"

# primary campaign matrix
p = f"{B}/fpx-matrix.csv"
if os.path.exists(p):
    for r in csv.DictReader(open(p)):
        if not r.get("tg128") or r["tg128"].startswith("ERR"): continue
        key = norm(r["file"])
        d = "MI25" if r["device"] == "Vulkan1" else "7700XT"
        rows.setdefault(key, {})[d] = (r["tg128"], r.get("pp512", ""))
        rows[key]["_size"] = r.get("size_gib", "")

print("| model | size GB | format | MI25 t/s | 7700XT t/s |")
print("|---|---|---|---|---|")
for (model, fmt), d in sorted(rows.items()):
    m = d.get("MI25", ("-",))[0]; w = d.get("7700XT", ("-",))[0]
    print(f"| {model} | {d.get('_size','')} | {fmt} | {m} | {w} |")

print("\n### supplementary runs\n")
print("| run | config | result |")
print("|---|---|---|")
extras = [
    ("ab-tablefree.csv", "table-free arithmetic decode A/B", "REGRESSION: FP4_FAST -45% MI25 / -15% 7700XT; ROCMFPX control 0-4%"),
    ("salvage-formats.csv", "dense 9B format salvage (fork/stock identical)", "Q4_0 34.1 | Q8_0 25.4 | Q5_0 23.9 t/s @MI25 - wall is format-independent"),
    ("vk-knobs.csv", "Vulkan submission knobs", "DISABLE_ASYNC 0%, ALLOW_GRAPHICS_QUEUE -4.4% -> baseline optimal"),
    ("kat-dual.csv", "35B-class MoE dual-GPU splits", "ts4,14 56.1 | 5,13 52.0 | 7,11 47.1 | 7,11+MTP(nmax16) 26.2"),
    ("kat-mtp-nmax.csv", "MTP draft depth (ts 4,14)", "no-MTP 56.3 | nmax3 66.3 | nmax5 65.1 | nmax8 58.5"),
    ("dense-mtp.csv", "dense 9B + MTP on MI25", "pending"),
]
for f, desc, res in extras:
    print(f"| {desc} | `{f}` | {res} |")
