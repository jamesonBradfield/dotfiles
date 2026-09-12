#!/usr/bin/env python3
"""KAT-Coder-V2.5-Dev-MTP (18G, 35B-class MoE, MTP) across MI25+7700XT.
Split tuning biased MI25-heavy (protects desktop's 1.3G on the 7700XT).
Configs: 3 split ratios w/o MTP, then best ratio with --spec-type draft-mtp."""
import json, os, subprocess, time, urllib.request, csv, re

SRV = "/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-server"
M = "/mnt/newvolume/models/rocmfp4/KAT-Coder-V2.5-Dev-MTP-ROCMFP4_FAST.gguf"
OUT = "/home/jamesontb/benchmarks/kat-dual.csv"
PROMPT = {"messages": [{"role": "user", "content": "Write a Rust function that reverses a linked list."}],
          "max_tokens": 128, "temperature": 0.2}
LOG = "/tmp/kat-server.log"

def kill_servers():
    subprocess.run(["pkill", "-x", "llama-server"]); time.sleep(3)

def run(ts, mtp, label):
    kill_servers()
    cmd = [SRV, "--port", "8097", "-m", M, "-ngl", "99", "-c", "8192", "--parallel", "1",
           "--no-webui", "-fa", "on", "-dev", "Vulkan0,Vulkan1", "-sm", "layer",
           "-ts", ts, "-ctk", "q8_0", "-ctv", "q8_0"]
    if mtp: cmd += ["--spec-type", "draft-mtp"]
    lp = subprocess.Popen(cmd, stdout=open(LOG, "w"), stderr=subprocess.STDOUT)
    tg = acc = None
    try:
        ok = False
        for _ in range(90):
            if "model loaded" in open(LOG, errors="ignore").read(): ok = True; break
            if lp.poll() is not None: break
            time.sleep(4)
        if not ok:
            tail = open(LOG, errors="ignore").read()[-300:].replace("\n", " ")
            print(f"{label:28s} ts={ts:6s} mtp={int(mtp)} LOAD FAILED: {tail[:180]}", flush=True)
            with open(OUT, "a", newline="") as fh: csv.writer(fh).writerow([label, ts, mtp, "", "", tail[:120]])
            return
        time.sleep(2)
        req = urllib.request.Request("http://127.0.0.1:8097/v1/chat/completions",
                                     data=json.dumps(PROMPT).encode(),
                                     headers={"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(req, timeout=600))
        tg = round(d["timings"]["predicted_per_second"], 2)
        time.sleep(1)
        lg = open(LOG, errors="ignore").read()
        m = re.findall(r"draft acceptance = ([\d.]+).*?mean len =\s*([\d.]+)", lg)
        acc = f"acc={m[-1][0]} len={m[-1][1]}" if m else "no-draft-stats"
        print(f"{label:28s} ts={ts:6s} mtp={int(mtp)}  tg={tg} t/s  {acc}", flush=True)
    except Exception as e:
        print(f"{label:28s} ts={ts:6s} mtp={int(mtp)}  ERROR {str(e)[:120]}", flush=True)
    finally:
        with open(OUT, "a", newline="") as fh:
            csv.writer(fh).writerow([label, ts, mtp, tg or "", acc or "", ""])
        lp.terminate(); time.sleep(2)
        if lp.poll() is None: lp.kill()
        time.sleep(3)

if not os.path.exists(OUT):
    with open(OUT, "w", newline="") as fh: csv.writer(fh).writerow(["config", "ts_7700xt_mi25", "mtp", "tg128", "draft", "err"])

for ts, lab in (("5,13", "MI25-heavy"), ("7,11", "moderate"), ("4,14", "max-MI25")):
    run(ts, False, lab)
run("7,11", True, "moderate+MTP")
print("ALL DONE")
