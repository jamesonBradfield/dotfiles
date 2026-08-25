#!/usr/bin/env python3
"""Inspect a remote GGUF's metadata via a small ranged HTTP GET — no full download.

Use BEFORE downloading to check compatibility: arch, embedding dims, block count,
head counts, k/v length, vocab size, tokenizer, and arch-specific spec keys
(e.g. dspark.* drafter keys: block_size, target_layers, markov_rank,
confidence_head, mask_token_id, log_snr_conditioning).

Usage:
    python gguf-remote-head.py <resolve_url> [head_bytes=12*1024*1024]

Example:
    python gguf-remote-head.py https://huggingface.co/ankk98/dspark-qwen3-8b-block7-Q4_K_M-GGUF/resolve/main/dspark_qwen3_8b_block7.q4_k_m.gguf

Prints the generic GGUF header plus every <arch>.<dim> key it can find among
qwen3/qwen35/dspark, plus the full tokenizer token count. Exit 0 on success.
"""
import struct, urllib.request, socket, sys

socket.setdefaulttimeout(60)

class Cursor:
    def __init__(self, data): self.d = data; self.p = 0
    def take(self, n):
        v = self.d[self.p:self.p+n]
        if len(v) < n: raise ValueError(f'buffer overrun at {self.p} need {n}')
        self.p += n
        return v
    def u8(self):  return self.take(1)[0]
    def u32(self): return struct.unpack('<I', self.take(4))[0]
    def u64(self): return struct.unpack('<Q', self.take(8))[0]
    def i64(self): return struct.unpack('<q', self.take(8))[0]
    def f32(self): return struct.unpack('<f', self.take(4))[0]
    def f64(self): return struct.unpack('<d', self.take(8))[0]
    def s(self):   n = self.u64(); return self.take(n).decode('utf-8', 'replace')

def read_val(c, t):
    if t == 0: return c.u8()
    if t == 1: return struct.unpack('<b', c.take(1))[0]
    if t == 2: return struct.unpack('<H', c.take(2))[0]
    if t == 3: return struct.unpack('<h', c.take(2))[0]
    if t == 4: return c.u32()
    if t == 5: return struct.unpack('<i', c.take(4))[0]
    if t == 6: return c.f32()
    if t == 7: return bool(c.u8())
    if t == 8: return c.s()
    if t == 9:
        at = c.u32(); n = c.u64()
        return [read_val(c, at) for _ in range(n)]
    if t == 10: return c.u64()
    if t == 11: return c.i64()
    if t == 12: return c.f64()
    raise ValueError(f'unknown type {t}')

def read_gguf_meta(url, head_bytes=12*1024*1024):
    req = urllib.request.Request(url, headers={'Range': f'bytes=0-{head_bytes-1}'})
    with urllib.request.urlopen(req) as r:
        data = r.read()
    c = Cursor(data)
    magic = c.take(4)
    ver, n_tensors, n_kv = c.u32(), c.u64(), c.u64()
    out = {}
    for _ in range(n_kv):
        k = c.s(); t = c.u32()
        out[k] = read_val(c, t)
    return magic, ver, n_tensors, out

def main():
    url = sys.argv[1]
    head = int(sys.argv[2]) if len(sys.argv) > 2 else 12*1024*1024
    magic, ver, n_tensors, meta = read_gguf_meta(url, head)
    print('magic:', magic, 'ver:', ver, 'tensors:', n_tensors)
    keys = ['general.architecture', 'general.name', 'tokenizer.ggml.model',
            'tokenizer.ggml.tokens']
    for a in ['qwen3', 'qwen35', 'dspark']:
        for d in ['embedding_length', 'block_count', 'attention.head_count',
                  'attention.head_count_kv', 'attention.key_length',
                  'attention.value_length', 'vocab_size', 'block_size',
                  'target_layers', 'markov_rank', 'confidence_head',
                  'confidence_head_with_markov', 'enable_confidence_head',
                  'mask_token_id', 'log_snr_conditioning', 'markov_head_type']:
            keys.append(f'{a}.{d}')
    for k in keys:
        if k in meta:
            v = meta[k]
            if k == 'tokenizer.ggml.tokens':
                print(f'{k}: <{len(v)} tokens> sample={v[:3]}')
            else:
                print(f'{k}: {v}')

if __name__ == '__main__':
    main()
