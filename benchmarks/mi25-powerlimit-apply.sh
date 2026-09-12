#!/bin/bash
# Apply the 170 W PowerPlay table to the MI25 at boot (runtime patch, no vBIOS flash).
# Addresses the card by PCI path so a card1/card2 renumber does not break it.
PCI=0000:06:00.0
TABLE=/home/jamesontb/benchmarks/pp_table-170w.bin
PP=/sys/bus/pci/devices/$PCI/pp_table

[ -r "$TABLE" ] || { echo "table missing: $TABLE"; exit 1; }
for i in $(seq 1 30); do
    if [ -w "$PP" ]; then
        before=$(cat /sys/bus/pci/devices/$PCI/hwmon/*/power1_cap 2>/dev/null | head -1)
        if cat "$TABLE" > "$PP"; then
            sleep 2
            after=$(cat /sys/bus/pci/devices/$PCI/hwmon/*/power1_cap 2>/dev/null | head -1)
            echo "MI25 power limit: $before -> $after"
            exit 0
        fi
    fi
    sleep 2
done
echo "gave up waiting for $PP (is amdgpu bound to the MI25?)"; exit 1
