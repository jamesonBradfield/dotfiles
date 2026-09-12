#!/usr/bin/env python3
"""Dump architecture-defining metadata + tensor-shape evidence for a GGUF (dense vs MoE)."""
import struct, sys

T_U8,T_I8,T_U16,T_I16,T_U32,T_I32,T_F32,T_BOOL,T_STR,T_ARR,T_U64,T_I64,T_F64 = range(13)

def load(path):
    f = open(path, 'rb')
    magic, ver, n_tensors, n_kv = struct.unpack('<IIQQ', f.read(24))
    def rstr():
        n = struct.unpack('<Q', f.read(8))[0]
        return f.read(n).decode('utf-8', 'replace')
    def rval(t):
        if t == T_STR:  return rstr()
        if t == T_U8:   return struct.unpack('<B', f.read(1))[0]
        if t == T_I8:   return struct.unpack('<b', f.read(1))[0]
        if t == T_U16:  return struct.unpack('<H', f.read(2))[0]
        if t == T_I16:  return struct.unpack('<h', f.read(2))[0]
        if t == T_U32:  return struct.unpack('<I', f.read(4))[0]
        if t == T_I32:  return struct.unpack('<i', f.read(4))[0]
        if t == T_F32:  return struct.unpack('<f', f.read(4))[0]
        if t == T_U64:  return struct.unpack('<Q', f.read(8))[0]
        if t == T_I64:  return struct.unpack('<q', f.read(8))[0]
        if t == T_F64:  return struct.unpack('<d', f.read(8))[0]
        if t == T_BOOL: return bool(struct.unpack('<B', f.read(1))[0])
        if t == T_ARR:
            at = struct.unpack('<I', f.read(4))[0]
            n = struct.unpack('<Q', f.read(8))[0]
            vals = [rval(at) for _ in range(n)]      # MUST consume all n elements
            return vals[:8] + (['...'] if n > 8 else [])
        raise ValueError(f'type {t}')
    kv = {}
    for _ in range(n_kv):
        k = rstr()
        t = struct.unpack('<I', f.read(4))[0]
        kv[k] = rval(t)
    names = []
    for _ in range(n_tensors):
        names.append(rstr())
        n_dims = struct.unpack('<I', f.read(4))[0]          # n_dims
        for _d in range(n_dims):                            # dims[n_dims]
            struct.unpack('<Q', f.read(8))[0]
        struct.unpack('<I', f.read(4))[0]                   # ggml type
        struct.unpack('<Q', f.read(8))[0]                   # offset
    return ver, n_tensors, kv, names

for path in sys.argv[1:]:
    ver, n_tensors, kv, names = load(path)
    arch = kv.get('general.architecture', '?')
    exps = [n for n in names if '_exps' in n]
    print(f'\n=== {path.split("/")[-1]}')
    print(f'  file: {path}')
    print(f'  arch={arch}  layers={kv.get(f"{arch}.block_count")}  tensors={n_tensors}  kv={len(kv)}')
    for k in sorted(kv):
        if any(s in k for s in ('expert', 'arch', 'param', 'size_label', 'n_ff', 'embedding_length')):
            print(f'    {k} = {kv[k]}')
    print(f'  expert tensors (_exps): {len(exps)}  e.g. {exps[:2]}')
    print(f'  VERDICT: {"MoE" if exps else "DENSE"}')
