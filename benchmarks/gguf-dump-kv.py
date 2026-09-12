#!/usr/bin/env python3
"""Dump a GGUF's chat_template (or any string KV) to a file."""
import struct, sys

NUM = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

def rd(f, n):
    b = f.read(n)
    if len(b) != n: raise EOFError
    return b

def r_str(f):
    n = struct.unpack('<Q', rd(f, 8))[0]
    if n > 50_000_000: raise ValueError(f'bad len {n}')
    return rd(f, n).decode('utf-8', 'replace')

def skip(f, t):
    if t in NUM: rd(f, NUM[t])
    elif t == 8: r_str(f)
    elif t == 9:
        at = struct.unpack('<I', rd(f, 4))[0]
        n = struct.unpack('<Q', rd(f, 8))[0]
        if at == 8:
            for _ in range(n): r_str(f)
        elif at in NUM: rd(f, NUM[at] * n)
        else: raise ValueError(f'arr {at}')
    else: raise ValueError(f'type {t}')

def get_kv(path, want):
    val = None
    with open(path, 'rb') as f:
        if rd(f, 4) != b'GGUF': raise ValueError('not gguf')
        struct.unpack('<I', rd(f, 4))[0]
        struct.unpack('<Q', rd(f, 8))[0]
        for _ in range(struct.unpack('<Q', rd(f, 8))[0]):
            k = r_str(f)
            t = struct.unpack('<I', rd(f, 4))[0]
            if t == 8 and k == want:
                val = r_str(f)
            else:
                skip(f, t)
    return val

if __name__ == '__main__':
    src, key, out = sys.argv[1], sys.argv[2], sys.argv[3]
    v = get_kv(src, key)
    if v is None:
        print('KEY NOT FOUND'); sys.exit(1)
    open(out, 'w').write(v)
    print(f'wrote {len(v)} chars to {out}')
