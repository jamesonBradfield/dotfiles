# RDNA3+ (RX 7000) firmware fan curve

Architecture: RDNA3 firmware has no real-time manual fan speed mode. The legacy hwmon pwm1/pwm1_enable attributes still exist but writing them is a no-op (pwm1_enable will not stay at 1). Fan control = program anchor points into PMFW, which then drives the fan itself.

## Enable the interface

The gpu_od tree is gated by ppfeaturemask bit 0x4000 (PP_OD_FUZZY_FAN_CONTROL). Recent kernels default to 0xfff7bfff (bit off). Enable by OR-ing in 0x4000, keeping every other bit as-is:

```sh
echo 'options amdgpu ppfeaturemask=0xfff7ffff' | sudo tee /etc/modprobe.d/amdgpu-od.conf
sudo mkinitcpio -P   # amdgpu loads from the initramfs
# reboot required - the mask is read at module load, not live-changeable
```

Verify: `cat /sys/module/amdgpu/parameters/ppfeaturemask` shows the new value and /sys/class/drm/cardN/device/gpu_od/fan_ctrl/ exists.

## The interface

Files under /sys/class/drm/cardN/device/gpu_od/fan_ctrl/:
- fan_curve — 5 anchors, index 0-4
- fan_zero_rpm_enable (default 1), fan_zero_rpm_stop_temperature (default ~50C)
- fan_minimum_pwm (default 15), fan_target_temperature
- acoustic_target_rpm_threshold / acoustic_limit_rpm_threshold (acoustic limit caps max RPM)

fan_curve semantics: temperatures are HOTSPOT/junction (allowed range ~25-100C), speeds are percent (15-100). Curve temps run ~10-12C above edge temp.

```sh
# read: shows OD_FAN_CURVE table + OD_RANGE
cat .../fan_curve
# write: one anchor per write, then commit
printf '0 40 15\n' > fan_curve
printf '1 55 25\n' > fan_curve
printf '2 65 40\n' > fan_curve
printf '3 80 70\n' > fan_curve
printf '4 95 100\n' > fan_curve
printf 'c\n' > fan_curve   # commit - implicitly switches PMFW from auto to manual-curve mode
# revert to stock vBIOS curve:  printf 'r\n' > fan_curve
```

## Pitfalls

- The DEFAULT manual-curve table reads as all zeros (0C 0%). This is a known shipping bug shape on RDNA3 cards: if such a curve is active the fan never spins, even under load. Never leave zeros committed — always write all 5 anchors with sane values before commit.
- The curve is VOLATILE: PMFW resets to the vBIOS curve at every boot. Persist it with a systemd oneshot (Type=oneshot, Restart=on-failure, RestartSec=5) that rewrites the anchors, or the setting silently reverts.
- Zero-RPM stays active even with a custom curve (kernel 6.13+ exposes the toggle): fans remain off below the zero-RPM stop temperature regardless of anchor 0. Set fan_zero_rpm_stop_temperature / fan_zero_rpm_enable explicitly if the low end of the curve matters.
- Acoustic limit (default = fan max RPM, e.g. 3300) caps the curve; if the fan never exceeds some RPM, check acoustic_limit_rpm_threshold before assuming the curve is wrong.
- Find the card by PCI BDF glob, not cardN index: drm card numbers shift when GPUs are added (e.g. installing a second GPU renumbers). `/sys/bus/pci/devices/<BDF>/drm/card*` is stable.

## Verification

- After apply: cat fan_curve shows the 5 non-zero anchors.
- End-to-end: load the GPU until junction passes the zero-RPM stop temp and watch fan1_input climb in `sensors`. Junction ~= edge + 10-12C; keep full speed ~15C under the junction crit (110C).
- `echo r > fan_curve` returns the card to stock behavior instantly; a reboot also does (curve is volatile).

## GUI alternative

LACT (repo package `lact` on CachyOS; daemon lactd) wraps this exact interface: per-GPU curve editor, zero-RPM toggle, power cap, and re-applies at boot. Use it when the user prefers a GUI/daemon over a script; the direct sysfs route is equivalent and lighter.
