#!/usr/bin/env python3
"""Correctness/quality sanity for the record-setting config on gfx900:
same prompt, MI25 vs 7700XT, plain /v1/completions (no chat template), greedy.
Reports the raw text + whether the two devices agree."""
import json, subprocess, time, urllib.request

SRV = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server"
M = "/mnt/newvolume/models/rocmfp4/LFM2.5-8B-A1B-ROCMFP4_FAST.gguf"
PROMPT = "The three most important properties of a hash table are"
BODY = {"prompt": PROMPT, "max_tokens": 64, "temperature": 0.0, "seed": 7}

def run(dev):
    p = subprocess.Popen([SRV, "--port", "8096", "-m", M, "-ngl", "99", "-c", "2048",
                          "--parallel", "1", "--no-webui", "-fa", "on", "-dev", dev],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(80):
            try:
                urllib.request.urlopen("http://127.0.0.1:8096/health", timeout=2); break
            except Exception: time.sleep(3)
        req = urllib.request.Request("http://127.0.0.1:8096/v1/completions",
                                     data=json.dumps(BODY).encode(),
                                     headers={"Content-Type": "application/json"})
        t = json.load(urllib.request.urlopen(req, timeout=300))
        return t["choices"][0]["text"], t.get("timings", {}).get("predicted_per_second")
    except Exception as e:
        return f"ERROR {e}", None
    finally:
        p.terminate(); p.wait(timeout=30); time.sleep(3)

a, ta = run("Vulkan1")
b, tb = run("Vulkan0")
print(f"MI25   ({ta and round(ta,1)} t/s): {a[:220]!r}")
print(f"7700XT ({tb and round(tb,1)} t/s): {b[:220]!r}")
print("DEVICES AGREE:", a.strip() == b.strip())
print("MI25 OUTPUT COHERENT:", bool(a.strip()) and a.strip().count(" ") > 8)
