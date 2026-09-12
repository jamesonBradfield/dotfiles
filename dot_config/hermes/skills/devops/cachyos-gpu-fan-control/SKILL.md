---
name: cachyos-gpu-fan-control
description: "Manage box's fans/AMD GPUs: RDNA3 curve, MI25 vfio park."
---

# GPU + Fan Control on this box

Hardware: ASRock B550M Pro4, Ryzen 5900XT, RX 7700 XT (Navi32, display GPU, PCI device 0x747e), Instinct MI25 (Vega10/gfx900, 16GB HBM2, passive, compute-only, device 0x6860). Kernels: 7.2 cachyos + 6.18 cachyos-lts (both installed, limine entries). See also memory notes for live state.

## RX 7700 XT: firmware fan curve ONLY
- RDNA3 has NO real-time manual fan control. hwmon pwm1 writes are ignored (calibrated: 0 RPM at pwm 255). lm-sensors fancontrol cannot drive this fan.
- Custom curve = program PMFW anchors at /sys/class/drm/cardN/device/gpu_od/fan_ctrl/fan_curve: one write per anchor `echo "0 40 15" > fan_curve` (format: idx tempC pct), then `echo "c"` to commit (switches PMFW to manual-curve mode). `echo "r"` resets to vBIOS auto.
- Anchors are JUNCTION temps. Ranges: 25-100C, 15-100%. 5 anchors. Zero-RPM stays active below fan_zero_rpm_stop_temperature (default 50C junction) unless fan_zero_rpm_enable=0. Also there: fan_minimum_pwm, fan_target_temperature.
- Interface gated by ppfeaturemask bit 0x4000. Set via /etc/modprobe.d/amdgpu-od.conf: `options amdgpu ppfeaturemask=0xfff7ffff`, then mkinitcpio -P + reboot (module param, read at load).
- Curve is VOLATILE: PMFW resets it to all-zeros every boot. NEVER leave zeros committed (gabmus bug: fans never spin). Reapply at boot via systemd oneshot: Type=oneshot + Restart=on-failure + RestartSec=5 (Restart works for oneshot here), ExecStart=/usr/local/sbin/apply-gpu-fan-curve.sh. Script retries ~60s for boot-order races.
- Match the card by PCI device ID (read /sys/class/drm/cardN/device/device == 0x747e), NEVER a bus address: the 7700 XT's BDF moved 07:00.0 -> 08:00.0 -> 0a:00.0 as the second GPU landed.

## MI25: 16GB BAR, boot crashes, vfio park
- MI25 VBIOS demands a FULL 16GB BAR (BAR0 = 0x400000000) -> requires BIOS Above 4G Decoding. On ASRock, CSM Enabled locks out Above-4G and SR-IOV; disable CSM first (boot is UEFI-native: limine/btrfs, safe).
- Above-4G off symptom: EVERY BAR "can't assign; no space" (even tiny 2MB ones — the giant-BAR failure cascades) + amdgpu probe error -12.
- With BARs mapped on kernel 7.2: amdgpu probe crashes during early boot (error -22, oops in amdgpu_irq_put) -> boot instability. Deterministic fix: park under vfio-pci — vfio_pci in mkinitcpio MODULES + kernel param vfio-pci.ids=1002:6860. amdgpu never probes it; 7700 XT unaffected. This does NOT make the card usable, just makes booting safe.
- Parked under vfio-pci = NO hwmon temp sensor -> no temp-reactive fan control possible.
- To actually use it: boot linux-cachyos-lts with the vfio ids removed. If Vega 10 probes clean on 6.18, it's a 7.2 regression. If it -22s there too: flash the WX9100 16GB VBIOS (170W cap, enables the hidden mDP + the card's JST-PH fan header, fixes consumer-board boot compat). Dump stock ROM first (amdvbflash AUR); in-OS flash needs the card visible; recovery = RPi + SOP8 clip (ArchWiki). Subsystem may read "Radeon PRO V320" — confirm 16GB (mem_info_vram_total) before choosing a ROM.
- Software power cap works DOWNWARD on gfx900 without any flash (170W ceiling is free): echo <watts>000000 > hwmon/power1_cap. llama.cpp decode is HBM2-bandwidth-bound: capping to 170W costs almost nothing.
- A card slotted into a RUNNING system is invisible until reboot (no hotplug on these slots).

## MI25 on this box — 2026-09 BAR war ("can't assign; no space", amdgpu -12)
- Symptom (both 7.2.2 AND 6.18.48-lts, vfio-pci.ids removed): pci 0000:06:00.0 BAR 0 [size 0x400000000 16GB]: can't assign; no space (ALL BARs fail incl. 2MB), then amdgpu "Fatal error during GPU init", probe -12. Above-4G window [0x840000000-0x7fffffffff] IS present (7700XT 16GB BAR @ 0x8000000000 proves it) — so NOT a CSM/Above-4G problem. Root port 00:01.2's window for the card's subtree is BIOS-carved [mem 0x7600000000-0x7e007fffff] (~32GB) inherited down the card's internal switch (04:00.0 upstream 1470 -> 05:00.0 -> 06:00.0). Kernel hint in log: "use pci=nocrs".
- WEIRD CORRELATION: with vfio-pci.ids present the BIOS pre-assigns the 16GB BAR @ 0x6800000000 and all is well; without it the BIOS leaves the card uninitialized and the kernel allocator refuses to place it (boot-to-boot BIOS variance initializing the stock-VBIOS server card = the known MI25/consumer-board disease).
- Community canon (ArchWiki MI25 page, Level1Techs threads, caseymcc/instinct-mi25): stock MI25 VBIOS is the disease; WX9100 16GB VBIOS flash (TechPowerUp 218718, 170W) is the fix — "allows consumer equipment to boot with the MI25 attached if it would not before", enables hidden mDP + fan header. Same-symptom cases on other big-BAR GPUs: A100 on B250 & K80 solved with pci=nocrs (nvidia forum 177966, superuser 1939402); Radeon PRO V620 fails identically (bare metal, 32GB BAR + huge VF BARs) — giant VF BAR space (this card: sriov_totalvfs=4, numvfs=0) may contribute. caseymcc: on AM4, Above-4G alone insufficient — needs ReBAR/CAM on too (check per-slot ReBAR for the MI25's slot on the ASRock; 7700XT slot clearly has it).
- TEST LADDER (cheapest first): 1) pci=nocrs — TESTED 2026-09 on 7.2.2: NO FIX (BAR0 still no-space) → ACPI window carve not the blocker; 2) pci=realloc (untested); 3) BIOS: per-slot Resizable BAR on for MI25 slot + board BIOS update; 4) canonical: flash WX9100 VBIOS (dump stock ROM first via amdvbflash AUR, RPi+SOP8 recovery on hand). If BAR assigns but amdgpu then -22 oops (old 7.2 amdgpu_irq_put crash) or PSP timeout: also VBIOS-flash territory (superuser 1747738 patched psp_v3_1 mdelay 20->500ms).

## CachyOS kernel params
- Persistent params live in /etc/default/limine: KERNEL_CMDLINE[default]+="...", then `sudo limine-mkinitcpio` (regenerates limine.conf AND initramfs). /boot/limine.conf is AUTO-GENERATED — hand edits get wiped on the next regen. /boot is root-only; greps there need sudo.
- amdgpu.cik_support / si_support are GCN1/2 (SI/CI) toggles — irrelevant to Vega 10 and RDNA3; don't cargo-cult them for newer cards.

## nct6775 + fancontrol (B550M Pro4)
- Super-I/O = NCT6798D. Needs force probe; never autoloads (no ACPI modalias). /etc/modprobe.d/nct6775.conf: `options nct6775 force=1`; /etc/modules-load.d/nct6775.conf: `nct6775`. Loading it takes ALL board fans out of BIOS control.
- Verified fan map (pwm sweep): pwm1,2,3,4,5,7 populated; pwm6 empty. pwm7 = MI25 cooler fan — TINY high-speed fan, 17,532 RPM max; BIOS 80% ~= 14k RPM (jet). Keep its idle floor low (pwm 20).
- hwmon DEVPATHs: nct6798 = devices/platform/nct6775.656; k10temp = devices/pci0000:00/0000:00:18.3.
- fancontrol config hwmonN labels are INDEX-STRICT: the label must equal the live /sys/class/hwmon index (no remapping). nct6798/k10temp swapped (nct6798 hwmon3 -> hwmon2) when nct6775 started loading via modules-load.d instead of mid-session modprobe. Failure mode: "Device path/name of hwmonN has changed... Configuration appears to be outdated", exit 1, restart loop (drop-in restart.conf makes it loop every 5s). Diagnose via systemctl status restart counter + `journalctl -u fancontrol -b`. Fix = update the indexes in /etc/fancontrol.
- Cross-chip temp sources work (case fan reacting to a GPU): FCTEMPS=hwmonA/pwmN=hwmonB/tempX_input, both chips' DEVPATH lines present. Repoint pwm7's FCTEMPS at the MI25's temp2 (junction) once it runs under amdgpu.
- Enable: systemctl enable --now fancontrol (unit ships with lm_sensors; fancontrol sets pwmN_enable=1 itself). Working config template: references/fancontrol.conf.

## Supporting files
- scripts/apply-gpu-fan-curve.sh — 7700 XT curve applier (device-ID matched, retry loop).
- scripts/map-fans.sh — sweep each pwm 0->255 to identify physical fan -> pwmN (run as root; leaves fans off afterwards — install the fancontrol config right after).
- references/fancontrol.conf — working /etc/fancontrol for this board.
