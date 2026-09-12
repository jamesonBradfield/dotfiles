#!/bin/bash
# MI25 HBM2 (MCLK) overclock - runtime, reversible, no flash.
#   sudo bash ~/benchmarks/mi25-mclk-oc.sh [MHz] [vdd_ind]      defaults: 1000 MHz, vdd 6
# 945 MHz is stock (1.89 Gbps HBM2); Vega 20 shipped 1000 MHz, so that is the conservative step.
set -e
W=${1:-1000}; V=${2:-6}
echo "=== MI25 MCLK -> ${W} MHz (vddInd ${V}); stock states: 167/500/800/945"
python3 /home/jamesontb/benchmarks/mi25-mclk-oc.py "$W" "$V"
echo
echo "=== live clocks now:"; cat /sys/class/drm/card1/device/pp_dpm_mclk
echo "=== baseline references at 945 MHz (MI25, fork engine):"
echo "    Q8 dense 9B (bandwidth-bound)      25.4 t/s   <- watch this one scale"
echo "    FP4 dense 9B (transaction-bound)   35.4 t/s   <- if this stays flat, kernel is the fix"
echo "    MoE 8B-A1B FP4_FAST (fixed-cost)  143.7 t/s"
echo
echo "Sample commands:"
echo "  B=/mnt/newvolume/AI/llama-rocmfpx/build-linux-vk/bin/llama-bench"
echo "  \$B -m /mnt/newvolume/models/Qwen3.5-9B-The-Defiant-Fable-Uncnr-Heretic-NEO-MAX-MTP-Q8_0.gguf \\"
echo "     -ngl 99 -p 512 -n 128 -r 3 -dev Vulkan1"
echo "  \$B -m /mnt/newvolume/models/rocmfp4/Qwopus3.5-9B-v3-ROCMFP4_FAST.gguf -ngl 99 -p 512 -n 128 -r 3 -dev Vulkan1"
echo
echo "Revert MCLK (keep 170W): sudo cp /home/jamesontb/benchmarks/pp_table-170w.bin /sys/class/drm/card1/device/pp_table"
echo "Full stock (110W/945):  sudo cp /mnt/newvolume/mi25-firmware/pp_table-stock.bin /sys/class/drm/card1/device/pp_table"
