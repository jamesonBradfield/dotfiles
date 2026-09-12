#!/usr/bin/env python3
"""Compare MTP metadata vs actual MTP tensors in three files:
  BAD  = Qwen3.6-35B-A3B-MTP-Q2_0_ROCMFPX   (fails to load)
  KAT  = KAT-Coder-V2.5-Dev-MTP-ROCMFP4_FAST (loads + runs)
  TIEL = Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS   (loads + runs)
"""
import struct, re, collections

def rd(f, fmt):
    return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]

def skip_kv(f, vt):
    if vt == 8:
        n = rd(f, "<Q"); f.read(n)
    elif vt == 9:
        et = rd(f, "<I"); n = rd(f, "<Q")
        for _ in range(n): skip_kv(f, et)
    else:
        f.read({0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}.get(vt,0))

def inspect(path, label):
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF": print(f"{label}: not GGUF"); return
        ver = rd(f, "<I"); nt = rd(f, "<Q"); nkv = rd(f, "<Q")
        kv = {}
        for _ in range(nkv):
            kl = rd(f, "<Q"); k = f.read(kl).decode(errors="replace")
            vt = rd(f, "<I")
            if vt in (4,5,10,11,2,3,0,1,6,12):
                raw = f.read({0:1,1:1,2:2,3:2,4:4,5:4,6:4,10:8,11:8,12:8}[vt]); kv[k] = raw.hex()
            elif vt == 7:
                kv[k] = rd(f, "<?")
            elif vt == 8:
                n = rd(f, "<Q"); kv[k] = f.read(n).decode(errors="replace")[:48]
            else:
                start = f.tell(); skip_kv(f, vt); kv[k] = f"<{f.tell()-start}B>"
        names = []
        for _ in range(nt):
            nl = rd(f, "<Q"); names.append(f.read(nl).decode(errors="replace"))
            nd = rd(f, "<I")
            for _ in range(nd): rd(f, "<Q")
            rd(f, "<I"); rd(f, "<Q")
    mtp_kv = {k: v for k, v in kv.items() if re.search(r"mtp|nextn|block_count|n_layer|\.head", k, re.I)}
    mtp_t = [n for n in names if re.search(r"nextn|mtp|eh_proj|hnorm|enorm|shared_head", n)]
    print(f"\n=== {label}")
    print(f"  n_tensors={nt}  n_kv={nkv}")
    print(f"  MTP-ish metadata: {mtp_kv}")
    print(f"  MTP tensors found: {len(mtp_t)}  {mtp_t[:4]}")
    print(f"  sample tensor names: {names[:3]} ... {names[-3:]}")

inspect("/mnt/newvolume/models/rocmfp4/Qwen3.6-35B-A3B-MTP-Q2_0_ROCMFPX.gguf", "BAD (fails to load)")
inspect("/mnt/newvolume/models/rocmfp4/KAT-Coder-V2.5-Dev-MTP-ROCMFP4_FAST.gguf", "KAT (loads)")
inspect("/home/jamesontb/Downloads/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf", "TIEL (loads)")
