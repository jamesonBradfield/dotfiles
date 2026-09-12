#!/usr/bin/env python3
"""Report the architecture-defining GGUF metadata: dense vs MoE, expert count, layer count, tensor census.

stdlib only, no llama.cpp needed, reads only the header. Usage:
    python3 gguf-arch.py file1.gguf [file2.gguf ...]

WHY THIS EXISTS: attributing a quant-format effect to "the model" is invalid when two files with
near-identical names are different architectures (dense Phi-4-mini vs Phi-mini-MoE). Read arch and
expert_count instead of inferring from the filename, and state the verdict in the bench notes.

GGUF header-walk gotchas, both of which desync a hand-rolled parser and raise a useless
`struct.error: unpack requires a buffer of 4 bytes` many keys later:
  * a tensor_info entry is name, n_dims(uint32), dims[n_dims] x uint64, type(uint32), offset(uint64)
    -- the dims are variable-length, so a fixed one-uint64 skip is wrong;
  * an ARRAY kv value must consume ALL n elements, even when you only want to print the first few.
"""
import struct
import sys

(T_U8, T_I8, T_U16, T_I16, T_U32, T_I32, T_F32, T_BOOL, T_STR, T_ARR, T_U64, T_I64, T_F64) = range(13)


def load(path):
    with open(path, 'rb') as f:
        _magic, ver, n_tensors, n_kv = struct.unpack('<IIQQ', f.read(24))

        def rstr():
            n = struct.unpack('<Q', f.read(8))[0]
            return f.read(n).decode('utf-8', 'replace')

        def rval(t):
            if t == T_STR:
                return rstr()
            if t == T_U8:
                return struct.unpack('<B', f.read(1))[0]
            if t == T_I8:
                return struct.unpack('<b', f.read(1))[0]
            if t == T_U16:
                return struct.unpack('<H', f.read(2))[0]
            if t == T_I16:
                return struct.unpack('<h', f.read(2))[0]
            if t == T_U32:
                return struct.unpack('<I', f.read(4))[0]
            if t == T_I32:
                return struct.unpack('<i', f.read(4))[0]
            if t == T_F32:
                return struct.unpack('<f', f.read(4))[0]
            if t == T_U64:
                return struct.unpack('<Q', f.read(8))[0]
            if t == T_I64:
                return struct.unpack('<q', f.read(8))[0]
            if t == T_F64:
                return struct.unpack('<d', f.read(8))[0]
            if t == T_BOOL:
                return bool(struct.unpack('<B', f.read(1))[0])
            if t == T_ARR:
                at = struct.unpack('<I', f.read(4))[0]
                n = struct.unpack('<Q', f.read(8))[0]
                vals = [rval(at) for _ in range(n)]      # MUST consume every element
                return vals[:8] + (['...'] if n > 8 else [])
            raise ValueError(f'unhandled gguf value type {t}')

        kv = {}
        for _ in range(n_kv):
            key = rstr()
            kv[key] = rval(struct.unpack('<I', f.read(4))[0])

        names = []
        for _ in range(n_tensors):
            names.append(rstr())
            n_dims = struct.unpack('<I', f.read(4))[0]
            for _d in range(n_dims):
                struct.unpack('<Q', f.read(8))[0]
            struct.unpack('<I', f.read(4))[0]             # ggml type
            struct.unpack('<Q', f.read(8))[0]             # offset
    return ver, n_tensors, kv, names


def report(path):
    ver, n_tensors, kv, names = load(path)
    arch = kv.get('general.architecture', '?')
    exps = [n for n in names if '_exps' in n]
    moe = bool(exps) or int(kv.get(f'{arch}.expert_count', 0) or 0) > 0
    print(f'\n=== {path.split("/")[-1]}')
    print(f'  arch={arch}  layers={kv.get(f"{arch}.block_count")}  tensors={n_tensors}  kv_pairs={len(kv)}  gguf_v{ver}')
    for k in sorted(kv):
        if any(s in k for s in ('architecture', 'block_count', 'embedding_length', 'feed_forward',
                                'expert', 'size_label', 'n_ff')):
            print(f'    {k} = {kv[k]}')
    print(f'  expert tensors (_exps): {len(exps)}  e.g. {exps[:2]}')
    print(f'  VERDICT: {"MoE" if moe else "DENSE"}')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for p in sys.argv[1:]:
        try:
            report(p)
        except Exception as e:                            # keep going: one bad file must not hide the rest
            print(f'\n=== {p.split("/")[-1]}\n  FAILED: {type(e).__name__}: {e}')
