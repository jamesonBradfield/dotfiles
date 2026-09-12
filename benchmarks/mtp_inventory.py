#!/usr/bin/env python3
"""MTP (multi-token-prediction / nextn) head inventory across GGUF files.

Reads only the GGUF metadata + tensor-name table, so it is fast even on 19 GB files.
A working MTP head needs the four nextn tensors (eh_proj, enorm, hnorm, shared_head_norm);
metadata that declares nextn layers while the tensors are absent is the known broken pattern
(loads fine, no speculation possible).
"""
import glob, os, struct, sys

def scan(path):
    try:
        with open(path, 'rb') as f:
            magic, ver, n_tensors, n_kv = struct.unpack('<IIQQ', f.read(24))
            if magic != 0x46554747:
                return None
            def rstr():
                n = struct.unpack('<Q', f.read(8))[0]
                return f.read(n).decode('utf-8', 'replace')
            def skip_val(t):
                T_STR, T_ARR = 8, 9
                if t == T_STR:
                    rstr(); return
                if t == T_ARR:
                    at = struct.unpack('<I', f.read(4))[0]
                    n = struct.unpack('<Q', f.read(8))[0]
                    for _ in range(n):
                        if at == T_STR:
                            rstr()
                        else:
                            skip_val(at) if at == T_ARR else f.read({0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}.get(at,1))
                    return
                f.read({0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}.get(t,1))
            kv = {}
            for _ in range(n_kv):
                k = rstr(); t = struct.unpack('<I', f.read(4))[0]
                if k.endswith(('architecture', 'block_count', 'expert_count', 'expert_used_count')):
                    if t == T_STR if False else t == 8:
                        kv[k] = rstr()
                    else:
                        b = {4:4,5:4,10:8,11:8}.get(t,4); kv[k] = struct.unpack('<I' if b==4 else '<Q', f.read(b))[0]
                else:
                    skip_val(t)
            nextn, names = [], []
            for _ in range(n_tensors):
                n = rstr(); names.append(n)
                nd = struct.unpack('<I', f.read(4))[0]
                f.read(8 * nd); f.read(4); f.read(8)
            nextn = [n for n in names if '.nextn.' in n]
            arch = next(kv.get(k) for k in kv if k.endswith('architecture')) or '?'
            return {'arch': arch, 'tensors': n_tensors, 'nextn': len(nextn),
                    'nextn_names': nextn, 'block_count': kv.get(f'{arch}.block_count'),
                    'expert_count': kv.get(f'{arch}.expert_count'),
                    'expert_used': kv.get(f'{arch}.expert_used_count')}
    except Exception as e:
        return {'error': f'{type(e).__name__}: {str(e)[:60]}'}

dirs = sys.argv[1:] or ['/mnt/nvme/models', '/mnt/newvolume/models', '/mnt/ai/models',
                        os.path.expanduser('~/Downloads')]
files = []
for d in dirs:
    files += glob.glob(os.path.join(d, '**', '*.gguf'), recursive=True)
seen, uniq = set(), []
for f in files:
    r = os.path.realpath(f)
    if r not in seen:
        seen.add(r); uniq.append(f)

print(f"  scanning {len(uniq)} GGUFs for MTP heads (metadata + tensor names only)\n")
print(f"  {'file':58} {'arch':10} {'L':>3} {'tens':>5} {'nextn':>6}  verdict")
for f in sorted(uniq, key=lambda x: os.path.basename(x).lower()):
    r = scan(f)
    if not r or 'error' in r:
        print(f"  {os.path.basename(f)[:58]:58} {'-':10} {'-':>3} {'-':>5} {'-':>6}  {r.get('error') if r else 'bad magic'}")
        continue
    v = 'MTP head OK' if r['nextn'] >= 4 else ('DECLARED but MISSING -> broken' if r['nextn'] == 0 and 'mtp' in os.path.basename(f).lower() else 'no MTP head')
    print(f"  {os.path.basename(f)[:58]:58} {str(r['arch'])[:10]:10} {str(r['block_count'] or '-'):>3} "
          f"{r['tensors']:>5} {r['nextn']:>6}  {v}")
