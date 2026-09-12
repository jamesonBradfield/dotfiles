#!/usr/bin/env bash
# v320-clocks.sh - steer the V320's GPU clock governor using the DOCUMENTED amdgpu interfaces.
#
#   bash ~/benchmarks/v320-clocks.sh status
#   sudo bash ~/benchmarks/v320-clocks.sh peak         # profile_peak: all clocks maxed, gating off
#   sudo bash ~/benchmarks/v320-clocks.sh high         # force highest power state
#   sudo bash ~/benchmarks/v320-clocks.sh manual       # required before profile/levels writes
#   sudo bash ~/benchmarks/v320-clocks.sh profile 5    # 5 = COMPUTE (sets manual automatically)
#   sudo bash ~/benchmarks/v320-clocks.sh levels       # show what levels exist per domain
#   sudo bash ~/benchmarks/v320-clocks.sh levels mclk 3 socclk 5     # enable ONLY those levels
#   sudo bash ~/benchmarks/v320-clocks.sh auto         # back to driver auto
#
# Kernel docs (docs.kernel.org/gpu/amdgpu/thermal.html):
#   - power_dpm_force_performance_level accepts auto|low|high|manual|profile_standard|
#     profile_min_sclk|profile_min_mclk|profile_peak. profile_peak = "all clocks (mclk, sclk,
#     pcie) to the highest levels" and disables clock gating - the documented mode for
#     benchmarking where you do not want clock fluctuation to interfere with results.
#   - pp_power_profile_mode and pp_dpm_* level writes REQUIRE manual mode first.
#     Writing "5" into pp_power_profile_mode while in auto fails with EINVAL - that is the
#     Invalid argument we hit.
#   - pp_dpm_<dom> takes a LIST OF LEVELS TO ENABLE: `echo "4 5 6" > pp_dpm_sclk` enables
#     levels 4, 5 and 6. `echo "3" > pp_dpm_mclk` enables only the top mclk level (945MHz),
#     which makes the 167MHz stuck state impossible.
# Nothing here writes the pp_table, so no powerplay re-init is triggered. All of it reverts
# on reboot.
set -uo pipefail

DEV=/sys/class/drm/card1/device
HWM=$DEV/hwmon/hwmon1
need_root() { [ "$(id -u)" = 0 ] || { echo "  needs root: sudo bash $0 $*"; exit 2; }; }
lvl() { grep -o "[0-9]*Mhz \*" $DEV/pp_dpm_$1 2>/dev/null | tr -d '* '; }
show_dom() { printf "  %-8s active %-10s levels: %s\n" "$1" "$(lvl $1)" "$(grep -oE '^[0-9]+: *[0-9]+Mhz' $DEV/pp_dpm_$1 2>/dev/null | tr '\n' ' ')"; }

case "${1:-status}" in
  status)
    echo "  force level : $(cat $DEV/power_dpm_force_performance_level 2>/dev/null)"
    echo "  dpm state   : $(cat $DEV/power_dpm_state 2>/dev/null)"
    echo "  profile     : $(grep -oE '^ *[0-9]+ [A-Z_]+.*\*' $DEV/pp_power_profile_mode 2>/dev/null | head -1)"
    for d in sclk mclk socclk; do show_dom $d; done
    printf "  power       : %s W of %s W cap\n" \
      "$(awk '{printf "%.0f",$1/1000000}' $HWM/power1_input 2>/dev/null)" \
      "$(awk '{printf "%.0f",$1/1000000}' $HWM/power1_cap 2>/dev/null)"
    printf "  temps       : edge %sC junction %sC mem %sC   card fan %s RPM (pwm %s, enable %s)\n" \
      "$(awk '{printf "%.0f",$1/1000}' $HWM/temp1_input)" "$(awk '{printf "%.0f",$1/1000}' $HWM/temp2_input)" \
      "$(awk '{printf "%.0f",$1/1000}' $HWM/temp3_input)" "$(cat $HWM/fan1_input 2>/dev/null)" \
      "$(cat $HWM/pwm1 2>/dev/null)" "$(cat $HWM/pwm1_enable 2>/dev/null)"
    ;;
  auto|low|high|manual|profile_standard|profile_min_sclk|profile_min_mclk|profile_peak|peak)
    need_root "$@"
    MODE="$1"; [ "$MODE" = "peak" ] && MODE=profile_peak
    echo "$MODE" > $DEV/power_dpm_force_performance_level
    echo "  force level -> $(cat $DEV/power_dpm_force_performance_level)   (sclk now $(lvl sclk), mclk now $(lvl mclk))"
    ;;
  profile)
    need_root "$@"
    N="${2:-}"; [[ "$N" =~ ^[0-9]+$ ]] || { echo "  usage: profile <0-6>  (5 = COMPUTE)"; exit 2; }
    [ "$(cat $DEV/power_dpm_force_performance_level)" = "manual" ] || echo manual > $DEV/power_dpm_force_performance_level
    echo "  (force level now $(cat $DEV/power_dpm_force_performance_level), as the docs require)"
    echo "$N" > $DEV/pp_power_profile_mode
    echo "  profile -> $(grep -oE '^ *[0-9]+ [A-Z_]+.*\*' $DEV/pp_power_profile_mode | head -1)"
    ;;
  levels)
    shift
    if [ $# -eq 0 ]; then
      echo "  usage: levels <domain> <level...> [<domain> <level...>]   e.g. levels mclk 3 socclk 5"
      for d in sclk mclk socclk pcie; do show_dom $d; done
      exit 0
    fi
    need_root "$@"
    [ "$(cat $DEV/power_dpm_force_performance_level)" = "manual" ] || echo manual > $DEV/power_dpm_force_performance_level
    while [ $# -gt 0 ]; do
      dom="$1"; shift
      case "$dom" in sclk|mclk|socclk|pcie|dcefclk) ;; *) echo "  unknown domain: $dom"; exit 2 ;; esac
      vals=""
      while [ $# -gt 0 ] && [[ "$1" =~ ^[0-9]+$ ]]; do vals="$vals $1"; shift; done
      [ -n "$vals" ] || { echo "  no levels given for $dom"; exit 2; }
      echo "${vals# }" > $DEV/pp_dpm_$dom && echo "  pp_dpm_$dom <- enabled levels:${vals}"
    done
    echo "  now:"; for d in sclk mclk socclk; do show_dom $d; done
    ;;
  *) echo "  usage: $0 {status|auto|low|high|manual|profile <n>|levels [dom lvl...]|profile_peak}"; exit 2 ;;
esac
