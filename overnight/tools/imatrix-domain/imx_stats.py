import struct, sys, statistics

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
print("KV:", {k: v for k, v in kv.items()})

rows = []
for name, (dims, tt, off) in tens.items():
    if not name.endswith(".in_sum2"):
        continue
    base = name[:-len(".in_sum2")]
    n = 1
    for d in dims: n *= d
    f.seek(data_start + off)
    vals = struct.unpack('<%df' % n, f.read(4*n))
    cnt_name = base + ".counts"
    cdims, ctt, coff = tens[cnt_name]
    cn = 1
    for d in cdims: cn *= d
    f.seek(data_start + coff)
    counts = struct.unpack('<%df' % cn, f.read(4*cn))
    rows.append((base, vals, counts[0] if cn else 0.0, n))

print("n_tensors_analyzed=", len(rows))
print("chunk_count_kv=", kv.get("imatrix.chunk_count"), "chunk_size_kv=", kv.get("imatrix.chunk_size"))

# concentration: fraction of total energy in top 1% of channels, and max/median
print(f"\n{'tensor':40s} {'dim':>5s} {'count':>9s} {'max/med':>9s} {'top1%share':>10s} {'top10ch':>10s} {'cv':>8s}")
tot_top1 = []
for base, vals, count, n in rows:
    v = [x/count if count else 0.0 for x in vals]
    v.sort()
    med = v[len(v)//2]
    mx = v[-1]
    k = max(1, len(v)//100)
    top1 = sum(v[-k:]) / sum(v) if sum(v) else 0
    tot_top1.append(top1)
    # top 10 channels share
    t10 = sum(v[-10:]) / sum(v) if sum(v) else 0
    mean = statistics.fmean(v)
    cv = (statistics.pstdev(v)/mean) if mean else 0
    if base in ("blk.0.attn_qkv.weight","blk.0.attn_output.weight","blk.0.ffn_down.weight",
                "blk.0.ffn_gate.weight","blk.0.ffn_up.weight","blk.17.ffn_down.weight",
                "blk.35.ffn_down.weight","blk.35.attn_qkv.weight","token_embd.weight","output.weight"):
        print(f"{base:40s} {n:5d} {count:9.0f} {mx/med if med else 0:9.1f} {top1*100:9.1f}% {t10*100:9.1f}% {cv:8.2f}")

print("\nMEAN top1pct energy share across all {} tensors: {:.1f}%".format(len(tot_top1), 100*statistics.fmean(tot_top1)))
print("MIN/MAX top1pct share: {:.1f}% / {:.1f}%".format(100*min(tot_top1), 100*max(tot_top1)))
# split by tensor category
import re
cat = {}
for base, vals, count, n in rows:
    v = sorted(x/count if count else 0.0 for x in vals)
    k = max(1, len(v)//100)
    s = sum(v)
    share = sum(v[-k:])/s if s else 0
    name = re.sub(r"^blk\.\d+\.", "", base)
    cat.setdefault(name, []).append(share)
print("\nper-category mean top1pct share:")
for name, shares in sorted(cat.items(), key=lambda x: -statistics.fmean(x[1])):
    print("  {:35s} n={:3d} mean={:5.1f}%  max={:5.1f}%".format(name, len(shares), 100*statistics.fmean(shares), 100*max(shares)))
