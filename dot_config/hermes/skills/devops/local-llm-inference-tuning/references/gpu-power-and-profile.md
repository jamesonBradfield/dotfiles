# GPU power caps and profiles — the throughput lever nobody checks first

On this rig a lane can be slow because the CARD is power-capped, not because the model or the
quant is wrong. Check the cap before tuning anything else.

## The diagnostic: read the cap trio

```
hwmon/hwmonN/power1_cap         # current limit
hwmon/hwmonN/power1_cap_default # limit the vBIOS shipped
hwmon/hwmonN/power1_cap_max     # ceiling the driver will allow
```

- `cap == default == max` means the ceiling lives in the vBIOS PowerTuneTable: `echo`ing a larger
  value into `power1_cap` is clamped and does nothing. Lowering IS free and useful (Vega10 decode is
  HBM2-bandwidth-bound, so capping down costs almost nothing). RAISING needs a `pp_table` edit or a
  flash — see below.
- **A card pinned AT its cap with large thermal headroom is table-limited, not compute-limited.**
  Observed on the Radeon PRO V320 under live extraction load: 96-98% busy, 101-123 W against a 110 W
  cap, sclk pinned at 1350 MHz with the 1500 MHz state available and unused, edge 51-52C /
  junction 58-60C / HBM 57-58C (~40C of headroom).
- Sample `power1_input` on Vega10 — this card exposes `power1_input`, not `power1_average`, so a
  `power1_average`-only polling loop prints nothing at all (silent, not zero). Sample for ~20 s to
  see a load, and read `pp_dpm_sclk` for the state actually held vs the state available.

## Card identity — labels lie, subsystem IDs don't

The card on this box reports `1002:6860`, which pci.ids maps to "Vega 10
[Instinct MI25/MI25x2/V340/V320]". The **subsystem** ID is what identifies the board:
`1002:0c35` = **Radeon PRO V320** (vBIOS part `113-D0513500-N00`). Same silicon as an MI25, different
board, and a far lower shipped power table. Always read
`/sys/class/drm/cardN/device/{device,subsystem_vendor,subsystem_device,vbios_version}` rather than
trusting the label in the case — guidance written for an MI25 assumes a 220 W stock table and does
not describe this card.

## Profiles, not versions

There is no newer firmware to chase: Vega10 Instinct firmware stopped shipping around 2018, so a
"what's the latest BIOS" hunt is a dead end. What differs between the ROMs people trade is the POWER
PROFILE:

| Table | Source | Notes |
|---|---|---|
| 110 W | this V320's stock table | what the box runs today |
| 170 W | WX 9100 | adds the hidden mini-DP + the JST-PH fan header + consumer-board boot |
| 220 W | standard MI25 | the profile most MI25 advice assumes |
| 264 W | Vega FE / RX Vega 64 | |

## Raising it without a flash: `upp` (Uplift Power Play)

- **Install it from SOURCE, not the AUR.** The AUR package named `upp` is an unrelated C++ framework (U++). The power tool is a Python package (`setup.py`, console script `upp`, dependency `click`): `git clone https://github.com/sibradzic/upp ~/.local/src/upp && uv tool install ~/.local/src/upp`, then confirm with `upp version`. Writes need root, and a user-local install under `sudo` needs the env kept: `sudo -E env "PATH=$PATH" upp ...`.
- Verified CLI on this card: `upp -p <pp_table> dump` (406 lines of human-readable tree), `upp -p <pp_table> get PowerTuneTable/SocketPowerLimit`, `upp -p <pp_table> set --write K=V K=V ...` — the `--write` flag is what commits.
- It writes the PowerTuneTable **in VRAM**: `PowerTuneTable/SocketPowerLimit`, `BatteryPowerLimit`, `SmallPowerLimit`, plus temp limits and `MclkDependencyTable`/`GfxclkDependencyTable`. `pp_table` here is 661 B, world-READABLE (so the backup needs no root: `cp /sys/class/drm/card1/device/pp_table <backup>.bin` plus `upp ... dump > <backup>.txt`) and root-WRITABLE.
- **Instant verification, no load required**: `power1_cap_max` is DERIVED from the table, so the write shows up in hwmon immediately — 110 W → `set 170` → `power1_cap_max 170 W`, revert → 110 W. If `cap_max` does not move, the driver did not re-read the table and nothing else is worth measuring yet.
- The table's own guards stay in force when you raise the cap: `TdcLimit 300 A`, `TemperatureLimitTedge 85`, `SoftwareShutdownTemp 91`, `TemperatureLimitHotSpot 105`, `TemperatureLimitHBM 95`, `VrSoc 111`, `VrMem 120` — so a raised cap cannot silently cook the card.
- It is **reversible with a reboot** and never writes the ROM — no brick risk. Snapshot `pp_table`
  first, change ONE field, then sample power/sclk under load to confirm the effect.
- Leave memory alone for a first test: HBM clocks in the ~1150-1200 MHz region switch to looser
  timings that REDUCE throughput. Target the SCLK ceiling (1500 MHz here) and keep mclk at 945.
- Cooling first: the backside VRMs need direct airflow; the heatsink is bare on these passively
  cooled server cards.

## Flashing (only if a profile must be baked in)

- Software-locked: `amdvbflash` refuses until BOTH BIOS chips have been hardware-flashed once
  (SPI/SOP8 clip + flashrom). The MI25 ROM is 1 MiB against the WX 9100's 256 KiB — pad with zeros.
  Brick reports exist; the lock, not the tool, is the blocker.
- If a report or forum post recommends a flash, ask what the flash BUYS: for power, `upp` does the
  same reversibly; display output and fan-header enablement are the things only a flash provides.

## The lever that actually moves clocks: `pp_power_profile_mode`

The cap is not what decides this card's clocks — the PROFILE is. Read it before blaming any workload:

```
/sys/class/drm/card1/device/pp_power_profile_mode
  NUM        MODE_NAME     BUSY_SET_POINT  FPS  USE_RLC_BUSY  MIN_ACTIVE_LEVEL
    0 BOOTUP_DEFAULT*:            70        60        0              0    <- what it boots into
    1 3D_FULL_SCREEN :            70        60        1              3
    5        COMPUTE :            30        60        0              6    <- min level 6 = 1350 MHz floor
```

`MIN_ACTIVE_LEVEL 6` is DPM state 6 = 1350 MHz as a FLOOR, i.e. COMPUTE is the profile written for
this workload. The table is not stable across sessions either — one boot exposed 5 modes with no
COMPUTE/CUSTOM, the next exposed all 7 — so read it, never assume. Sibling knobs, all root-only:
`power_dpm_force_performance_level` (auto/high/low), `power_dpm_state`, `pp_od_clk_voltage`.

## Measured outcome: the 110 W cap is NOT the throughput lever (this V320)

Cross-boot comparison — why a reboot invalidates a tuning claim:

| run | pp6144 | tg128 | clocks held under load |
|---|---|---|---|
| 110 W, healthy governor state (earlier boot) | 459.23 | 34.02 | 1350 / 945, steady |
| 170 W, fresh boot | 441.93 and 440.06 | 33.77 / 33.73 | 991-1269 / 500-945, oscillating |
| 110 W, same fresh boot | 341.56 | 24.63 | 775 / 167 (idle HBM clock) |

After the reboot the card had come up in a low-clock governor state, and the cap only decided how far
that degraded governor could climb — 170 W bought +29% *within* that boot, which is a cap effect, not
a headroom effect, and the same file/flags/cap had run 26% faster in the earlier boot. Never compare
across a boot.

Within ONE boot, with the table written to 170 W and the DPM state restored by pinning levels (so
watts are the only intended variable):

| run | pp6144 | power drawn | junction |
|---|---|---|---|
| 110 W, `auto` | 453.17 | 108 W | 56C |
| 170 W, pinned levels | 440.29 / 440.55 | 165-167 W | 62-63C |

**More watts made it slower, and the mechanism is the important part.** The card soaks up whatever
ceiling it is handed — both legs sat at 98-100% of their cap — and spends the surplus on VOLTAGE at
the SAME clocks (sclk 991-1269, mclk 500-945 in both). Efficiency went 4.19 -> 2.65 t/s per watt, a
37% collapse. That is not thermal throttling: junction 63C against a 105C hotspot limit. Two further
"push harder" configurations also lost to plain `auto` at 110 W — `profile_peak` 428 t/s, and 170 W
with pinned levels 440 — so three independent attempts each underperformed the stock setup. On this
silicon the power ceiling is not what decides clocks; the profile does.

The flash question closes with it: **do not flash for throughput**, no vBIOS delivers what this card
already does at 110 W. A flash buys the fan header and the hidden mini-DP, and nothing else.

## LACT — the managed path for clocks, states, profiles and the fan

Reach for LACT before hand-rolling sysfs pokes; it drives everything on this card through the driver's
own interfaces, keeps settings in profiles, and documents recovery from a bad overclock.

```
sudo pacman -S lact            # OFFICIAL repo (extra), not the AUR
sudo systemctl enable --now lactd
lact cli list                  # both GPUs, with the IDs to pass to -g
lact cli info                  # model, subsystem, vBIOS VERSION+DATE, CU count, HBM bandwidth
lact cli stats                 # clocks, power, temps, VRAM, fan % and control mode
lact cli power-limit get|set   # reports the honest driver range (0-110 W here)
lact cli profile list|get|set  # switch profiles; auto-switch by running process
```

- `lactd` must be RUNNING before any CLI call, or every command dies with `socket file not found` —
  a started-daemon race, not a broken install. Socket is `/run/lactd.sock`, root:wheel, mode 660: the
  user must be in `wheel`.
- LACT reports the ATOM vBIOS version AND date, which sysfs `vbios_version` does not expose (that one
  returns the P/N). Use it to settle "am I behind on firmware" without a vBIOS database that may block
  the box (TechPowerUp 403s both the extractor and a real browser from here).
- **Power *states* are GUI-only**; the CLI covers info/stats/power-limit/profile.
- **Apply an aggressive profile only while the work runs**: process-based auto-switching lets a
  COMPUTE-style profile follow llama-server instead of paying its idle cost (a pinned floor measured
  48-90 W and 46-52C at 0% busy against 4-5 W stock). That trade-off is the whole reason to prefer
  process switching over a permanently applied profile on a box that has to stay quiet.
- One tool per channel: GPU fan channel -> LACT, motherboard headers -> CoolerControl. Two tools
  writing `pwm1` on one card silently void each other's tests.
- If a fan-curve edit appears to do nothing, find out WHICH daemon is live first
  (`systemctl is-active fancontrol coolercontrold`): a hand-edited `/etc/fancontrol` is inert while
  CoolerControl is the active manager, and "commanded a fan that reports no tach" (duty written on a
  header with `fan1_input 0`) is also the shape that can make an SMC derate — rule it out before
  blaming a workload for low clocks.

## Undervolting: verified where, a trap where

Vega undervolting is real but it is not the free lunch it is described as on this platform.

- **Verified (community, measured):** -100 mV gives roughly 2-7% more performance at equal-or-lower
  power in a long-term test, with much larger savings (22-27% lower power) at a tuned "sweet spot". The
  mechanism those tests name is the one measured on this box: reducing the power limit WITHOUT
  reducing voltage leaves higher P-states unreachable and the HBM not clocking up. Where it is
  measured the workload is gaming FPS (decode-ish), never prefill.
- **Trap 1 — Vega is power-limited even when undervolted.** Community consensus with numbers: at
  900 mV a reference card still reached only ~1250 MHz because it was power-limited, and the same
  voltage with a raised power target held ~1550 MHz. So undervolt alone frequently buys nothing, and
  the working recipe is undervolt AND more power — the half that measured as worthless on its own here.
- **Trap 2 — on amdgpu the voltage write only holds inside a narrow band around the clock you set.**
  Set a level to 1000 mV and the card honours it at (say) 1550 MHz, but the moment the clock moves
  outside that band it snaps back to 1200 mV; reports say performance is WORSE after the tweak, which
  matches this driver's documented "core P7 voltage reset to 1.2 V without being able to change it
  back". Verify the READ-BACK changed before benching anything; a read-back showing the old voltage is
  the bug, not a typo.
- This card's editable values (`pp_od_clk_voltage`, VDDC range 800-1200 mV, `manual` required first):
  level 5 1269 MHz @ 1100 mV, level 6 1350 @ 1150, level 7 1500 @ 1200 — the top states sit at voltage
  the silicon does not need, which is exactly the pool a working undervolt would attack.
- Order of operations if it is attempted: snapshot the OD table, `manual`, step one level 50 mV at a
  time, write `s <level> <clock> <mV>` then `c` to commit, verify the read-back, bench, `r` to reset.
  Treat "no gain" as the expected outcome and "the voltage did not stick" as the likely one.

One more thing to rule out when clocks collapse: the card's own fan channel read `fan1_input 0 RPM`
while `pwm1` was commanded at 73/255 in manual mode. With nothing plugged into that JST header that is
expected and harmless — but a COMMANDED fan reporting no tach is exactly the shape that makes an SMC
derate, so check it before attributing a low-clock state to the workload.

## Test shape this implies

The low-clock boot state is a PROFILE problem, and setting a profile has a precondition that is easy
to trip over: `pp_power_profile_mode` and `pp_dpm_<dom>` writes are both rejected with `Invalid
argument` unless `power_dpm_force_performance_level` is `manual` FIRST. Set manual, then write.

`Card came up at 775 MHz core / 167 MHz HBM under load, profile = BOOTUP_DEFAULT (MIN_ACTIVE_LEVEL 0)
-> TESTING pp_power_profile_mode = COMPUTE (min level 6 = a 1350 MHz FLOOR) at the STOCK 110 W cap,
then re-benching the same file/flags, HOPING the floor restores the 453 t/s baseline or beats it.
Falsified if the clocks stay low or t/s does not move.` This one is still UNTESTED — the profile write
only failed because it was attempted in `auto`, and the follow-up run never happened. Do not present
it as known-good. The profile-heuristics lever is the most promising thing still on the table
(`MIN_ACTIVE_LEVEL` as a DPM floor; `USE_RLC_BUSY 1` makes the SMC treat RLC-busy as load so it ramps
sooner; a lower `BUSY_SET_POINT` ramps sooner; the `CUSTOM` row lets you write all four numbers).

A ready-made 6-leg script for this exists at `~/benchmarks/v320-levers-ab.sh`: a common base (manual +
all levels + 110 W + stock volts), then one variable per leg (COMPUTE profile; mclk/socclk pinning;
-50 mV; -100 mV; undervolt + 170 W), each with a 2-lap bench, auto-restoring voltages, the table and
`auto` at the end, printing a verdict table. Its parsers, OD-voltage writer and no-sudo guard were
self-tested; the run itself was not completed. Keep leg attribution honest: a leg that follows a
`pp_table` write can only run in `manual` (auto cannot be restored — see the benchmarking skill's
un-stick rule), so say which arms are `auto` and which are pinned instead of calling them equivalent.
