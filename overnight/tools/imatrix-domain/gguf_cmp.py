import struct, sys, hashlib
from collections import Counter

# GGUF tensor type ids -> names (subset)
TT = {
 0:"F32",1:"F16",2:"Q4_0",3:"Q4_1",6:"Q5_0",7:"Q5_1",8:"Q8_0",9:"Q8_1",
 10:"Q2_K",11:"Q3_K",12:"Q4_K",13:"Q5_K",14:"Q6_K",15:"Q8_K",
 16:"IQ2_XXS",17:"IQ2_XS",18:"IQ3_XXS",19:"IQ1_S",20:"IQ4_NL",21:"IQ3_S",
 22:"IQ2_S",23:"IQ4_XS",24:"I8",25:"I16",26:"I32",27:"I64",28:"F64",
 29:"IQ1_M",30:"BF16",34:"TQ1_0",35:"TQ2_0",39:"MXFP4",
}

def read(path, verbose=False):
    f = open(path,'rb')
    magic, version, n_tensors, n_kv = struct.unpack('<IIQQ', f.read(24))
    def rd_str():
        (n,) = struct.unpack('<Q', f.read(8)); return f.read(n).decode('utf-8','replace')
    def rd_val(t):
        if t in (0,1): return struct.unpack('<b', f.read(1))[0]
        if t in (2,3): return struct.unpack('<h', f.read(2))[0]
        if t in (4,5): return struct.unpack('<i', f.read(4))[0]
        if t == 6: return struct.unpack('<f', f.read(4))[0]
        if t == 7: return struct.unpack('<?', f.read(1))[0]
        if t == 8: return rd_str()
        if t == 9:
            (at,) = struct.unpack('<I', f.read(4)); (an,) = struct.unpack('<Q', f.read(8))
            return [rd_val(at) for _ in range(an)]
        if t == 10: return struct.unpack('<Q', f.read(8))[0]
        if t == 11: return struct.unpack('<q', f.read(8))[0]
        if t == 12: return struct.unpack('<d', f.read(8))[0]
        raise ValueError(t)
    kv = {}
    for _ in range(n_kv):
        k = rd_str(); (vt,) = struct.unpack('<I', f.read(4)); kv[k] = rd_val(vt)
    tens = {}
    for _ in range(n_tensors):
        name = rd_str()
        (nd,) = struct.unpack('<I', f.read(4))
        dims = struct.unpack('<%dQ'%nd, f.read(8*nd))
        (tt,) = struct.unpack('<I', f.read(4)); (off,) = struct.unpack('<Q', f.read(8))
        tens[name] = (dims, tt)
    f.close()
    return kv, tens

def summarize(path):
    kv, tens = read(path)
    hist = Counter(TT.get(t, f"type{t}") for (_d,t) in tens.values())
    print(f"\n### {path}")
    print("n_tensors=", len(tens))
    print("type_hist=", dict(sorted(hist.items(), key=lambda x:-x[1])))
    for k in ("general.name","general.file_type","quantize.imatrix.file","quantize.imatrix.dataset",
              "quantize.imatrix.entries_count","quantize.imatrix.chunks_count","tokenizer.chat_template"):
        if k in kv:
            v = str(kv[k]); print(f"KV {k} = {v[:120]}{'...' if len(v)>120 else ''}")
    return kv, tens

def tensordiff(pa, pb):
    _, a = read(pa); _, b = read(pb)
    print(f"\n### DIFF {pa}\n###   vs {pb}")
    ka, kb = set(a), set(b)
    print("tensors_only_in_A=", len(ka-kb), "tensors_only_in_B=", len(kb-ka))
    diffs = [(n, a[n][1], b[n][1]) for n in sorted(ka & kb) if a[n][1] != b[n][1]]
    print("n_type_differences=", len(diffs))
    for n, ta, tb in diffs[:40]:
        print(f"  {n}: {TT.get(ta,ta)} -> {TT.get(tb,tb)}")
    shp = [(n, a[n][0], b[n][0]) for n in sorted(ka & kb) if a[n][0] != b[n][0]]
    print("n_shape_differences=", len(shp))

if __name__ == "__main__":
    if sys.argv[1] == "diff":
        tensordiff(sys.argv[2], sys.argv[3])
    else:
        for p in sys.argv[1:]:
            summarize(p)
