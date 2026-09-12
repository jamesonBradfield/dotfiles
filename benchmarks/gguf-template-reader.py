#!/usr/bin/env python3
"""Read GGUF metadata KVs (chat_template etc.) without loading the model."""
import struct, sys

T_STR, T_ARR = 8, 9
NUM = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

def rd(f, n):
    b = f.read(n)
    if len(b) != n: raise EOFError
    return b

def r_str(f):
    n = struct.unpack('<Q', rd(f, 8))[0]
    if n > 10_000_000: raise ValueError(f'bad string len {n}')
    return rd(f, n).decode('utf-8', 'replace')

def skip(f, t):
    if t in NUM: rd(f, NUM[t])
    elif t == T_STR: r_str(f)
    elif t == T_ARR:
        at = struct.unpack('<I', rd(f, 4))[0]
        n = struct.unpack('<Q', rd(f, 8))[0]
        if at == T_STR:
            for _ in range(n): r_str(f)
        elif at in NUM:
            rd(f, NUM[at] * n)
        else:
            raise ValueError(f'arr type {at}')
    else:
        raise ValueError(f'type {t}')

def read_meta(path, keys):
    out = {}
    with open(path, 'rb') as f:
        if rd(f, 4) != b'GGUF': raise ValueError('not gguf')
        struct.unpack('<I', rd(f, 4))[0]
        struct.unpack('<Q', rd(f, 8))[0]   # n_tensors
        n_kv = struct.unpack('<Q', rd(f, 8))[0]
        for _ in range(n_kv):
            k = r_str(f)
            t = struct.unpack('<I', rd(f, 4))[0]
            if t == T_STR and k in keys:
                out[k] = r_str(f)
            else:
                skip(f, t)
    return out

if __name__ == '__main__':
    for path in sys.argv[1:]:
        print('=' * 70)
        print(path.split('/')[-1])
        try:
            m = read_meta(path, {'tokenizer.chat_template', 'general.basename', 'general.finetune', 'quantize.imatrix.dataset', 'general.name'})
            tpl = m.get('tokenizer.chat_template', '')
            print('  name:', m.get('general.name', '?')[:60])
            print('  template length:', len(tpl))
            # look for tell-tale markers
            marks = []
            for mk in ('Sharp', 'sharp', 'low-effort', 'low effort', 'effort', 'enable_thinking', 'reasoning_effort', 'Thinking'):
                if mk in tpl: marks.append(mk)
            print('  markers present:', marks or 'none')
            if tpl:
                print('  --- first 300 chars:')
                print('  ' + tpl[:300].replace('\n', '\n  '))
        except Exception as e:
            print('  ERROR:', type(e).__name__, str(e)[:80])
