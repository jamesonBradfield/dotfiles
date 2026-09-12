#!/usr/bin/env python3
"""Raise the MI25 power limit at RUNTIME via /sys pp_table (no vBIOS flash).
Patches ATOM_Vega10_PowerTune_Table.usSocketPowerLimit (+Battery/Small) in the
card's own PowerPlay table and writes it back; amdgpu re-inits the hwmgr against
the new table. Reverts on reboot; thermal limits are left untouched.
Run: sudo python3 mi25-ppt-limit.py [watts]     (default 170, the WX9100 value)"""
import struct, subprocess, sys, os, time

DEV = "/sys/class/drm/card1/device"
TABLE = f"{DEV}/pp_table"
BACKUP = "/mnt/newvolume/mi25-firmware/pp_table-stock.bin"
TARGET = int(sys.argv[1]) if len(sys.argv) > 1 else 170
OFFS = (594, 596, 598)          # usSocketPowerLimit / usBatteryPowerLimit / usSmallPowerLimit
EXPECT_OLD = 110

def read(f):
    with open(f, "rb") as fh: return fh.read()

def u16(b, o): return struct.unpack_from("<H", b, o)[0]

def show_cap():
    for p in (f"{DEV}/hwmon/hwmon1/power1_cap", f"{DEV}/hwmon/hwmon2/power1_cap"):
        try: return int(open(p).read().strip()) // 1000000
        except Exception: pass
    return None

if os.geteuid() != 0:
    sys.exit("must run as root")

old = read(TABLE)
print(f"read pp_table: {len(old)} bytes  (power1_cap = {show_cap()} W)")
vals = [u16(old, o) for o in OFFS]
print(f"fields at {OFFS} = {vals}")
if not all(v == EXPECT_OLD for v in vals):
    sys.exit(f"REFUSING: expected {EXPECT_OLD} W at {OFFS}, got {vals} - table layout changed, do not patch blind")

os.makedirs(os.path.dirname(BACKUP), exist_ok=True)
with open(BACKUP, "wb") as fh: fh.write(old)
print(f"backup -> {BACKUP}")

new = bytearray(old)
for o in OFFS:
    struct.pack_into("<H", new, o, TARGET)
with open("/tmp/pp_table-patched.bin", "wb") as fh: fh.write(new)
print(f"patched {OFFS} -> {TARGET} W  (/tmp/pp_table-patched.bin)")

# write back (must be <= soft_pp_table_size; we write the exact table size)
with open(TABLE, "wb") as fh:
    fh.write(bytes(new))
print("write done; waiting for hwmgr re-init...")
time.sleep(5)

cap = show_cap()
after = read(TABLE)
print(f"after: power1_cap = {cap} W   fields = {[u16(after, o) for o in OFFS]}")
if cap and cap >= TARGET - 5:
    print(f"\nSUCCESS: cap raised to ~{cap} W at runtime (no flash).")
    print("Verify clocks under load, then benchmark. Revert = reboot, or:")
    print(f"  sudo cp {BACKUP} {TABLE}")
else:
    print(f"\nNOT APPLIED (cap still {cap} W). The SMU may reject limits above the ROM max;")
    print("in that case the vBIOS route is required. Table left patched but ineffective;")
    print(f"revert with:  sudo cp {BACKUP} {TABLE}")
