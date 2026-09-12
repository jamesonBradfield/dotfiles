#!/bin/bash
# Identify which physical fan each pwmN drives on the nct6798.
# Runs each fan to 100% for 4 seconds in sequence. WATCH/LISTEN for the
# fan you care about and note which pwmN step spun it.
# Leaves fans in manual mode at 0 - install the fancontrol config right
# after (fans are OFF until then, CPU fan included).
# Usage: sudo bash map-fans.sh

set -u
H=""
for d in /sys/class/hwmon/hwmon*; do
    [ "$(cat "$d/name" 2>/dev/null)" = "nct6798" ] && H="$d" && break
done
if [ -z "$H" ]; then
    echo "nct6798 not loaded yet -- run:  sudo modprobe nct6775 force=1"
    exit 1
fi
echo "chip: $H"
echo "--- sweep starts; watch the fans ---"
for n in 1 2 3 4 5 6 7; do
    p="$H/pwm$n"
    [ -e "$p" ] || continue
    echo 1 > "$H/pwm${n}_enable" 2>/dev/null   # manual mode
    echo ">>> pwm$n = 255 -- WHO IS SPINNING?"; echo 255 > "$p" 2>/dev/null; sleep 4
    echo "    fan${n}_input = $(cat "$H/fan${n}_input" 2>/dev/null) RPM"
    echo ">>> pwm$n = 0"; echo 0 > "$p" 2>/dev/null; sleep 4
done
echo "--- done. Note which pwmN spun which fan. ---"
