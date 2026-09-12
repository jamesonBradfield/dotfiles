#!/bin/bash
# Apply RX 7700 XT (Navi32) firmware fan curve. RDNA3 has NO real-time pwm
# control; the curve is programmed into PMFW which drives the fan itself.
# Curve is VOLATILE - PMFW resets to the vBIOS curve at every boot, hence
# the systemd oneshot (Type=oneshot, Restart=on-failure, RestartSec=5).
#
# Temps are JUNCTION/hotspot (zero-RPM stop temp is 50C, so fans stay off
# below ~50C junction regardless of anchor 0).
# Anchors: idx tempC fan% (range 25-100C, 15-100%; 5 points)
#   0: 40C/15%  1: 55C/25%  2: 65C/40%  3: 80C/70%  4: 95C/100%
#
# Card match: by PCI device ID 0x747e (Navi32), NOT bus address - the 7700
# XT's slot/bus can change (it moved 07:00.0 -> 08:00.0 -> 0a:00.0).
set -e

FC=""
for i in $(seq 1 20); do
  for c in /sys/class/drm/card[0-9]*; do
    [ -d "$c/device" ] || continue
    did=$(cat "$c/device/device" 2>/dev/null || true)
    if [ "$did" = "0x747e" ]; then
      f="$c/device/gpu_od/fan_ctrl/fan_curve"
      if [ -w "$f" ]; then FC="$f"; break 2; fi
    fi
  done
  sleep 3   # retry window for boot-order races
done

[ -n "$FC" ] || { echo "ERROR: no writable fan_curve for Navi32 (0x747e) after 60s"; exit 1; }

echo "0 40 15" > "$FC"
echo "1 55 25" > "$FC"
echo "2 65 40" > "$FC"
echo "3 80 70" > "$FC"
echo "4 95 100" > "$FC"
echo "c" > "$FC"   # commit; implicitly switches PMFW to manual-curve mode

echo "Applied. Active curve:"
cat "$FC"
echo
echo "Revert to stock vBIOS auto curve anytime:  echo r > $FC"
