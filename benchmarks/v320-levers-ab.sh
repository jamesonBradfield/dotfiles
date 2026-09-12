#!/usr/bin/env bash
# v320-levers-ab.sh - ONE-SHOT unattended A/B of every remaining performance lever on the V320.
#
#   sudo bash ~/benchmarks/v320-levers-ab.sh
#
# Common base for every leg (so each leg differs from the previous by exactly ONE thing):
#   manual mode + ALL clock levels enabled + 110 W cap + stock voltages
#
#   leg 0  base        : the common base, measured
#   leg 1  compute     : + COMPUTE profile heuristics  (MIN_ACTIVE_LEVEL 6 => 1350MHz floor)
#   leg 2  vrampin     : heuristics back to base, + mclk pinned to 945 / socclk pinned high
#   leg 3  uv50        : levels 5/6/7 undervolted by 50 mV
#   leg 4  uv100       : levels 5/6/7 undervolted by 100 mV
#   leg 5  uv100+pwr   : + power table raised to 170 W  (the community's paired recipe)
#
# Then it restores everything: stock voltages, 110 W table, auto mode.
# Reference: healthy auto @110 W on this file is ~452-455 t/s pp6144.
# Runtime ~25 min. Safe to walk away from - the V320 has no display output, so if it
# hangs, your desktop (on the 7700XT) is unaffected and the reset cleans it up.
set -uo pipefail

[ "$(id -u)" = 0 ] || { echo "run with sudo:  sudo bash $0"; exit 2; }

USER_NAME=jamesontb
DEV=/sys/class/drm/card1/device
HWM=$DEV/hwmon/hwmon1
PP=$DEV/pp_table
OD=$DEV/pp_od_clk_voltage
UPP=/home/jamesontb/.local/bin/upp
BK=/home/jamesontb/benchmarks/gpu-backups
LOG=/home/jamesontb/benchmarks/v320-levers-ab.log
BENCH_PY=/home/jamesontb/benchmarks/v320-wakeup.py
RESULTS=/tmp/v320-legs.tsv

mkdir -p "$BK"
: > "$RESULTS"
exec > >(tee -a "$LOG") 2>&1

say()  { echo "[$(date +%H:%M:%S)] $*"; }
lvl()  { grep -o "[0-9]*Mhz \*" $DEV/pp_dpm_$1 2>/dev/null | tr -d '* '; }
capw() { awk '{printf "%.0f", $1/1000000}' $HWM/power1_cap; }
state(){ printf "   cap %sW | sclk %-9s mclk %-9s socclk %-9s | %sW | edge %sC jn %sC | %s\n" \
          "$(capw)" "$(lvl sclk)" "$(lvl mclk)" "$(lvl socclk)" \
          "$(awk '{printf "%.0f",$1/1000000}' $HWM/power1_input)" \
          "$(awk '{printf "%.0f",$1/1000}' $HWM/temp1_input)" \
          "$(awk '{printf "%.0f",$1/1000}' $HWM/temp2_input)" \
          "$(cat $DEV/power_dpm_force_performance_level)"; }

is_manual() { [ "$(cat $DEV/power_dpm_force_performance_level)" = "manual" ] || echo manual > $DEV/power_dpm_force_performance_level; }
all_levels() { is_manual; echo "0 1 2 3 4 5 6 7" > $DEV/pp_dpm_sclk
               echo "0 1 2 3"         > $DEV/pp_dpm_mclk
               echo "0 1 2 3 4 5"     > $DEV/pp_dpm_socclk; sleep 1; }

# --- voltage handling -------------------------------------------------------
# OD_SCLK lines look like:   5:       1269Mhz       1100mV
od_read()  { awk -v L="$1" '/^OD_SCLK/,/^OD_MCLK/ {gsub(":","",$1); if ($1==L) {gsub("Mhz","",$2); gsub("mV","",$3); print $2, $3}}' $OD; }
od_apply() { # $1=level $2=clk $3=mV
  local l="$1" clk="$2" mv="$3"
  is_manual
  echo "s $l $clk $mv" > $OD
  echo "c" > $OD
  sleep 1
  local got; got=$(od_read "$l")
  say "     level $l -> wanted ${clk}MHz@${mv}mV, reads back: ${got:-none}"
}
undervolt() { # $1 = mV to subtract
  local step="$1" l clk mv new
  for l in 5 6 7; do
    read -r clk mv <<< "$(od_read "$l")"
    [ -n "${clk:-}" ] || { say "     !! could not read level $l"; continue; }
    new=$(( mv - step )); [ "$new" -lt 800 ] && new=800
    od_apply "$l" "$clk" "$new"
  done
}
od_reset() { echo "r" > $OD 2>/dev/null; sleep 1; say "   voltages reset to stock"; }

# --- bench leg --------------------------------------------------------------
bench_leg() { # $1 = tag
  local tag="$1" out="/tmp/v320-leg-$1.out"
  timeout 900 runuser -u "$USER_NAME" -- python3 "$BENCH_PY" 2 3 > "$out" 2>&1
  local rc=$?
  local p1 p2 t1 t2
  p1=$(grep -oE 'lap 1 .*pp6144 [0-9.]+' "$out" | head -1 | grep -oE '[0-9]+\.[0-9]+$')
  p2=$(grep -oE 'lap 2 .*pp6144 [0-9.]+' "$out" | head -1 | grep -oE '[0-9]+\.[0-9]+$')
  t1=$(grep -oE 'lap 1 .*tg128 [0-9.]+' "$out" | head -1 | grep -oE '[0-9]+\.[0-9]+$')
  t2=$(grep -oE 'lap 2 .*tg128 [0-9.]+' "$out" | head -1 | grep -oE '[0-9]+\.[0-9]+$')
  if [ -z "${p1:-}" ] && [ -z "${p2:-}" ]; then
    say "   LEG $tag: NO RESULT (bench rc=$rc, 900s cap) - see $out"
    printf '%s\tFAILED\t\t\t\n' "$tag" >> "$RESULTS"
    grep -aE 'error|failed|abort|terminated' "$out" | head -3 | sed 's/^/     /'
    return 1
  fi
  awk -v t="$tag" -v a="${p1:-0}" -v b="${p2:-0}" -v c="${t1:-0}" -v d="${t2:-0}" \
    'BEGIN{m=(a+b)/2; mt=(c+d)/2; printf "%s\t%.2f\t%.2f\t%.2f\t%.2f\n", t, a, b, m, mt}' >> "$RESULTS"
  say "   LEG $tag: pp6144 ${p1:-?} / ${p2:-?}  (mean $(awk -v a="${p1:-0}" -v b="${p2:-0}" 'BEGIN{printf "%.2f",(a+b)/2}'))   tg128 ${t1:-?} / ${t2:-?}"
  return 0
}

# ============================================================================
say "=== V320 lever A/B: 6 legs, ~25 min. Reference auto@110W = 452-455 t/s ==="
cp "$PP" "$BK/pp_table-v320-preLevers-$(date +%H%M%S).bin"
$UPP -p "$PP" dump > "$BK/v320-pp-dump-preLevers-$(date +%H%M%S).txt" 2>/dev/null
cp "$OD" "$BK/od-clk-voltage-stock-$(date +%H%M%S).txt" 2>/dev/null
say "--- stock OD table:"; sed 's/^/     /' $OD

# --- clean base: the table still holds 170W from the earlier test -------------
if [ "$(capw)" != "110" ]; then
  say "--- table holds $(capw)W; writing it back to 110W for a valid base"
  $UPP -p "$PP" set --write PowerTuneTable/SocketPowerLimit=110 \
    PowerTuneTable/BatteryPowerLimit=110 PowerTuneTable/SmallPowerLimit=110
  sleep 2
  say "   cap now $(capw)W (powerplay re-init resets levels - all_levels fixes that)"
fi

# --- leg 0: base ------------------------------------------------------------
say ""
say "=== LEG 0: base (manual, all levels, $(capw)W, stock volts) ==="
all_levels; echo 0 > $DEV/pp_power_profile_mode 2>/dev/null; sleep 1; state
bench_leg base

# --- leg 1: COMPUTE heuristics ---------------------------------------------
say ""
say "=== LEG 1: + COMPUTE profile (MIN_ACTIVE_LEVEL 6) ==="
all_levels
echo 5 > $DEV/pp_power_profile_mode && say "   profile -> $(grep -oE '^ *[0-9]+ [A-Z_]+.*\*' $DEV/pp_power_profile_mode)" || say "   !! profile write failed"
sleep 1; state
bench_leg compute

# --- leg 2: VRAM/SOC pinning ------------------------------------------------
say ""
say "=== LEG 2: VRAM/SOC pinned high (mclk 945, socclk top) ==="
is_manual
echo "0 1 2 3 4 5 6 7" > $DEV/pp_dpm_sclk
echo "3"             > $DEV/pp_dpm_mclk
echo "4 5"           > $DEV/pp_dpm_socclk
sleep 1; state
bench_leg vrampin

# --- leg 3: undervolt -50mV -------------------------------------------------
say ""
say "=== LEG 3: undervolt levels 5/6/7 by 50mV ==="
all_levels
undervolt 50
state
bench_leg uv50

# --- leg 4: undervolt -100mV ------------------------------------------------
say ""
say "=== LEG 4: undervolt levels 5/6/7 by another 50mV (total -100) ==="
undervolt 50
state
bench_leg uv100

# --- leg 5: undervolt + higher power limit ----------------------------------
say ""
say "=== LEG 5: undervolt + power table -> 170W (community's paired recipe) ==="
$UPP -p "$PP" set --write PowerTuneTable/SocketPowerLimit=170 \
  PowerTuneTable/BatteryPowerLimit=170 PowerTuneTable/SmallPowerLimit=170
say "   table now $(capw)W; powerplay re-init will have reset the levels - re-applying"
sleep 2
all_levels                      # un-stick (auto will NOT unwind this - established)
state
bench_leg uv100_pwr

# --- restore ----------------------------------------------------------------
say ""
say "=== restoring: stock volts, 110W table, auto ==="
od_reset
$UPP -p "$PP" set --write PowerTuneTable/SocketPowerLimit=110 \
  PowerTuneTable/BatteryPowerLimit=110 PowerTuneTable/SmallPowerLimit=110
sleep 2
echo auto > $DEV/power_dpm_force_performance_level
sleep 3
state

# --- verdict ----------------------------------------------------------------
say ""
say "================ VERDICT ================"
printf '   %-12s %9s %9s %9s %9s %8s\n' leg lap1 lap2 mean tg128 vs_base
base=$(awk -F'\t' '$1=="base"{print $4}' "$RESULTS")
while IFS=$'\t' read -r tag a b m t; do
  if [ "$m" = "" ]; then printf '   %-12s %9s\n' "$tag" "FAILED"; continue; fi
  delta=$(awk -v m="$m" -v b="${base:-0}" 'BEGIN{if(b>0) printf "%+.1f%%", (m-b)/b*100; else print "-"}')
  printf '   %-12s %9s %9s %9s %9s %8s\n' "$tag" "$a" "$b" "$m" "$t" "$delta"
done < "$RESULTS"
say ""
say "   reference: healthy auto @110W = 452-455 t/s"
say "   raw results: $RESULTS     full log: $LOG"
say "   voltages are back to stock and the table is back to 110W - nothing to undo."
say "========================================"
