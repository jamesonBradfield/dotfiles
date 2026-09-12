#!/usr/bin/env python3
"""Reverse CoolerControl's device-UID formula from known (device, uid) pairs, then apply it
to the two amdgpu devices to learn which UID is the MI25 (06:00.0) vs the 7700XT (0a:00.0)."""
import hashlib, itertools

KNOWN = {
    "nct6798": dict(
        uid="00a4da18625f56275c89e2fcd25a83c08c5ad3326452fa7e252fcc8a89c92493",
        name="nct6798", chip="nct6798-isa-0290",
        locations=["/sys/class/hwmon/hwmon3", "/sys/devices/platform/nct6775.656", "platform:nct6775"],
    ),
    "nvme": dict(
        uid="4693df7067962926a4a757874cbf4a99ca1ab406b5bce9d8c47a542bc76c10f5",
        name="nvme", chip="nvme-pci-0100",
        locations=["/sys/class/hwmon/hwmon0", "/sys/devices/pci0000:00/0000:00:01.1/0000:01:00.0/nvme/nvme0"],
    ),
    "cpu": dict(
        uid="493d3808155f2e271d9fa420bdc778631ee43f6c01244088874f5305d331a4cb",
        name="AMD Ryzen 9 5900XT 16-Core Processor", chip=None,
        locations=["/sys/class/hwmon/hwmon4", "/sys/devices/pci0000:00/0000:00:18.3",
                   "pci:v00001022d00001443sv00000000sd00000000bc06sc00i00"],
    ),
}

# candidate string builders: given a device dict, produce strings to hash
def cands(d):
    out = {}
    n, chip, locs = d["name"], d.get("chip"), d["locations"]
    parts = {
        "name": n, "chip": chip or "", "loc0": locs[0], "loc1": locs[1] if len(locs) > 1 else "",
        "loc2": locs[2] if len(locs) > 2 else "", "locs": "".join(locs),
        "locs_sp": " ".join(locs), "locs_nl": "\n".join(locs), "locs_comma": ",".join(locs),
        "name_locs": n + "".join(locs), "chip_locs": (chip or "") + "".join(locs),
        "name_chip": n + (chip or ""), "name_chip_locs": n + (chip or "") + "".join(locs),
        "loc1_only": locs[1] if len(locs) > 1 else "",
    }
    for k, v in parts.items():
        if v:
            out[k] = v
    return out

def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()

# find a template that reproduces all KNOWN uids
hits = []
keys = sorted(cands(KNOWN["nct6798"]).keys())
for k in keys:
    ok = True
    for dev, info in KNOWN.items():
        c = cands(info).get(k)
        if not c or sha(c) != info["uid"]:
            ok = False
            break
    if ok:
        hits.append(k)
    else:
        # check individually how many match
        m = sum(1 for dev, info in KNOWN.items() if cands(info).get(k) and sha(cands(info)[k]) == info["uid"])
        if m >= 2:
            hits.append(f"{k} (partial {m}/3)")
print("templates reproducing known UIDs:", hits or "NONE — fall back to live identification")

if hits:
    tmpl = hits[0].split(" ")[0]
    print(f"using template: {tmpl}")
    GPUS = {
        "hwmon1 / PCI 0000:06:00.0 (MI25)": dict(
            name="amdgpu", chip=None,
            locations=["/sys/class/hwmon/hwmon1",
                       "/sys/devices/pci0000:00/0000:00:01.2/0000:02:00.2/0000:03:00.0/0000:04:00.0/0000:05:00.0/0000:06:00.0",
                       "pci:v00001002d00006860sv00001002sd00000c35bc03sc00i00"]),
        "hwmon2 / PCI 0000:0a:00.0 (7700 XT)": dict(
            name="amdgpu", chip=None,
            locations=["/sys/class/hwmon/hwmon2",
                       "/sys/devices/pci0000:00/0000:00:03.1/0000:08:00.0/0000:09:00.0/0000:0a:00.0",
                       "pci:v00001002d0000747Esv00001EAEsd0000780Abc03sc00i00"]),
    }
    U1 = "75fa81d6de0284688f71b6740b8dfd298b05dbf063cdffbcb87b7cd4635cc9a8"
    U2 = "e37728b38c3ecf77f6bf7a2e996d4fda0411a9fb45375058062ada74d4d01c24"
    for label, dev in GPUS.items():
        s = cands(dev).get(tmpl)
        h = sha(s) if s else None
        which = U1 if h == U1 else (U2 if h == U2 else "NO MATCH")
        print(f"  {label}: hash={h} -> {which}")
