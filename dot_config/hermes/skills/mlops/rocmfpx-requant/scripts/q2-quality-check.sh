#!/bin/bash
# q2-quality-check.sh <model_path> <tag> - 3 diverse prompts, temp 0, chat_format 1
# Multi-prompt COHERENCE check (upgrade from test-quant-content.sh, which only flags
# blank/short output and MISSES repetition-collapse - real tokens, sane opening, then
# a degenerate loop). Run on the suspect quant AND on a quality-ref tier (e.g. FP4F),
# then read the raw outputs side by side. Proven 2026-08-11: Q2_K 2/3 coherent
# (clock-angle prompt collapsed into ~250 tokens of "*   *   *"), FP4F 3/3.
# NOTE: OUT must be a WINDOWS path (C:/AI/...) - Windows python cannot open /c/AI/... MSYS paths,
# and a bash VARIABLE holding the MSYS form fails identically when substituted into python.
export MSYS_NO_PATHCONV=1
export HIP_PATH="/c/Program Files/AMD/ROCm/7.1" ROCM_PATH="/c/Program Files/AMD/ROCm/7.1"
export PATH="/c/Program Files/AMD/ROCm/7.1/bin:$PATH"
BINDIR=/c/AI/llama-rocmfpx/build-rdna3/bin
MF="$1"; TAG="$2"
PORT=9086
OUT="C:/AI/q2check-$TAG"   # Windows form on purpose (python reads from it)
mkdir -p "$OUT"

killservers() {
  powershell -NoProfile -Command "Stop-Process -Name llama-server -Force -ErrorAction SilentlyContinue" >/dev/null 2>&1
  local i pid owner
  for i in $(seq 1 15); do
    owner=$(powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort $PORT -State Listen -ErrorAction SilentlyContinue | ForEach-Object { \$_.OwningProcess }" 2>/dev/null | tr -d '\r')
    [ -z "$owner" ] && break
    for pid in $owner; do
      taskkill /F /T /PID "$pid" >/dev/null 2>&1
      powershell -NoProfile -Command "Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue" >/dev/null 2>&1
    done
    sleep 1
  done
  sleep 1
}

killservers
echo "== [$TAG] starting server: $(basename "$MF") =="
(cd "$BINDIR" && ./llama-server.exe -m "$MF" -c 8192 -ngl 99 --n-cpu-moe 48 --flash-attn on -ctk q8_0 -ctv f16 --port $PORT --host 127.0.0.1 -np 1 > "/tmp/q2check-$TAG-server.log" 2>&1) &
local_srv=$!; disown "$local_srv"
ok=0
for i in $(seq 1 200); do
  curl -s -m 2 "http://127.0.0.1:$PORT/health" 2>/dev/null | grep -q ok && { ok=1; break; }
  kill -0 "$local_srv" 2>/dev/null || break
  sleep 2
done
if [ "$ok" != "1" ]; then
  echo "FAIL-start $TAG"; tail -5 "/tmp/q2check-$TAG-server.log" | cut -c1-160
  killservers; exit 1
fi
echo "health OK"

# build 3 payloads
/c/Users/mcraf/AppData/Local/Programs/Python/Python312/python.exe -c "
import json
prompts = {
 'reasoning': 'Plan a weekend trip to Yosemite National Park for two people on a \$500 budget. Include transportation, lodging, and must-see stops.',
 'coding': 'Write a Python function that parses a simple CSV string without using the csv module, handling quoted fields that contain commas. Include a usage example.',
 'logic': 'A clock shows 3:15. What is the angle between the hour hand and the minute hand? Explain your reasoning step by step.',
}
for name, p in prompts.items():
    wrapped = '<|im_start|>user\n' + p + '<|im_end|>\n<|im_start|>assistant\n'
    open('C:/AI/q2check-payload-' + name + '.json','w').write(json.dumps({'prompt': wrapped, 'n_predict': 300, 'temperature': 0, 'chat_format': 1}))
print('payloads written')
"

for name in reasoning coding logic; do
  curl -s -m 300 "http://127.0.0.1:$PORT/completion" -H "Content-Type: application/json" \
    -d "@C:/AI/q2check-payload-$name.json" -o "$OUT/raw-$name.json"
  echo "curl $name rc=$?"
done

/c/Users/mcraf/AppData/Local/Programs/Python/Python312/python.exe -c "
import json, os
OUT = r'$OUT'
for name in ['reasoning','coding','logic']:
    raw = os.path.join(OUT, 'raw-' + name + '.json')
    try:
        d = json.load(open(raw))
    except Exception as e:
        print(name, 'PARSE-FAIL', e); continue
    content = d.get('content','')
    t = d.get('timings',{})
    open(os.path.join(OUT, name + '.txt'),'w').write(content)
    print(name, 'tok:', t.get('predicted_n',0), 'tps:', round(t.get('predicted_per_second',0),1), 'chars:', len(content))
"
killservers
echo "== [$TAG] done =="
