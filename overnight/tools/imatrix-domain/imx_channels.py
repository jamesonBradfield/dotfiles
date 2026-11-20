import struct, sys, statistics, re

def load_imatrix(path):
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
        tens[name] = (dims, tt, off)
    data_start = (f.tell() + 31)//32*32
    return f, kv, tens, data_start

f, kv, tens, data_start = load_imatrix(sys.argv[1])

def get(base):
    dims, tt, off = tens[base + ".in_sum2"]
    n = 1
    for d in dims: n *= d
    f.seek(data_start + off)
    vals = list(struct.unpack('<%df' % n, f.read(4*n)))
    cdims, ctt, coff = tens[base + ".counts"]
    cn = 1
    for d in cdims: cn *= d
    f.seek(data_start + coff)
    c = struct.unpack('<%df' % cn, f.read(4*cn))[0]
    return [v/c for v in vals]

tops = {}
for L in range(36):
    b = f"blk.{L}.ffn_down.weight"
    if b + ".in_sum2" not in tens:
        continue
    v = get(b)
    order = sorted(range(len(v)), key=lambda i: -v[i])[:8]
    tops[L] = set(order)
    if L % 6 == 0 or L == 35:
        print(f"blk.{L:2d}.ffn_down top8 channels: {order}")

# Jaccard overlap of top-8 sets between adjacent layers and vs layer 0
import itertools
sets = [tops[L] for L in sorted(tops)]
jac_all = []
for a, b in itertools.combinations(sets, 2):
    inter = len(a & b); uni = len(a | b)
    jac_all.append(inter/uni)
print(f"\npairwise Jaccard of top-8 ffn_down channel sets: mean={statistics.fmean(jac_all):.3f} max={max(jac_all):.3f} min={min(jac_all):.3f}")
uni = set().union(*sets)
print(f"channels appearing in ANY layer's top-8: {len(uni)} of 10240 = {100*len(uni)/10240:.1f}%")
inter = set.intersection(*sets)
print(f"channels in ALL 36 layers' top-8: {len(inter)} -> {sorted(inter)[:12]}")

# same for attn_qkv (2560 wide)
tops2 = {}
for L in range(36):
    b = f"blk.{L}.attn_qkv.weight"
    if b + ".in_sum2" not in tens: continue
    v = get(b)
    tops2[L] = set(sorted(range(len(v)), key=lambda i: -v[i])[:8])
s2 = [tops2[L] for L in sorted(tops2)]
j2 = [len(a&b)/len(a|b) for a,b in itertools.combinations(s2,2)]
print(f"attn_qkv top-8 pairwise Jaccard: mean={statistics.fmean(j2):.3f}")
uni2 = set().union(*s2); inter2 = set.intersection(*s2)
print(f"attn_qkv channels in ANY top-8: {len(uni2)}/2560 = {100*len(uni2)/2560:.1f}%; in ALL: {len(inter2)}")
