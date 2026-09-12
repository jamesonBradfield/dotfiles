#!/bin/bash
# Is the MI25 power/clock-starved? Decisive test, no flashing.
# Run as root AFTER the benchmark queue is idle:  sudo bash /tmp/mi25-power-test.sh
# Measures: (1) stock DPM 'auto'   (2) forced 'high' (max clocks)  -> t/s + clocks + power
DEV=/sys/class/drm/card1/device
HW=$DEV/hwmon/hwmon1
BENCH=/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench
MODEL=/mnt/newvolume/models/rocmfp4/LFM2.5-8B-A1B-ROCMFP4_FAST.gguf   # MoE: fixed-cost bound
DENSE=/mnt/newvolume/models/rocmfp4/Qwen3.8-9B-heretic-uncensored-ROCMFP4_FAST.gguf  # dense: ALU bound

sample() {  # $1 = seconds
  local end=$(( $(date +%s) + $1 ))
  local maxp=0 maxt=0
  declare -A clk
  while [ $(date +%s) -lt $end ]; do
    p=$(cat $HW/power1_input 2>/dev/null); t=$(cat $HW/temp2_input 2>/dev/null)
    s=$(grep '\*' $DEV/pp_dpm_sclk 2>/dev/null | tr -d ' *' | cut -d: -f2)
    [ -n "$p" ] && [ "$p" -gt "$maxp" ] && maxp=$p
    [ -n "$t" ] && [ "$t" -gt "$maxt" ] && maxt=$t
    [ -n "$s" ] && clk[$s]=$(( ${clk[$s]:-0} + 1 ))
    sleep 1
  done
  echo "    sclk states seen: $(for k in "${!clk[@]}"; do echo "$k x${clk[$k]}"; done | sort | tr '\n' ' ')"
  echo "    peak power: $(( maxp / 1000000 ))W of cap $(( $(cat $HW/power1_cap) / 1000000 ))W   peak junction: $(( maxt / 1000 ))C"
}

run_one() { # $1=label $2=model
  pkill -x llama-server 2>/dev/null; pkill -x llama-bench 2>/dev/null; sleep 3
  echo "  [$1] benching $(basename $2)"
  ( sleep 12; sample 35 ) &
  SAMPLER=$!
  OUT=$(timeout 900 $BENCH -m "$2" -ngl 99 -p 512 -n 128 -r 2 -dev Vulkan1 2>&1 | grep -E 'tg128|pp512')
  wait $SAMPLER
  echo "$OUT" | sed 's/^/    /'
}

echo "=== 1) current DPM level: $(cat $DEV/power_dpm_force_performance_level)"
echo "=== MOE (fixed-cost bound) - stock auto"
run_one "auto"  "$MODEL"
echo
echo "=== MOE - forced high clocks"
echo high > $DEV/power_dpm_force_performance_level
run_one "high"  "$MODEL"
echo
echo "=== DENSE (dequant-ALU bound) - forced high clocks"
run_one "high-dense" "$DENSE"
echo
echo "=== DENSE - back to auto"
echo auto > $DEV/power_dpm_force_performance_level
run_one "auto-dense" "$DENSE"
echo
echo "=== restoring DPM level: auto (current: $(cat $DEV/power_dpm_force_performance_level))"
echo
echo "READ IT LIKE THIS:"
echo "  t/s up under 'high' + power at/near 110W  -> clock/power-starved; VBIOS flash will help"
echo "  t/s flat under 'high' + power well under 110W -> NOT starved; flash buys nothing for decode"
