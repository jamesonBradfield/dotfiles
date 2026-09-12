#!/usr/bin/env python3
"""Minimal GGUF v3 inspector: tensor type census + truncation check.
Maps ggml type IDs using the fork's own ggml.h so custom types resolve by name."""
import struct, sys, re, collections

HDR = "/mnt/newvolume/AI/llama-rocmfpx/ggml/include/ggml.h"
TYPE_SIZES = {  # (block_size, type_size) for the types we expect to see
    "F32": (1, 4), "F16": (1, 2), "BF16": (1, 2), "Q4_0": (32, 18), "Q4_1": (32, 20),
    "Q5_0": (32, 22), "Q5_1": (32, 24), "Q8_0": (32, 34), "Q2_K": (256, 84), "Q3_K": (256, 110),
    "Q4_K": (256, 144), "Q5_K": (256, 176), "Q6_K": (256, 210), "IQ4_NL": (32, 18),
}

def type_map():
    txt = open(HDR, errors="ignore").read()
    m = {}
    for name, val in re.findall(r"GGML_TYPE_([A-Z0-9_]+)\s*=\s*(\d+)", txt):
        m[int(val)] = name
    return m

def rd(f, fmt):
    sz = struct.calcsize(fmt)
    return struct.unpack(fmt, f.read(sz))[0]

def skip_kv(f, vtype):
    if vtype == 8:   # string
        n = rd(f, "<Q"); f.read(n)
    elif vtype == 9:  # array
        et = rd(f, "<I"); n = rd(f, "<Q")
        for _ in range(n): skip_kv(f, et)
    else:
        sizes = {0:1, 1:1, 2:2, 3:2, 4:4, 5:4, 6:4, 7:1, 10:8, 11:8, 12:8}
        f.read(sizes.get(vtype, 0))

path = sys.argv[1]
tm = type_map()
with open(path, "rb") as f:
    magic = f.read(4)
    ver = rd(f, "<I"); n_tensors = rd(f, "<Q"); n_kv = rd(f, "<Q")
    print(f"{path}\n  magic={magic} version={ver} n_tensors={n_tensors} n_kv={n_kv}")
    kv = {}
    for _ in range(n_kv):
        klen = rd(f, "<Q"); key = f.read(klen).decode(errors="replace")
        vt = rd(f, "<I")
        if vt == 8:
            slen = rd(f, "<Q"); kv[key] = f.read(slen).decode(errors="replace")
        else:
            start = f.tell(); skip_kv(f, vt); kv[key] = f"<type {vt}, {f.tell()-start}B>"
    print("  arch:", kv.get("general.architecture", "?"), "| name:", kv.get("general.name", "?")[:60])
    if "split.count" in kv or "split.tensors.count" in kv:
        print("  SPLIT FILE MARKERS:", {k: v for k, v in kv.items() if "split" in k})
    tensors, maxend = [], 0
    for _ in range(n_tensors):
        nlen = rd(f, "<Q"); nm = f.read(nlen).decode(errors="replace")
        nd = rd(f, "<I"); dims = [rd(f, "<Q") for _ in range(nd)]
        tt = rd(f, "<I"); off = rd(f, "<Q")
        tensors.append((nm, dims, tt, off))
    data_start = (f.tell() + 31) // 32 * 32
    import os
    fsize = os.path.getsize(path)
    census = collections.Counter(tm.get(t[2], f"UNKNOWN({t[2]})") for t in tensors)
    print(f"  data_start={data_start:,}  file_size={fsize:,}  data_bytes={fsize-data_start:,}")
    print("  tensor types:", dict(census))
    # per-tensor byte estimate using known block sizes
    nbytes = 0; unknown = []
    for nm, dims, tt, off in tensors:
        tname = tm.get(tt, f"UNKNOWN({tt})")
        base = tname.replace("_ROCMFPX", "").replace("_ROCMFP4_FAST", "").replace("_ROCMFP4", "").replace("_ROCMI4", "")
        if base in TYPE_SIZES:
            bs, ts = TYPE_SIZES[base]; nel = 1
            for d in dims: nel *= d
            nbytes += (nel // max(bs,1)) * ts
        elif tname in ("F32","F16","BF16","F64"):
            nel = 1
            for d in dims: nel *= d
            nbytes += nel * {"F32":4,"F16":2,"BF16":2,"F64":8}[tname]
        elif tname.startswith("UNKNOWN"):
            unknown.append(tname)
        else:
            nbytes += 0; unknown.append(tname)
    print(f"  estimated tensor bytes: {nbytes:,} ({(fsize-data_start)-nbytes:+,} vs available)")
    if unknown: print("  types not sized by this script:", sorted(set(unknown)))
    if nbytes > (fsize - data_start):
        print("  >>> VERDICT: TENSORS EXCEED FILE DATA — FILE IS TRUNCATED / MISLINKED")
    else:
        print("  >>> VERDICT: tensor bytes fit within file data (no gross truncation)")
