#!/usr/bin/env python3
"""Reproduce the fatal load failure of Qwen3.6-35B-A3B-MTP-Q2_0_ROCMFPX on both devices
and capture the REAL error text (campaign recorded only a JSON parse error)."""
import subprocess, time, os

BENCH = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
M = "/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-MTP-Q2_0_ROCMFPX.gguf"
print("file exists:", os.path.exists(M), os.path.getsize(M) if os.path.exists(M) else "", "bytes")
for dev, lab in (("Vulkan1", "MI25"), ("Vulkan0", "7700XT")):
    subprocess.run(["pkill", "-x", "llama-bench"]); time.sleep(2)
    p = subprocess.run([BENCH, "-m", M, "-ngl", "99", "-p", "32", "-n", "16", "-r", "1", "-dev", dev],
                       capture_output=True, text=True, timeout=600)
    out = (p.stdout or "") + (p.stderr or "")
    lines = [l for l in out.splitlines() if l.strip()]
    print(f"\n--- {lab} ({dev}) rc={p.returncode}")
    for l in lines[:14]:
        print("   ", l[:170])
    print("    ... tail:")
    for l in lines[-6:]:
        print("   ", l[:170])
