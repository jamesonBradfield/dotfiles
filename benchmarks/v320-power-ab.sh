#!/usr/bin/env bash
# v320-power-ab.sh - actually test the higher power limit, safely.
#
#   sudo bash ~/benchmarks/v320-power-ab.sh [watts]      (default 170)
#
# Sequence:
#   1. snapshot state + back up pp_table
#   2. baseline bench (auto / current cap)
#   3. write the new power limit into the pp_table
#   4. check the DPM state IMMEDIATELY - if powerplay's re-init latched mclk/socclk
#      to their lowest levels (what cost us 32% last time), apply the antidote:
#         a) manual -> auto            (re-run level setup)
#         b) re-enable every level, then auto
#         c) last resort: manual + pin the top levels so at least it's fast
#   5. bench again and print the A/B
#   6. leave it applied; print the revert command (or just reboot)
#
# Nothing touches the ROM. All of it reverts with `v320-power.sh revert` or a reboot.
set -uo pipefail

NEWW="${1:-170}"
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 2; }

USER_NAME=jamesontb
DEV=/sys/class/drm/card1/device
HWM=$DEV/hwmon/hwmon1
UPP=/home/jamesontb/.local/bin/upp
PP=$DEV/pp_table
BK=/home/jamesontb/benchmarks/gpu-backups
LOG=/home/jamesontb/benchmarks/v320-power-ab.log
REF_BASELINE="452-455"   # healthy auto @110W, measured 4x this session

mkdir -p "$BK"
exec > >(tee -a "$LOG") 2>&1
echo "==================================================================="
echo "=== v320 power A/B  $(date '+%F %T')   target ${NEWW} W"
echo "==================================================================="

lvl()   { grep -o "[0-9]*Mhz \*" $DEV/pp_dpm_$1 2>/dev/null | tr -d '* '; }
cap()   { awk '{printf "%.0f", $1/1000000}' $HWM/power1_cap; }
now()   { awk '{printf "%.0f", $1/1000000}' $HWM/power1_input 2>/dev/null; }
state() {
  printf "   cap %-4s | sclk %-9s mclk %-9s socclk %-9s | %-4s W | edge %sC jn %sC | level=%s\n" \
    "$(cap)W" "$(lvl sclk)" "$(lvl mclk)" "$(lvl socclk)" "$(now)" \
    "$(awk '{printf "%.0f",$1/1000}' $HWM/temp1_input)" \
    "$(awk '{printf "%.0f",$1/1000}' $HWM/temp2_input)" \
    "$(cat $DEV/power_dpm_force_performance_level)"
}

# ---- 1. snapshot ------------------------------------------------------------
cp "$PP" "$BK/pp_table-v320-preAB-$(date +%H%M%S).bin"
$UPP -p "$PP" dump > "$BK/v320-pp-dump-preAB-$(date +%H%M%S).txt" 2>/dev/null
echo "--- before"
state
echo "   pp_table lim: $($UPP -p $PP get PowerTuneTable/SocketPowerLimit) W"

# ---- 1b. pre-flight: un-stick an elevated idle state -----------------------
idle_ok() { [ "$(lvl sclk)" = "300Mhz" ] && [ "$(lvl mclk)" = "167Mhz" ] && [ "$(lvl socclk)" = "600Mhz" ]; }
busy0()   { [ "$(cat $DEV/gpu_busy_percent 2>/dev/null)" -lt 10 ] 2>/dev/null; }
if ! idle_ok && busy0; then
  echo
  echo "--- pre-flight: idle state is elevated (a previous clock poke did not unwind):"
  state
  echo "--- restoring full level sets, then auto"
  echo manual > $DEV/power_dpm_force_performance_level
  echo "0 1 2 3 4 5 6 7" > $DEV/pp_dpm_sclk
  echo "0 1 2 3"         > $DEV/pp_dpm_mclk
  echo "0 1 2 3 4 5"     > $DEV/pp_dpm_socclk
  sleep 2
  echo auto > $DEV/power_dpm_force_performance_level
  sleep 3
  state
  idle_ok && echo "--- un-stuck OK" || echo "--- still elevated; a reboot is the clean way to a baseline"
fi

# ---- 2. baseline bench ------------------------------------------------------
echo
echo "--- baseline bench (1 lap, auto, $(cap) W) ---"
BASE_OUT=$(mktemp)
runuser -u "$USER_NAME" -- python3 /home/jamesontb/benchmarks/v320-wakeup.py 1 3 > "$BASE_OUT" 2>&1
grep -E 'lap [0-9]+ \(|pp6144' "$BASE_OUT" | sed 's/^/   /'
BASE=$(grep -oE 'pp6144 [0-9.]+' "$BASE_OUT" | tail -1 | awk '{print $2}')
rm -f "$BASE_OUT"

# ---- 3. the write ----------------------------------------------------------
echo
echo "--- writing ${NEWW} W into the pp_table"
$UPP -p "$PP" set --write \
  PowerTuneTable/SocketPowerLimit="$NEWW" \
  PowerTuneTable/BatteryPowerLimit="$NEWW" \
  PowerTuneTable/SmallPowerLimit="$NEWW"
echo "   after write:"; state

# ---- 4. antidote if powerplay latched the DPM state ------------------------
latch_check() { [ "$(lvl mclk)" = "167Mhz" ] || [ "$(lvl socclk)" = "600Mhz" ]; }

if latch_check; then
  echo
  echo "!!! LATCHED: powerplay re-init left mclk/socclk at their lowest levels."
  echo "--- antidote A: manual -> auto"
  echo manual > $DEV/power_dpm_force_performance_level; sleep 1
  echo auto   > $DEV/power_dpm_force_performance_level; sleep 2
  state
fi

if latch_check; then
  echo "--- antidote B: re-enable every level, then auto"
  echo manual > $DEV/power_dpm_force_performance_level
  echo "0 1 2 3 4 5 6 7" > $DEV/pp_dpm_sclk
  echo "0 1 2 3"         > $DEV/pp_dpm_mclk
  echo "0 1 2 3 4 5"     > $DEV/pp_dpm_socclk
  sleep 1; echo auto > $DEV/power_dpm_force_performance_level; sleep 2
  state
fi

if latch_check; then
  echo "--- antidote C: manual + pin top levels (fast, but burns idle power)"
  echo manual > $DEV/power_dpm_force_performance_level
  echo "5 6 7"   > $DEV/pp_dpm_sclk
  echo "3"       > $DEV/pp_dpm_mclk
  echo "4 5"     > $DEV/pp_dpm_socclk
  sleep 1
  state
fi

latch_check && echo "!!! STILL LATCHED - a reboot is the fallback" || echo "--- DPM state OK (mclk/socclk at usable levels)"

# ---- 5. measure ------------------------------------------------------------
echo
echo "--- bench at ${NEWW} W (2 laps) ---"
runuser -u "$USER_NAME" -- python3 /home/jamesontb/benchmarks/v320-wakeup.py 2 3 2>&1 | \
  grep -E '^\s*lap |pp6144|bucket|^ *[0-9]+-[0-9]+ ' | sed 's/^/   /'

echo
echo "==================================================================="
echo "=== SUMMARY"
echo "   baseline (auto @110W, earlier runs) : $REF_BASELINE t/s pp6144"
echo "   this session, pre-write             : ${BASE:-see above}"
echo "   at ${NEWW} W                          : see the laps above"
echo "   pp_table now says                   : $($UPP -p $PP get PowerTuneTable/SocketPowerLimit) W (cap $(cap) W)"
echo "   revert with : sudo -E env \"PATH=\$PATH\" bash /home/jamesontb/benchmarks/v320-power.sh revert"
echo "   or just reboot (nothing persisted to ROM)"
echo "   full log    : $LOG"
echo "==================================================================="
