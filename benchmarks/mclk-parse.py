#!/usr/bin/env python3
"""Parse the Vega10 MCLK dependency table from a pp_table dump and show the OC headroom.
Record (7 bytes): ULONG ulMemClk (10 kHz units), UCHAR ucVddInd, ucVddMemInd, ucVddciInd."""
import struct, sys

path = sys.argv[1] if len(sys.argv) > 1 else "/home/jamesontb/benchmarks/pp_table-170w.bin"
d = open(path, "rb").read()
off = struct.unpack_from("<H", d, 56)[0]          # usMclkDependencyTableOffset
print(f"file={path}  table @{off}  rev={d[off]}  entries={d[off+1]}")

p = off + 2
best = None
for i in range(d[off + 1]):
    rec = d[p:p+7]
    clk = struct.unpack_from("<I", rec, 0)[0] / 100.0     # 10 kHz -> MHz
    vdd_soc, vdd_mem, vdd_ci = rec[4], rec[5], rec[6]
    print(f"  [{i}] @{p:3d}  {clk:7.1f} MHz   vddInd={vdd_soc} vddMemInd={vdd_mem} vddciInd={vdd_ci}")
    if best is None or clk > best[1]: best = (p, clk)
    p += 7
print(f"\n  highest state: {best[1]:.0f} MHz at byte {best[0]} (ulMemClk field = 4-byte LE)")

# also show the voltage lookup tables so we know what indices exist
for name, o_off in (("VddmemLookupTableOffset", 64), ("VddciLookupTableOffset", 76)):
    o = struct.unpack_from("<H", d, o_off)[0]
    n = d[o + 1] if 0 < o < len(d) - 2 else 0
    print(f"  {name} @{o}: entries={n}", end="")
    if 0 < o < len(d) - 2 and n:
        vals = [struct.unpack_from("<H", d, o + 2 + 2*i)[0] for i in range(min(n, 8))]
        print(f"  first mV values: {vals}")
    else:
        print()
