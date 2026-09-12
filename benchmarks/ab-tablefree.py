#!/usr/bin/env python3
"""A/B: table Codebook10 (build-linux-vk) vs table-free arithmetic (build-arith-vk).
Interleaves variants per (file,device) to control drift. Also checks greedy output parity."""
import csv, json, os, subprocess, time, urllib.request

A = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
B = "/mnt/newvolume/AI/llama-rocmfpx/build-arith-vk/bin/llama-bench"
SRV = {"A": "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server",
       "B": "/mnt/newvolume/AI/llama-rocmfpx/build-arith-vk/bin/llama-server"}
D = "/mnt/newvolume/models/rocmfp4"
OUT = "/home/jamesontb/benchmarks/ab-tablefree.csv"

FILES = ["LFM2.5-8B-A1B-Q2_0_ROCMFPX.gguf", "LFM2.5-8B-A1B-Q3_0_ROCMFPX.gguf",
         "LFM2.5-8B-A1B-Q6_0_ROCMFPX.gguf", "LFM2.5-8B-A1B-ROCMFP4_FAST.gguf",
         "Qwen3.8-9B-heretic-uncensored-ROCMFP4_FAST.gguf"]
DEVS = [("Vulkan1", "MI25"), ("Vulkan0", "7700XT")]

new = not os.path.exists(OUT)
fh = open(OUT, "a", newline=""); w = csv.writer(fh)
if new: w.writerow(["file", "device", "variant", "pp512", "tg128"]); fh.flush()

for f in FILES:
    path = os.path.join(D, f)
    if not os.path.exists(path): continue
    for dev, label in DEVS:
        for var, bench in (("A", A), ("B", B)):
            try:
                p = subprocess.run([bench, "-m", path, "-ngl", "99", "-p", "512", "-n", "128",
                                    "-r", "3", "-dev", dev, "-o", "json"],
                                   capture_output=True, text=True, timeout=1200)
                pp = tg = ""
                for t in json.loads(p.stdout):
                    if t.get("n_prompt") == 512: pp = round(t.get("avg_ts", 0), 2)
                    if t.get("n_gen") == 128:    tg = round(t.get("avg_ts", 0), 2)
                w.writerow([f, label, var, pp, tg]); fh.flush()
                print(f"{label:6s} {var}  {f[:44]:44s} tg={tg} pp={pp}", flush=True)
            except Exception as e:
                w.writerow([f, label, var, "", f"ERR {str(e)[:60]}"]); fh.flush()
                print(f"{label:6s} {var}  {f[:44]:44s} ERROR {e}", flush=True)
                subprocess.run(["pkill", "-x", "llama-bench"])
fh.close()

# --- correctness: greedy output parity between variants on the Q6 file ---
print("\n=== greedy parity check (Q6 file, same seed/prompt) ===", flush=True)
model = os.path.join(D, "LFM2.5-8B-A1B-Q6_0_ROCMFPX.gguf")
prompts = {"messages": [{"role": "user", "content": "List three reasons to use Rust for systems programming."}],
           "max_tokens": 64, "temperature": 0.0, "seed": 1234}
outs = {}
for var in ("A", "B"):
    srv = subprocess.Popen([SRV[var], "--port", "8095", "-m", model, "-ngl", "99", "-c", "2048",
                            "--parallel", "1", "--no-webui", "-fa", "on", "-dev", "Vulkan0"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen("http://127.0.0.1:8095/health", timeout=2); break
            except Exception: time.sleep(3)
        req = urllib.request.Request("http://127.0.0.1:8095/v1/chat/completions",
                                     data=json.dumps(prompts).encode(),
                                     headers={"Content-Type": "application/json"})
        outs[var] = json.load(urllib.request.urlopen(req, timeout=300))["choices"][0]["message"]["content"]
    finally:
        srv.terminate(); srv.wait(timeout=30); time.sleep(3)

same = outs.get("A") == outs.get("B")
print("A:", repr(outs.get("A", "")[:150]))
print("B:", repr(outs.get("B", "")[:150]))
print("IDENTICAL:", same)
print("ALL DONE")
