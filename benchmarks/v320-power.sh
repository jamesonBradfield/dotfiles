#!/usr/bin/env bash
# v320-power.sh - temporary (runtime-only) power-limit change on the Radeon PRO V320.
#
# Nothing is written to the card's ROM. This edits the PowerPlay table the driver
# holds in memory. A reboot restores 110 W from the vBIOS, and `revert` does it live.
#
#   bash ~/benchmarks/v320-power.sh show          # read-only: limits + live state
#   bash ~/benchmarks/v320-power.sh backup        # copy pp_table binary + text dump
#   sudo -E env "PATH=$PATH" bash ~/benchmarks/v320-power.sh set 170
#   bash ~/benchmarks/v320-power.sh verify        # did it take? power/clocks/temps
#   sudo -E env "PATH=$PATH" bash ~/benchmarks/v320-power.sh revert
#
# Thermal safety: TemperatureLimitTedge 85C, SoftwareShutdownTemp 91C, HotSpot 105C,
# HBM 95C, VrSoc 111C, VrMem 120C all stay in force - the card still protects itself.
# Confirmed measured headroom at 110 W under real load: edge 51-52C, junction 58-60C.
set -uo pipefail

UPP=/home/jamesontb/.local/bin/upp
PP=/sys/class/drm/card1/device/pp_table
HWM=/sys/class/drm/card1/device/hwmon/hwmon1
BK=/home/jamesontb/benchmarks/gpu-backups
KEYS=(PowerTuneTable/SocketPowerLimit PowerTuneTable/BatteryPowerLimit PowerTuneTable/SmallPowerLimit)
MAXW=240   # refuse anything above this without --force

[ -x "$UPP" ] || { echo "upp not found at $UPP (install: uv tool install ~/.local/src/upp)"; exit 1; }
[ -r "$PP" ] || { echo "cannot read $PP"; exit 1; }

w() { awk '{printf "%.0f W", $1/1000000}'; }
sclk() { grep -o '[0-9]*Mhz \*' /sys/class/drm/card1/device/pp_dpm_sclk 2>/dev/null | tr -d '* '; }
state() {
  printf "   power now : %s   busy %s%%   sclk %s\n" \
    "$(cat $HWM/power1_input 2>/dev/null | w)" "$(cat /sys/class/drm/card1/device/gpu_busy_percent 2>/dev/null)" "$(sclk)"
  printf "   edge %sC  junction %sC  hbm %sC    fan7 %s RPM\n" \
    "$(awk '{printf "%.0f",$1/1000}' $HWM/temp1_input)" "$(awk '{printf "%.0f",$1/1000}' $HWM/temp2_input)" \
    "$(awk '{printf "%.0f",$1/1000}' $HWM/temp3_input)" \
    "$(for h in /sys/class/hwmon/hwmon*; do [ "$(cat $h/name 2>/dev/null)" = nct6798 ] && cat $h/fan7_input 2>/dev/null; done)"
}

case "${1:-show}" in
  show)
    echo "=== pp_table limits (as the driver holds them) ==="
    for k in "${KEYS[@]}" PowerTuneTable/TdcLimit PowerTuneTable/TemperatureLimitTedge \
             PowerTuneTable/TemperatureLimitHotSpot PowerTuneTable/TemperatureLimitHBM \
             PowerTuneTable/SoftwareShutdownTemp; do
      printf "   %-42s %s\n" "$k" "$($UPP -p $PP get $k 2>/dev/null)"
    done
    echo "=== hwmon view (derived from the table) ==="
    printf "   power1_cap %s   cap_max %s   cap_default %s\n" \
      "$(cat $HWM/power1_cap | w)" "$(cat $HWM/power1_cap_max | w)" "$(cat $HWM/power1_cap_default | w)"
    state
    ;;
  backup)
    mkdir -p "$BK"
    S="$BK/pp_table-v320-$(date +%Y%m%d-%H%M%S).bin"
    cp "$PP" "$S" && echo "   binary  -> $S"
    $UPP -p "$PP" dump > "$BK/v320-pp-dump-$(date +%Y%m%d-%H%M%S).txt" && \
      echo "   text    -> $BK/v320-pp-dump-$(date +%Y%m%d-%H%M%S).txt"
    ;;
  set)
    NEW="${2:-}"; FORCE="${3:-}"
    [[ "$NEW" =~ ^[0-9]+$ ]] || { echo "usage: set <watts>   e.g. set 170"; exit 2; }
    if [ "$NEW" -gt "$MAXW" ] && [ "$FORCE" != "--force" ]; then
      echo "refusing ${NEW}W (> $MAXW). Add --force if you really mean it."; exit 2
    fi
    [ "$(id -u)" = 0 ] || { echo "needs root:  sudo -E env \"PATH=\$PATH\" bash \$0 set $NEW"; exit 2; }
    echo "=== before ==="; for k in "${KEYS[@]}"; do printf "   %-42s %s\n" "$k" "$($UPP -p $PP get $k)"; done
    $UPP -p "$PP" set --write \
      PowerTuneTable/SocketPowerLimit="$NEW" \
      PowerTuneTable/BatteryPowerLimit="$NEW" \
      PowerTuneTable/SmallPowerLimit="$NEW"
    echo "=== after ==="; for k in "${KEYS[@]}"; do printf "   %-42s %s\n" "$k" "$($UPP -p $PP get $k)"; done
    echo "   hwmon cap_max now: $(cat $HWM/power1_cap_max | w)"
    echo "   (if cap_max still says 110 W the driver did not re-read the table - tell me)"
    ;;
  verify)
    printf "=== verify ===\n"
    printf "   hwmon cap %s  cap_max %s  (was 110 / 110)\n" "$(cat $HWM/power1_cap | w)" "$(cat $HWM/power1_cap_max | w)"
    state
    ;;
  revert)
    [ "$(id -u)" = 0 ] || { echo "needs root: sudo -E env \"PATH=\$PATH\" bash \$0 revert"; exit 2; }
    $UPP -p "$PP" set --write \
      PowerTuneTable/SocketPowerLimit=110 \
      PowerTuneTable/BatteryPowerLimit=110 \
      PowerTuneTable/SmallPowerLimit=110
    printf "   reverted; hwmon cap_max now %s   (or just reboot - the vBIOS restores it)\n" "$(cat $HWM/power1_cap_max | w)"
    ;;
  soak)
    MIN="${2:-30}"; TAG="${3:-v320-power}"
    python3 /home/jamesontb/benchmarks/thermal-soak.py "$MIN" "$TAG"
    ;;
  *) echo "usage: $0 {show|backup|set <W>|verify|revert|soak [min] [tag]}"; exit 2 ;;
esac
