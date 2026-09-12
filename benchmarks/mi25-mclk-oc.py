#!/usr/bin/env python3
"""Memory (MCLK) overclock for the MI25 via runtime pp_table patch - reversible, no flash.
Raises the top MCLK dependency state and gives it one voltage step of margin.
Usage: sudo python3 mi25-mclk-oc.py [MHz] [vdd_ind]      (defaults: 1000 MHz, vdd 6)
Note: HBM/VDDCI rails are single-entry (1350/900 mV) so this is a PLL-ratio OC; keep it modest."""
import os, shutil, struct, subprocess, sys, time

DEV = "/sys/class/drm/card1/device"
TABLE = f"{DEV}/pp_table"
STOCK = "/mnt/newvolume/mi25-firmware/pp_table-stock.bin"
BACK = "/mnt/newvolume/mi25-firmware/pp_table-170w.bin"
TARGET = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
VDD = int(sys.argv[2]) if len(sys.argv) > 2 else 6
MCLK_OFF = 56
REC = 7

if os.geteuid() != 0: sys.exit("run as root")

cur = bytearray(open(TABLE, "rb").read())
off = struct.unpack_from("<H", cur, MCLK_OFF)[0]
n = cur[off + 1]
p_top = off + 2 + (n - 1) * REC
old_mhz = struct.unpack_from("<I", cur, p_top)[0] / 100.0
old_vdd = cur[p_top + 4]
print(f"pp_table {len(cur)} B | MCLK table @{off} entries={n} | top state: {old_mhz:.0f} MHz vddInd={old_vdd}")
if abs(old_mhz - 945) > 1:
    sys.exit(f"REFUSING: expected top MCLK 945 MHz, found {old_mhz:.0f} - layout changed")

# keep a pre-OC copy of the current (170 W) table
shutil.copyfile(TABLE, "/home/jamesontb/benchmarks/pp_table-pre-mclkoc.bin")

new = bytearray(cur)
struct.pack_into("<I", new, p_top, int(TARGET * 100))     # MHz -> 10 kHz units
new[p_top + 4] = VDD
with open("/tmp/pp_table-mclk.bin", "wb") as fh: fh.write(new)

with open(TABLE, "wb") as fh: fh.write(bytes(new))
print(f"applied: top MCLK {old_mhz:.0f} -> {TARGET} MHz, vddInd {old_vdd} -> {VDD}")
time.sleep(4)

chk = open(TABLE, "rb").read()
o2 = struct.unpack_from("<H", chk, MCLK_OFF)[0]
q = o2 + 2 + (chk[o2 + 1] - 1) * REC
print(f"readback: top MCLK {struct.unpack_from('<I', chk, q)[0]/100:.0f} MHz vddInd={chk[q+4]}")
print("\nOD range now:")
try:
    for line in open(f"{DEV}/pp_od_clk_voltage").read().splitlines():
        if line.startswith("MCLK") and ":" in line: print("  " + line)
except Exception as e: print("  (read failed)", e)
print("""
NEXT - this is also a DIAGNOSTIC that separates two competing theories:
  1. bandwidth-bound test : Q8 dense 9B (baseline ~25.4 t/s) - should scale with MCLK if
                            the card is genuinely bandwidth-limited
  2. transaction-bound test: FP4 dense 9B (baseline ~35.4 t/s) - if THIS is flat while (1)
                            scales, the 4-bit path is transaction-bound and the kernel is the fix
  Watch for: hangs, wrong/garbage output, or 'GPU reset' in dmesg. Revert instantly with:
     sudo cp /home/jamesontb/benchmarks/pp_table-170w.bin /sys/class/drm/card1/device/pp_table
  (full stock table: /mnt/newvolume/mi25-firmware/pp_table-stock.bin - 110 W + 945 MHz)
  Reboot always restores the vBIOS table.""")
