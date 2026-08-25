#!/usr/bin/env python3
"""Read a LOCAL GGUF v3 header and print the metadata keys that decide which
llama-server build/flags serve a model. Fastest way to answer "is this a special
fork, or a standard arch the existing entries already serve?" WITHOUT loading it.

Usage:
    python gguf-header.py F:/models/Model.gguf                 # every key, tokens skipped
    python gguf-header.py F:/models/Model.gguf nextn           # only keys containing 'nextn'

Key fields to watch:
    general.architecture          e.g. qwen35 / qwen3 / llama  -> which build serves it
    general.name                  the REAL model identity (filename branding lies)
    <arch>.nextn_predict_layers   >= 1 means MTP heads (use --spec-type draft-mtp)
    <arch>.ssm.*                  hybrid GDN/SSM (qwen35)

The tokenizer.ggml.tokens vocab array is skipped (it is a single huge value that
would otherwise flood stdout).
"""
import struct, sys, pathlib

def rd(f, t):
    if t == 0: return struct.unpack('<b', f.read(1))[0]
    if t == 1: return struct.unpack('<B', f.read(1))[0]
    if t == 2: return struct.unpack('<h', f.read(2))[0]
    if t == 3: return struct.unpack('<H', f.read(2))[0]
    if t == 4: return struct.unpack('<i', f.read(4))[0]
    if t == 5: return struct.unpack('<I', f.read(4))[0]
    if t == 6: return struct.unpack('<f', f.read(4))[0]
    if t == 7: return struct.unpack('<?', f.read(1))[0]
    if t == 8:
        l = struct.unpack('<Q', f.read(8))[0]
        return f.read(l).decode('utf-8', 'replace')
    if t == 9:
        et = struct.unpack('<I', f.read(4))[0]
        l = struct.unpack('<Q', f.read(8))[0]
        return [rd(f, et) for _ in range(l)]
    if t == 10: return struct.unpack('<Q', f.read(8))[0]
    if t == 11: return struct.unpack('<q', f.read(8))[0]
    if t == 12: return struct.unpack('<d', f.read(8))[0]

def main():
    p = pathlib.Path(sys.argv[1])
    filt = sys.argv[2].lower() if len(sys.argv) > 2 else None
    with open(p, 'rb') as f:
        assert f.read(4) == b'GGUF', 'not a GGUF file'
        ver = struct.unpack('<I', f.read(4))[0]
        n_t = struct.unpack('<Q', f.read(8))[0]
        n_kv = struct.unpack('<Q', f.read(8))[0]
        print(f'# {p.name}  ver={ver} tensors={n_t} kv={n_kv}')
        for _ in range(n_kv):
            klen = struct.unpack('<Q', f.read(8))[0]
            k = f.read(klen).decode('utf-8', 'replace')
            vt = struct.unpack('<I', f.read(4))[0]
            if k == 'tokenizer.ggml.tokens' and vt == 9:
                et = struct.unpack('<I', f.read(4))[0]
                l = struct.unpack('<Q', f.read(8))[0]
                for _ in range(l):
                    sl = struct.unpack('<Q', f.read(8))[0]
                    f.read(sl)
                print(f'{k} = <{l} tokens, skipped>')
                continue
            v = rd(f, vt)
            if filt is None or filt in k.lower():
                print(f'{k} = {v}')

if __name__ == '__main__':
    main()
