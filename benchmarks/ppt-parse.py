#!/usr/bin/env python3
"""Parse an amdgpu pp_table dump for Vega10 (ATOM_Vega10_POWERPLAYTABLE, packed).
Prints the header fields and follows usPowerTuneTableOffset to the PowerTune table
(usSocketPowerLimit / usTdcLimit / thermal limits) - the fields behind power1_cap."""
import struct, sys

path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/pp_table-stock.bin"
d = open(path, "rb").read()
print(f"file {path}: {len(d)} bytes")

def u8(o):  return d[o]
def u16(o): return struct.unpack_from("<H", d, o)[0]
def u32(o): return struct.unpack_from("<I", d, o)[0]

# ATOM_Vega10_POWERPLAYTABLE, packed field offsets
F = [
    ("sHeader.usStructureSize",        "u16", 0),
    ("sHeader.ucTableFormatRevision",  "u8",  2),
    ("sHeader.ucTableContentRevision", "u8",  3),
    ("ucTableRevision",                "u8",  4),
    ("usTableSize",                    "u16", 5),
    ("ulGoldenPPID",                   "u32", 7),
    ("ulGoldenRevision",               "u32", 11),
    ("usFormatID",                     "u16", 15),
    ("ulPlatformCaps",                 "u32", 17),
    ("ulMaxODEngineClock",             "u32", 21),
    ("ulMaxODMemoryClock",             "u32", 25),
    ("usPowerControlLimit",            "u16", 29),
    ("usStateArrayOffset",             "u16", 48),
    ("usFanTableOffset",               "u16", 50),
    ("usThermalControllerOffset",      "u16", 52),
    ("usSocclkDependencyTableOffset",  "u16", 54),
    ("usMclkDependencyTableOffset",    "u16", 56),
    ("usGfxclkDependencyTableOffset",  "u16", 58),
    ("usDcefclkDependencyTableOffset", "u16", 60),
    ("usVddcLookupTableOffset",        "u16", 62),
    ("usMMDependencyTableOffset",      "u16", 66),
    ("usVCEStateTableOffset",          "u16", 68),
    ("usPowerTuneTableOffset",         "u16", 72),
    ("usHardLimitTableOffset",         "u16", 74),
    ("usVddciLookupTableOffset",       "u16", 76),
    ("usPCIETableOffset",              "u16", 78),
]
GET = {"u8": u8, "u16": u16, "u32": u32}
print("\n--- header fields")
for name, kind, off in F:
    if off + (1 if kind == "u8" else 2 if kind == "u16" else 4) <= len(d):
        print(f"  {name:34s} @{off:3d} = {GET[kind](off)}")

pt = u16(72)
print(f"\n--- PowerTune table at offset {pt}")
if 0 < pt < len(d) - 4:
    fields = [("ucRevId","u8"),("usSocketPowerLimit","u16"),("usBatteryPowerLimit","u16"),
              ("usSmallPowerLimit","u16"),("usTdcLimit","u16"),("usEdcLimit","u16"),
              ("usSoftwareShutdownTemp","u16"),("usTemperatureLimitHotSpot","u16"),
              ("usTemperatureLimitLiquid1","u16"),("usTemperatureLimitLiquid2","u16"),
              ("usTemperatureLimitHBM","u16"),("usTemperatureLimitVrSoc","u16"),
              ("usTemperatureLimitVrMem","u16"),("usTemperatureLimitPlx","u16"),
              ("usLoadLineResistance","u16"),("usTemperatureLimitTedge","u16")]
    o = pt
    for name, kind in fields:
        if o + (1 if kind == "u8" else 2) > len(d): break
        print(f"  {name:28s} @{o:3d} = {GET[kind](o)}")
        o += 1 if kind == "u8" else 2
else:
    print("  (offset out of range - struct packing assumption may be wrong)")

print("\n--- sanity: where do the values 110 / 170 / 220 appear (LE u16)?")
for v in (110, 170, 220, 100, 300):
    hits = [i for i in range(len(d)-1) if d[i] | (d[i+1] << 8) == v]
    print(f"  {v:4d} W -> byte offsets {hits}")
