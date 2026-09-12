#!/bin/bash
# Convenience wrapper: raise MI25 power limit at runtime.  sudo bash ~/benchmarks/mi25-ppt-limit.sh [watts]
# Default 170 W (the widely-used WX9100 value). Thermal limits are NOT modified.
set -e
W=${1:-170}
echo "=== asking for ${W} W on the MI25 (runtime pp_table patch, reversible)"
python3 /home/jamesontb/benchmarks/mi25-ppt-limit.py "$W"
echo
echo "=== current state"
for f in power1_cap power1_cap_max pp_dpm_sclk; do
  p=/sys/class/drm/card1/device/hwmon/hwmon1/$f; [ -f "$p" ] && echo "  $f: $(cat $p)"
done
echo "=== clocks while idle now:"; grep '\*' /sys/class/drm/card1/device/pp_dpm_sclk
echo
echo "=== NEXT: measure it. Suggested (card idle first):"
echo "    pkill -x llama-server"
echo "    /mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench -m /mnt/newvolume/models/rocmfp4/Qwopus3.5-9B-v3-ROCMFP4_FAST.gguf -ngl 99 -p 512 -n 128 -r 3 -dev Vulkan1"
echo "    (dense 9B baseline with 110 W was 35.4-35.6 t/s)"
echo "=== revert any time:  sudo cp /mnt/newvolume/mi25-firmware/pp_table-stock.bin /sys/class/drm/card1/device/pp_table"
