#!/bin/bash
# Wait for the MI25 blower fix to be applied (fan7 -> profile 0d82ba6e = "Case GPU (Balanced)",
# sourced from e37728... = the MI25), then sample the fan so the fix can be judged immediately.
# Exits 0 when seen, 1 on timeout. No GPU load is started here — verification of the load
# behaviour happens after a human reads this.
CFG=/etc/coolercontrol/config.toml
WANT='0d82ba6e-8528-4b47-a099-f8845733635f'
echo "watching $CFG for fan7 -> $WANT (12h max)"
for i in $(seq 1 2160); do
  if grep -q "^fan7 = { profile_uid = \"$WANT\" }" "$CFG" 2>/dev/null; then
    echo "FIX DETECTED at $(date +%H:%M:%S)"
    sleep 12
    echo "--- blower samples (idle):"
    for j in $(seq 1 8); do
      printf "  %s  MI25 junction %3s C   pwm7=%3s/255   fan7=%5s RPM\n" \
        "$(date +%H:%M:%S)" \
        "$(awk '{printf "%.0f", $1/1000}' /sys/class/hwmon/hwmon1/temp2_input)" \
        "$(cat /sys/class/hwmon/hwmon3/pwm7 2>/dev/null)" \
        "$(cat /sys/class/hwmon/hwmon3/fan7_input 2>/dev/null)"
      sleep 8
    done
    echo "OK: fix present. Next: restart extractor + reprocess_failed, then watch the junction under load."
    exit 0
  fi
  sleep 20
done
echo "TIMEOUT: fix never applied within 12h"
exit 1
