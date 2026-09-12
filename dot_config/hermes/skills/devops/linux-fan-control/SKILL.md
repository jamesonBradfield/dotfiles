---
name: linux-fan-control
description: "Controls Linux fans: AMD GPU curves, fancontrol, SIO chips."
---

# Linux fan control (AMD GPU + board fans)

## Rule 1: inventory before choosing a tool

A fan is software-controllable only if a driver is bound to the chip that exposes its pwm. List chips with driver, fan/pwm/temp files, and write perms before anything else:

```sh
for d in /sys/class/hwmon/hwmon*; do echo "== $d ($(cat $d/name)) driver=$(basename $(readlink -f $d/device/driver 2>/dev/null))"; for f in "$d"/fan*_input "$d"/pwm* "$d"/temp*_input; do [ -e "$f" ] && echo "  ${f#$d/} = $(cat $f 2>/dev/null)"; done; done
lsmod | grep -E 'nct6775|it87|nct6683'   # Super-I/O bound?
```

Typical AMD desktop: CPU/case fans live on a Super-I/O chip (Nuvoton nct6775 family, ITE it87). If no SIO driver is bound, those fans are BIOS/EC-locked and NO daemon can reach them — the only remaining lever is the UEFI fan-tuning page. Say so plainly instead of installing fan-control software that has nothing to drive.

## Rule 2: tool choice by hardware generation

- AMD RDNA3+ (RX 7000): NO real-time manual pwm exists in firmware. pwm writes are silently ignored and pwm1_enable will not stick at 1 (it reads back 2). The only control path is a firmware fan curve programmed through gpu_od sysfs. lm-sensors fancontrol/pwmconfig CANNOT drive these fans. See references/rdna3-fan-curve.md.
- Pre-RDNA3 AMD GPU fans, and board fans once an SIO driver binds: classic lm-sensors fancontrol is correct. See references/nct6775-superio.md.
- Passive datacenter GPU (Instinct MI25 and similar): no onboard fan at all. Bolt a 4-pin fan to a chassis header and drive it from the GPU's own hwmon temperature with a fancontrol cross-chip FCTEMPS mapping — line form `FCTEMPS=hwmon<sio>/pwmN=hwmon<gpu>/tempX_input`, with both chips' DEVPATH/DEVNAME lines present. Reference the GPU's JUNCTION sensor (amdgpu `temp2`), not edge. A tiny high-speed blower (17k RPM class) needs a low MINSTOP/MINSTART floor and a wide MIN→MAX band, or it idles at jet volume. This mapping is only possible once a driver exposes the GPU's hwmon temps — under vfio-pci there is no sensor to read.

Prove a path dead empirically before abandoning it: sweep pwm 0..255 while reading fan RPM with a trap-restore script (snapshot pwm1_enable/pwm1, restore on EXIT). 0 RPM at pwm 255 while pwm1_enable reads back 2 = firmware ignoring manual mode.

## Staging scripts that run as root

- Use `sudo install -m 755 src /usr/local/sbin/name` — NOT `cp && chmod`. A failed chmod leaves the file 644 and systemd then fails ExecStart with `status=203/EXEC`, which is indistinguishable from a missing binary. When you see 203/EXEC, check the file's mode before assuming the copy failed.
- `install` also errors loudly, where a silent cp failure inside a pasted `&&` chain is easy to miss.

## Daemons that take manual control of hardware

- Any daemon that makes the kernel/firmware hand over control (pwm manual mode, fan curve commit) gets a systemd drop-in with `Restart=on-failure` + `RestartSec=5`: a crash then freezes hardware at the last commanded state, and the restart reapplies the curve. A clean stop must restore the prior auto mode (fancontrol's traps do this) — verify by reading the sysfs enable value back after stop, never by trusting the unit.
- Verify a daemon's effect by reading the sysfs state it claims to write (pwm1_enable, fan curve table), not by `systemctl status`. Type=oneshot units that succeed end as `inactive (dead)` — that is success, not failure; the real signal is the sysfs value or a journalctl exit 0.
- Volatile firmware settings (RDNA3 fan curve resets to vBIOS at every boot) must be re-applied at boot by a oneshot unit; give it Restart=on-failure + RestartSec so it rides out device-not-ready instead of failing once and staying dead.
- When a GPU may be added/removed later, never hardcode the drm card index (card0/card1 renumber on topology change). Locate the card from its stable PCI BDF: `/sys/bus/pci/devices/0000:07:00.0/drm/card*`. hwmon indexes also shift; pin fancontrol configs with the PCI-based DEVPATH.
- fancontrol config surgery — the format is unforgiving: DEVPATH must be the BARE device path with nothing appended (no `/hwmon/hwmonN` tail), and DEVNAME must equal that chip's `name` file verbatim (`amdgpu`, not a friendly label like `amdgpu-mi25`). Either mistake does not degrade gracefully: fancontrol exits 1 and the restart drop-in loops it forever, so while the unit reads `activating`, NO fan is under control. Both failures are one line apart: `Device path of hwmonN has changed` / `Device name of hwmonN has changed`.
- After adding a GPU, a driver, or a kernel: re-read `/sys/class/hwmon/*/name` and each DEVPATH, then fix every index in /etc/fancontrol before trusting the fans. Every added hwmon chip shifts the indexes of the ones after it, and a stale mapping silently leaves the machines' fans unmanaged while the service looks busy.

## GUI option (when the user wants to draw curves instead of editing /etc/fancontrol)
- **CoolerControl** is the right answer on Arch/CachyOS: AUR `coolercontrold` + `coolercontrol` (GPL-3, upstream author maintains it, Qt app + Rust daemon, web UI on :11987). Prefer the **`-bin` variants** — the source build is a long Rust build that has repeatedly failed for users (Cargo manifest parse, AppStream network-timeout checks).
- It replaces fancontrol; the two must never run together (both drive the same pwm channels). Disable fancontrol, remove its restart drop-in, then `systemctl enable --now coolercontrold`.
- It CANNOT drive RDNA3 GPU fans (no manual pwm exists) — keep the firmware-curve oneshot script for the 7700 XT. It drives Super-I/O board fans fine and can use any chip's temp as a fan's source.
- Optional GPU-tuning companion: `lact` (in Arch extra).
- **Remote/mobile access**: the daemon serves its Web UI on `:11987` but binds **loopback only**, and there is no iOS/Android app — the UI is a PWA (Safari → Add to Home Screen). Exposing it needs a `[settings]` bind change AND a ufw rule for the LAN subnet; never port-forward it to the internet, and expect a cert warning because the auto-generated self-signed cert's SANs don't include the machine's LAN IP. Full recipe (ports, auth `CCAdmin` check, Tailscale `serve` for a real cert, reverse-proxy CORS): references/coolercontrol-remote-ui.md.

## Two curve-design faults to look for (found on this box, both user-visible symptoms)
- **Case fans sourced only from CPU temp**: with a GPU or two dumping heat into the chassis, the CPU stays cool while the case cooks, so the fans never respond to the real load. Symptom in the user's words: "the case fans are hardly working." Choose the temp source deliberately per fan (GPU junction for case/exhaust fans, CPU for the CPU cooler).
- **Tiny high-speed blower (MI25's 17.5k-RPM class) with a floor/ramp meant for a 120mm fan**: `MINSTOP`/`MINSTART` in the 45-60 range put it at 6.5k RPM at a mild 55 °C — jet noise for no thermal reason. Symptom: "the MI25 over-ramps." Give such fans a low floor (MINSTOP ~35) and start the ramp late (MINTEMP ~55 °C) with full authority by ~85 °C.

## CoolerControl auto-setup traps (5.0 Auto-Create Profiles wizard)
- **The wizard can leave a GPU's blower on a FIXED duty.** On this box it set the MI25's blower (nct6798 `fan7`, a chassis header) to `speed_fixed = 24` with no temperature source — the card then hit 78 °C under load with the fan parked at 24%, and calibration refused with "pre-flight blocked (amdgpu | temp2 at 78.0 C >= 75.0 C limit)". ALWAYS re-check `[device-settings]` in `/etc/coolercontrol/config.toml` after running the wizard and confirm every real channel has a profile with a temp source, not `speed_fixed`.
- The wizard also assigns profiles to **empty headers** (fan6 here) and to **uncontrollable GPU fan channels** (RDNA3 firmware-curve fans; passive cards like the MI25) — harmless but they mask real gaps. It can leave populated headers (fan3/4/5 here) unassigned.
- CoolerControl names both AMD GPUs `amdgpu`, so device UIDs (`sha256` of internal criteria, not reversible by hashing name/locations) can't be told apart from the config file. Rename the devices in the GUI (Devices -> rename) to `MI25` / `7700 XT` before assigning GPU-sourced curves; identify them by live temps (the MI25's `temp2` is the hot one under load).
- Calibration pre-flight aborts if any source is >= 75 °C, so calibrate the MI25 blower with the card idle.
- **Hand-editing `[device-settings]` in config.toml only works with the CoolerControl app CLOSED.** The file's own comment claims hand edits are supported, but a running GUI holds its own state and rewrites the file at daemon restart: an edit written at :53 was reverted at :56, the daemon restarted at :58 and logged `applied` for the OLD profile — so the fan stayed temperature-blind while every file you inspected looked correct. Change it in the GUI, or stop the app first (`kill $(pgrep -x coolercontrol)`) then edit + restart the daemon. The `[devices]` UID table is overwritten either way — never hand-edit that.

## Verify a temperature-driven fan with the thermometer, not the config
- A fan's profile can point at the **wrong device hash** and fail silently: the duty moves in a plausible-looking way while the fan follows the cool card. Symptom here: MI25 junction climbing 48->83 C under load while `pwm7` sat at 16-19% — those duties matched the *other* GPU's temp (50 C) exactly. CoolerControl names both AMD GPUs `amdgpu`, and its device UIDs are opaque, so a file-based mapping is a guess: **always confirm by holding the intended card under load and watching duty track ITS temperature.**
- **Small server blowers have a dead band**: this MI25 fan reads ~4200 RPM for any duty from 0% up to ~25-30%, and only rises above that (5.6k RPM at 37%). So curve points below ~30% duty do nothing thermally — put the useful ramp at 30-100% and don't judge a curve by its percentages alone.
- On this box, empirically: amdgpu hash `75fa81d6...` = the RX 7700 XT; `e37728b3...` = the MI25 (verified by duty-vs-temperature behaviour).

## This box (CachyOS / ASRock B550M Pro4 / Ryzen 5900XT / RX 7700 XT)

- RX 7700 XT = PCI 0000:07:00.0. Firmware curve applied at boot by /usr/local/sbin/apply-gpu-fan-curve.sh + gpu-fan-curve.service (sources staged in ~/gpu-fan-curve/).
- ppfeaturemask=0xfff7ffff in /etc/modprobe.d/amdgpu-od.conf (bit 0x4000 gates the gpu_od fan interface; the stock module default 0xfff7bfff lacks it). Changing the mask needs mkinitcpio -P + reboot.
- Board Super-IO is a Nuvoton NCT6798D, hidden from autodetect: unlock probe `modprobe nct6775 force=1`, persisted via /etc/modprobe.d/nct6775.conf + /etc/modules-load.d/nct6775.conf. Once bound, ALL board fans leave BIOS control (fancontrol owns them).
- Instinct MI25 (Vega10/gfx900, passive, compute-only) IS the second GPU and runs under amdgpu — it needs the two-part kernel fix first (`pci=realloc` for the 16GB BAR + the psp_v3_1.c handshake-delay patch; see cachyos-kernel-rebuild), because without it amdgpu fails to probe and the card exposes no sensors at all. Its blower sits on board header pwm7 (17.5k RPM max, ~4200 RPM mechanical floor). Ownership: fancontrol is DISABLED; CoolerControl 5.0 drives it with a curve sourced from the MI25's own junction (amdgpu hash `e37728`), user's shape ~30% floor / 62% @ 74 C / 100% @ 85 C, which holds the junction near 52 C under sustained extraction. The same card hit 91 C while that profile was pointed at the 7700 XT's sensor. Card BDF moves with slot population: identify it by PCI device id 0x6860, never by card index.
