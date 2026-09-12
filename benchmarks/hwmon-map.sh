#!/usr/bin/env bash
# hwmon-map.sh - which hwmonN belongs to which GPU, and which sensor each fan follows.
#
# hwmon indices are assigned by probe order and DO move between boots, so any config that
# names a device as "hwmon1" can silently point at the other card after a reboot. This prints
# the current truth (DRM card -> PCI address -> hwmon index) plus the CoolerControl channel
# assignments, so a curve can be checked against the card it is supposed to be cooling.
#
#   bash ~/benchmarks/hwmon-map.sh
set -uo pipefail

echo "=== card -> hwmon mapping (as of $(date '+%F %T'), boot $(uptime -s)) ==="
echo "  hwmon indices are assigned by probe order and MOVE BETWEEN BOOTS, so any config"
echo "  naming a bare 'hwmonN' can silently point at the other card. This is the truth now:"
printf "  %-6s %-10s %-14s %-22s %s\n" card pci hwmon vbios "temps edge/junction/mem"
for c in /sys/class/drm/card[0-9]*; do
  d="$c/device"; [ -d "$d" ] || continue
  pci=$(basename "$(readlink -f $d)")
  h=$(ls -d $d/hwmon/hwmon* 2>/dev/null | head -1)
  [ -n "$h" ] || continue
  printf "  %-6s %-10s %-14s %-22s %s/%s/%s C\n" \
    "$(basename $c)" "$pci" "$(basename $h)" "$(cat $d/vbios_version 2>/dev/null)" \
    "$(awk '{printf "%.0f",$1/1000}' $h/temp1_input 2>/dev/null)" \
    "$(awk '{printf "%.0f",$1/1000}' $h/temp2_input 2>/dev/null)" \
    "$(awk '{printf "%.0f",$1/1000}' $h/temp3_input 2>/dev/null)"
done
echo
echo "  non-GPU sensors (for fan-curve references):"
for h in /sys/class/hwmon/hwmon*; do
  n=$(cat $h/name 2>/dev/null)
  case "$n" in nct6798|k10temp|zenpower) printf "    %-8s %s\n" "$(basename $h)" "$n";; esac
done

echo
echo "=== per-GPU temps as each card reports them ==="
for c in /sys/class/drm/card[0-9]*; do
  d="$c/device"; [ -d "$d" ] || continue
  h=$(ls -d $d/hwmon/hwmon* 2>/dev/null | head -1)
  [ -n "$h" ] || continue
  printf "  %-6s %-28s edge %sC  junction %sC  mem %sC   pwm %s (enable %s)  fan %s RPM\n" \
    "$(basename $c)" "$(cat $d/vbios_version 2>/dev/null)" \
    "$(awk '{printf "%.0f",$1/1000}' $h/temp1_input 2>/dev/null)" \
    "$(awk '{printf "%.0f",$1/1000}' $h/temp2_input 2>/dev/null)" \
    "$(awk '{printf "%.0f",$1/1000}' $h/temp3_input 2>/dev/null)" \
    "$(cat $h/pwm1 2>/dev/null)" "$(cat $h/pwm1_enable 2>/dev/null)" "$(cat $h/fan1_input 2>/dev/null)"
done

echo
echo "=== which sensor do the fan curves follow? ==="
if [ -f /etc/fancontrol ]; then
  echo "  /etc/fancontrol (service: $(systemctl is-active fancontrol 2>/dev/null)):"
  grep -E '^(FCTEMPS|FCFANS|MINTEMP|MAXTEMP|MINSTART|MINSTOP)' /etc/fancontrol 2>/dev/null | sed 's/^/    /'
else
  echo "  no /etc/fancontrol"
fi
echo "  CoolerControl (daemon: $(systemctl is-active coolercontrold 2>/dev/null)) channel sources:"
python3 - <<'EOF' 2>/dev/null
import json, glob, re
seen = set()
for p in sorted(glob.glob('/etc/coolercontrol/**/*.json', recursive=True)) + glob.glob('/etc/coolercontrol/*.json'):
    try:
        raw = open(p, errors='ignore').read()
    except Exception:
        continue
    for m in re.finditer(r'"channelDashboard"\s*:\s*\{[^}]*"channelName"\s*:\s*"([^"]+)"[^}]*\}', raw):
        n = m.group(1)
        if n not in seen:
            seen.add(n); print(f"    {n}")
    for m in re.finditer(r'"channel_source"\s*:\s*\{[^}]*?"device_uid"\s*:\s*"([0-9a-f]{8})[^"]*"[^}]*?"channel_name"\s*:\s*"([^"]+)"', raw):
        k = f"src {m.group(1)[:8]} -> {m.group(2)}"
        if k not in seen:
            seen.add(k); print(f"    {k}")
EOF
echo
echo "=== reminder: a fan curve must name the card doing the work ==="
echo "  7700XT (0000:0a:00.0) fans should follow ITS junction/mem, not the V320's."
echo "  V320 blower (fan7 on the nct6798) SHOULD follow the V320's junction - that mapping is correct by design."
