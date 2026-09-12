# Unlocking board fans (Super-I/O) + lm-sensors fancontrol

Symptom: on an AMD desktop, sensors shows only GPU/CPU-temp/NVMe chips (amdgpu, k10temp, nvme) — no chip with fanN_input/pwmN — while the CPU and case fans clearly spin under BIOS control. The Super-I/O chip is present but unbound.

## ASRock AM4 unlock (Nuvoton NCT6798D and similar)

```sh
sudo modprobe nct6775 force=1 && sensors
```

ASRock (and some other boards) hide the SIO from ACPI autodetect; force=1 probes the ISA address. Success shows a new nct6798D/nct679x block with fan1..fanN inputs and pwm1..pwmN.

- If modprobe fails with an ACPI resource conflict, add `acpi_enforce_resources=lax` to the kernel cmdline (bootloader edit) and reboot.
- Expect fans to jump to full speed when the driver binds — the driver now owns the whole chip. Loud but safe (the failsafe direction); configure pwm modes before judging it broken.

## Persistence (no reboot surprises)

The SIO chip has no modalias, so the module never autoloads on its own. Both files needed:

```sh
echo 'options nct6775 force=1' | sudo tee /etc/modprobe.d/nct6775.conf
printf 'nct6775\n' | sudo tee /etc/modules-load.d/nct6775.conf
```

## Mapping and control

- pwmN-to-header numbering is NOT guaranteed to match board silkscreen. Map by setting one pwm to max and watching which fanN_input spins up (or stops), one at a time, before writing the fancontrol config.
- Then run pwmconfig or hand-write /etc/fancontrol. Curve conventions: MINTEMP < MAXTEMP; MINSTART is the pwm where the fan starts spinning, MINSTOP the pwm where it stalls (MINSTOP < MINSTART gives stop/start hysteresis); below MINTEMP the fan drops to MINSTOP, above MAXTEMP it goes to MAXPWM (default 255).
- fancontrol is a long-running script reading /etc/fancontrol; the packaged fancontrol.service has systemd hardening (ProtectSystem=full etc.) that does not block /sys writes. Its traps restore the pre-run pwm + pwmN_enable values on clean stop.

## Cooling a passive GPU from a chassis header

A fan on a chassis header can react to a DIFFERENT chip's temperature — fancontrol FCTEMPS accepts any hwmon temp path, not just the same chip:

```
FCTEMPS=hwmonX/pwm2=hwmonY/temp1_input   # SIO pwm, GPU hwmon temp
```

List DEVPATH/DEVNAME entries for every hwmon referenced. This is the pattern for a fan bolted onto a passive datacenter GPU (e.g. Instinct MI25): idle silent, ramps only when the GPU's own sensor climbs. If the SIO path never unlocks, the fallback is a fixed speed or board-temp curve set in UEFI — constant airflow, but no GPU-temp reactivity.

## Fan hardware notes

- 4-pin PWM fan for clean speed control. 3-pin fans need the header set to DC (voltage) mode in BIOS; control works but is coarser.
- Headers tolerate hot-plugging a fan while running, but test mapping before relying on it.
