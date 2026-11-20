import struct, sys, hashlib

def load(path):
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
    end_infos = f.tell()
    data_start = (end_infos + 31) // 32 * 32
    return f, kv, tens, data_start

def data_hash(f, tens, data_start, names):
    out = {}
    for n in names:
        dims, tt, off = tens[n]
        # hash a bounded slice: first 64 KiB at that tensor's data offset
        f.seek(data_start + off)
        out[n] = hashlib.sha256(f.read(65536)).hexdigest()[:16]
    f2 = None
    return out

pa, pb = sys.argv[1], sys.argv[2]
fa, kva, ta, dsa = load(pa)
fb, kvb, tb, dsb = load(pb)
print("A:", pa); print("B:", pb)
print("data_start A/B:", dsa, dsb)
print("offsets identical:", all(ta[n][2] == tb[n][2] for n in ta if n in tb))
names = sorted(ta)[:6] + sorted(ta)[-4:]
ha = data_hash(fa, ta, dsa, names)
hb = data_hash(fb, tb, dsb, names)
same = 0
for n in names:
    eq = ha[n] == hb[n]
    same += eq
    print(f"  {n:45s} {'SAME' if eq else 'DIFF'} {ha[n]} {hb[n]}")
print(f"identical_slices={same}/{len(names)}")
kvdiff = {k for k in set(kva)|set(kvb) if kva.get(k) != kvb.get(k)}
print("metadata keys that differ:", sorted(kvdiff))
