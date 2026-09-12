#!/bin/bash
# Wait for the Qwen3-30B-A3B-Instruct-2507 downloads, then run each through the leg harness.
# Q4_K_M (~18.6GB) -> dual-GPU;  UD-IQ2_XXS (~9.6GB) -> fits 7700XT solo (fastest config).
DL=/home/jamesontb/Downloads
RES=/home/jamesontb/benchmarks
wait_idle() {
  # wait until no other leg harness is running
  while pgrep -f 'lr-leg.sh' >/dev/null 2>&1; do sleep 30; done
}
wait_file() {
  local f="$1" minsz="$2" maxmin="$3"
  local waited=0
  while [ $waited -lt $(( maxmin * 60 )) ]; do
    if [ -f "$f" ]; then
      local sz=$(stat -c%s "$f" 2>/dev/null || echo 0)
      if [ "$sz" -ge "$minsz" ]; then echo "$f ready ($(( sz/1000000000 ))GB)"; return 0; fi
    fi
    sleep 30; waited=$(( waited + 30 ))
  done
  echo "$f TIMED OUT waiting"; return 1
}

Q4=$DL/Qwen3-30B-A3B-Instruct-2507-Q4_K_M.gguf
IQ2=$DL/Qwen3-30B-A3B-Instruct-2507-UD-IQ2_XXS.gguf

if wait_file "$Q4" 17000000000 180; then
  wait_idle
  nohup setsid bash $RES/lr-leg.sh qwen30b25-q4km Qwen3-30B-A3B-Instruct-2507 "$Q4" \
    "-dev Vulkan0,Vulkan1 -sm layer -ctk q8_0 -ctv q8_0" 60 > $RES/leg-qwen30b-q4km-run.log 2>&1
  tail -12 $RES/leg-qwen30b-q4km-run.log
fi

if wait_file "$IQ2" 9000000000 180; then
  wait_idle
  nohup setsid bash $RES/lr-leg.sh qwen30b25-iq2xxs Qwen3-30B-A3B-Instruct-2507 "$IQ2" \
    "-dev Vulkan0 -ctk q8_0 -ctv q8_0" 60 > $RES/leg-qwen30b-iq2-run.log 2>&1
  tail -12 $RES/leg-qwen30b-iq2-run.log
fi
echo "WATCHER DONE"
