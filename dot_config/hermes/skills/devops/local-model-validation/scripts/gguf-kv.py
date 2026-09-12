#!/usr/bin/env python3
"""Read GGUF metadata KVs without loading the model.

  gguf-kv.py <file.gguf>                 # list all keys (name, type, size)
  gguf-kv.py <file.gguf> <key> [out]     # print a string value, optionally write it to a file

The chat template is the high-value target: house templates differ ~4x in size and correlate
with output-shape behaviour, so fingerprint it before comparing two fine-tunes head-to-head
(see references/extraction-model-selection.md).
"""
import struct
import sys

NUM = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
NAME = {0: 'u8', 1: 'i8', 2: 'u16', 3: 'i16', 4: 'u32', 5: 'i32', 6: 'f32', 7: 'bool',
        8: 'str', 9: 'arr', 10: 'u64', 11: 'i64', 12: 'f64'}


def rd(f, n):
    b = f.read(n)
    if len(b) != n:
        raise EOFError('truncated')
    return b


def r_str(f):
    n = struct.unpack('<Q', rd(f, 8))[0]
    if n > 50_000_000:
        raise ValueError(f'implausible string length {n}')
    return rd(f, n).decode('utf-8', 'replace')


def dump(path):
    """Yield (key, type_id, value_or_size) for every KV in the header."""
    with open(path, 'rb') as f:
        if rd(f, 4) != b'GGUF':
            raise ValueError('not a GGUF file')
        struct.unpack('<I', rd(f, 4))[0]              # version
        struct.unpack('<Q', rd(f, 8))[0]              # n_tensors
        n_kv = struct.unpack('<Q', rd(f, 8))[0]
        for _ in range(n_kv):
            key = r_str(f)
            t = struct.unpack('<I', rd(f, 4))[0]
            if t == 8:
                val = r_str(f)
                yield key, t, val
            elif t == 9:
                at = struct.unpack('<I', rd(f, 4))[0]
                n = struct.unpack('<Q', rd(f, 8))[0]
                if at == 8:
                    total = 0
                    for _ in range(n):
                        total += len(r_str(f))
                    yield key, t, f'array[{n}] of str, {total} chars'
                elif at in NUM:
                    rd(f, NUM[at] * n)
                    yield key, t, f'array[{n}] of {NAME.get(at, at)}'
                else:
                    raise ValueError(f'array elem type {at}')
            elif t in NUM:
                rd(f, NUM[t])
                yield key, t, f'<{NAME.get(t, t)}>'
            else:
                raise ValueError(f'value type {t} for key {key}')


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    path = sys.argv[1]
    if len(sys.argv) == 2:
        for key, t, val in dump(path):
            if t == 8 and len(val) > 80:
                print(f'{key}\t{NAME[t]}({len(val)} chars)')
            else:
                print(f'{key}\t{NAME.get(t, t)}\t{val}')
        return 0
    want = sys.argv[2]
    for key, t, val in dump(path):
        if key == want:
            if t != 8:
                print(f'{key} is not a string: {val}')
                return 1
            if len(sys.argv) > 3:
                with open(sys.argv[3], 'w') as out:
                    out.write(val)
                print(f'wrote {len(val)} chars to {sys.argv[3]}')
            else:
                print(val)
            return 0
    print(f'key not found: {want}')
    return 1


if __name__ == '__main__':
    sys.exit(main())
