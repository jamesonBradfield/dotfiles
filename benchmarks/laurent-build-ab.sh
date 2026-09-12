#!/bin/bash
# Laurent-fork A/B on gfx900: build vulkan/qwen4exp-rocmfpx, then compare against our fork.
# Waits for lever-tests first so the small-delta measurements stay clean.
set -o pipefail
OURS=/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin
THEIRS=/mnt/newvolume/AI/llama-laurent/build-linux-vk/bin
OUT=/home/jamesontb/benchmarks/laurent-ab.csv
MOE=/mnt/newvolume/models/rocmfp4/LFM2.5-8B-A1B-ROCMFP4_FAST.gguf
DENSE=/mnt/newvolume/models/rocmfp4/Qwopus3.5-9B-v3-ROCMFP4_FAST.gguf
KAT=/mnt/newvolume/models/rocmfp4/KAT-Coder-V2.5-Dev-MTP-ROCMFP4_FAST.gguf

echo "=== waiting for lever-tests to finish (bracket-safe) ==="
while pgrep -f '[l]ever-tests.py' >/dev/null 2>&1; do sleep 20; done
echo "=== lever tests clear; building Laurent fork (Vulkan only) ==="
cd /mnt/newvolume/AI/llama-laurent || exit 1
cmake -B build-linux-vk -DGGML_VULKAN=ON -DGGML_HIP=OFF -DGGML_CUDA=OFF -DCMAKE_BUILD_TYPE=Release \
      -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF > /tmp/laurent-cmake.log 2>&1
cmake --build build-linux-vk -j 26 --target llama-bench llama-server > /tmp/laurent-build.log 2>&1
if [ ! -x "$THEIRS/llama-bench" ]; then
  echo "BUILD FAILED"; tail -20 /tmp/laurent-build.log; exit 1
fi
echo "=== build OK: $($THEIRS/llama-bench --version 2>&1 | head -1)"
echo "config,model,binary,tg128,pp512" > $OUT

bench() { # $1=binary $2=modelpath $3=label $4=model_name
  pkill -x llama-bench 2>/dev/null; sleep 2
  R=$(timeout 1200 $1 -m $2 -ngl 99 -p 512 -n 128 -r 3 -dev Vulkan1 -o json 2>/dev/null | python3 -c "
import json,sys
try:
    d=json.load(sys.stdin); pp=tg=''
    for t in d:
        if t.get('n_prompt')==512: pp=round(t.get('avg_ts',0),2)
        if t.get('n_gen')==128: tg=round(t.get('avg_ts',0),2)
    print(f'{tg},{pp}')
except Exception as e: print('ERR,ERR')
")
  echo "$3,$4,$5,$R" | tee -a $OUT
}

echo "=== A/B: MI25 solo (Vulkan1) ==="
for pair in "ours:$OURS" "laurent:$THEIRS"; do
  lbl=${pair%%:*}; dir=${pair#*:}
  bench $dir/llama-bench $MOE $lbl MoE-8B-A1B-FP4
  bench $dir/llama-bench $DENSE $lbl dense-9B-FP4
done

echo "=== A/B: KAT dual-GPU + MTP (speculation width is the whole point) ==="
run_srv() { # $1=binarydir $2=label $3=extra flags
  pkill -x llama-server 2>/dev/null; sleep 3
  $1/llama-server --port 8099 -m $KAT -ngl 99 -c 8192 --parallel 1 --no-webui -fa on \
     -dev Vulkan0,Vulkan1 -sm layer -ts 4,14 -ctk q8_0 -ctv q8_0 $3 > /tmp/laurent-srv.log 2>&1 &
  for i in $(seq 1 90); do grep -q 'model loaded' /tmp/laurent-srv.log 2>/dev/null && break; sleep 4; done
  sleep 2
  TG=$(curl -s -m 600 -X POST http://127.0.0.1:8099/v1/chat/completions -H 'Content-Type: application/json' \
       -d '{"messages":[{"role":"user","content":"Write a Rust function that reverses a linked list."}],"max_tokens":128,"temperature":0.2}' \
       | python3 -c "import json,sys; d=json.load(sys.stdin); print(round(d['timings']['predicted_per_second'],2))" 2>/dev/null || echo ERR)
  ACC=$(grep -oE 'draft acceptance = [0-9.]+.*mean acceptance length = *[0-9.]+' /tmp/laurent-srv.log | tail -1)
  echo "$2,KAT-dual,$3,$TG,acc=$ACC" | tee -a $OUT
  pkill -x llama-server; sleep 3
}

run_srv $OURS   "ours-nmax3"       "--spec-type draft-mtp --spec-draft-n-max 3"
run_srv $THEIRS "laurent-nmax3"    "--spec-type draft-mtp --spec-draft-n-max 3"
run_srv $THEIRS "laurent-nmax8"    "--spec-type draft-mtp --spec-draft-n-max 8"
run_srv $THEIRS "laurent-adaptive" "--spec-type draft-mtp --spec-draft-adaptive --spec-draft-n-min 3 --spec-draft-n-max 8"
echo "ALL DONE"
