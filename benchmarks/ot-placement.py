#!/usr/bin/env python3
"""Last structural lever: per-tensor placement (-ot). Give each card the work it is good at:
expert weights (large, sparsely gathered, bandwidth-ish) on the MI25's 16GB,
attention/dense (compute-heavy) on the 7700XT. KAT 18G needs both cards anyway.
Baseline reference: -sm layer -ts 4,14 + MTP n-max 3."""
import json, os, re, subprocess, time, urllib.request, csv

SRV = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server"
KAT = "/mnt/newvolume/models/rocmfp4/KAT-Coder-V2.5-Dev-MTP-ROCMFP4_FAST.gguf"
OUT = "/home/jamesontb/benchmarks/ot-placement.csv"
LOG = "/tmp/ot-test.log"
PROMPT = {"messages": [{"role": "user", "content": "Write a Rust function that reverses a linked list."}],
          "max_tokens": 128, "temperature": 0.2}
BASE = ["-dev", "Vulkan0,Vulkan1", "-sm", "layer", "-ts", "4,14", "-ctk", "q8_0", "-ctv", "q8_0",
        "--spec-type", "draft-mtp", "--spec-draft-n-max", "3"]

CASES = [
    ("A-baseline", []),
    ("B-exps-MI25", ["-ot", r"\.ffn_(up|down|gate)_exps\.weight=Vulkan1"]),
    ("D-attn-7700XT-exps-MI25", ["-ot", r"\.attn_[a-z_]+\.weight=Vulkan0",
                                 "-ot", r"\.ffn_(up|down|gate)_exps\.weight=Vulkan1"]),
]

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh: csv.writer(fh).writerow(["case", "tg", "draft", "note"])

for label, extra in CASES:
    subprocess.run(["pkill", "-x", "llama-server"]); time.sleep(3)
    cmd = [SRV, "--port", "8101", "-m", KAT, "-ngl", "99", "-c", "8192", "--parallel", "1",
           "--no-webui", "-fa", "on"] + BASE + extra
    lp = subprocess.Popen(cmd, stdout=open(LOG, "w"), stderr=subprocess.STDOUT)
    tg = acc = note = ""
    try:
        ok = False
        for _ in range(100):
            if "model loaded" in open(LOG, errors="ignore").read(): ok = True; break
            if lp.poll() is not None: break
            time.sleep(4)
        if not ok:
            tail = open(LOG, errors="ignore").read()[-400:].replace("\n", " ")
            note = "LOAD FAILED"
            print(f"{label:26s} LOAD FAILED: {tail[-200:]}", flush=True)
            with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, "", "", note])
            continue
        time.sleep(2)
        req = urllib.request.Request("http://127.0.0.1:8101/v1/chat/completions",
                                     data=json.dumps(PROMPT).encode(),
                                     headers={"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(req, timeout=900))
        tg = round(d["timings"]["predicted_per_second"], 2)
        time.sleep(1)
        t = d.get("timings", {})
        note = f"prompt={t.get('prompt_per_second', 0):.0f}t/s"
        m = re.findall(r"draft acceptance = ([\d.]+).*?mean acceptance length =\s*([\d.]+)", open(LOG, errors="ignore").read())
        acc = f"acc={m[-1][0]} len={m[-1][1]}" if m else "no-stats"
        print(f"{label:26s} tg={tg:>7} t/s  {acc}  ({note})", flush=True)
    except Exception as e:
        print(f"{label:26s} ERROR {str(e)[:130]}", flush=True)
    finally:
        with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, tg, acc, note])
        lp.terminate(); time.sleep(2)
        if lp.poll() is None: lp.kill()
        time.sleep(3)
print("ALL DONE")
