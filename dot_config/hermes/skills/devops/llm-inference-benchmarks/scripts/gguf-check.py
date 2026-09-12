#!/usr/bin/env python3
"""Structural GGUF check: magic, version, and whether the tensor table's declared extents fit
inside the file. Catches a copy truncated by a disk-full event, an interrupted move, or a crash.

stdlib only, reads only the header. Usage:
    python3 gguf-check.py file1.gguf [file2.gguf ...]      # exit 1 if any file fails

SAFETY (why every read here is capped): an earlier version of this walker had the kv type ids
wrong (bool mapped as f64), which desynced the cursor, and the desynced cursor then honoured a
garbage string length as a real read size -- a multi-GB allocation that triggered a box-wide OOM
and killed the running ingest's whole systemd scope. Never allocate from an unvalidated length.
Run a first-time parser under `ulimit -v` so a bug fails as an exception, not an OOM.

Completeness ground truth is the publisher's own byte count, which is cheaper and stronger than
any local heuristic:
    curl -sIL <huggingface-resolve-url> | grep -i content-length
"""
import os
import struct
import sys

MAX_STR = 1 << 20      # 1 MiB: no GGUF string is legitimately bigger
MAX_ARR = 1 << 20      # 1M elements: metadata arrays are far smaller
MAX_HDR = 1 << 26      # 64 MiB of metadata is already absurd

# ggml_type -> (elements per block, bytes per block). Unknown types fall back to (1, 1),
# which only makes the data_end figure conservative -- it never raises.
GGML = {
    0: (1, 4), 1: (1, 2), 2: (32, 2), 3: (32, 2), 4: (32, 2), 5: (1, 0),
    6: (1, 4), 7: (32, 2), 8: (1, 1), 9: (32, 2), 10: (32, 2), 11: (32, 2),
    12: (256, 2), 13: (1, 1), 14: (1, 1), 15: (1, 4), 16: (1, 1), 17: (1, 1),
    18: (32, 2), 19: (32, 2), 20: (1, 4), 21: (1, 1), 22: (256, 2), 23: (32, 2),
    24: (1, 1), 25: (1, 1), 26: (1, 2), 27: (1, 4), 28: (1, 4), 29: (32, 2),
    30: (1, 1), 31: (1, 4), 32: (1, 4), 33: (1, 1), 34: (1, 4), 35: (1, 2),
    36: (1, 2), 37: (1, 2), 38: (1, 2), 39: (1, 2),
}


class Bad(Exception):
    pass


class Reader:
    """Bounded reader: refuses any read that exceeds the caps above."""

    def __init__(self, f, total):
        self.f, self.pos, self.total = f, 0, total

    def raw(self, n, what):
        if n < 0 or self.pos + n > self.total:
            raise Bad(f"read of {n} bytes at {self.pos} runs past EOF ({self.total})")
        b = self.f.read(n)
        if len(b) != n:
            raise Bad(f"short read at {self.pos}")
        self.pos += n
        if self.pos > MAX_HDR:
            raise Bad(f"metadata exceeds {MAX_HDR} bytes - refusing")
        return b

    def u32(self):
        return struct.unpack('<I', self.raw(4, 'u32'))[0]

    def u64(self):
        return struct.unpack('<Q', self.raw(8, 'u64'))[0]

    def string(self):
        n = self.u64()
        if n > MAX_STR:
            raise Bad(f"absurd string length {n} at {self.pos} - metadata is desynced")
        return self.raw(n, 'string').decode('utf-8', 'replace')


# kv value type ids: 0 u8, 1 i8, 2 u16, 3 i16, 4 u32, 5 i32, 6 f32,
#                    7 BOOL, 8 STRING, 9 ARRAY, 10 u64, 11 i64, 12 f64
def scalar(r, t):
    if t == 0: return r.raw(1, 'u8')[0]
    if t == 1: return struct.unpack('<b', r.raw(1, 'i8'))[0]
    if t == 2: return struct.unpack('<H', r.raw(2, 'u16'))[0]
    if t == 3: return struct.unpack('<h', r.raw(2, 'i16'))[0]
    if t == 4: return r.u32()
    if t == 5: return struct.unpack('<i', r.raw(4, 'i32'))[0]
    if t == 6: return struct.unpack('<f', r.raw(4, 'f32'))[0]
    if t == 7: return bool(r.raw(1, 'bool')[0])
    if t == 8: return r.string()
    if t == 10: return r.u64()
    if t == 11: return struct.unpack('<q', r.raw(8, 'i64'))[0]
    if t == 12: return struct.unpack('<d', r.raw(8, 'f64'))[0]
    raise Bad(f"unknown scalar type {t}")


def value(r, t):
    """Parse a metadata value EXACTLY as written, array elements included. Iterating only the
    first few elements of an array leaves the cursor misaligned, and the next field then reads as
    a garbage length -- that is the bug that caused the OOM."""
    if t == 9:
        et, n = r.u32(), r.u64()
        if n > MAX_ARR:
            raise Bad(f"array of {n} elements at {r.pos} - refusing")
        return [value(r, et) for _ in range(n)]
    return scalar(r, t)


def check(path):
    sz = os.path.getsize(path)
    with open(path, 'rb') as f:
        if f.read(4) != b'GGUF':
            return f'  BAD MAGIC  ({sz:,} bytes)'
        r = Reader(f, sz)
        r.pos = 4
        ver, n_tensors, n_kv = r.u32(), r.u64(), r.u64()
        if n_tensors > 1 << 24 or n_kv > 1 << 24:
            return f'  ABSURD HEADER tensors={n_tensors:,} kv={n_kv:,} ({sz:,} bytes)'
        arch = None
        for _ in range(n_kv):
            k = r.string()
            v = value(r, r.u32())
            if k == 'general.architecture':
                arch = v
        end = 0
        for _ in range(n_tensors):
            r.string()
            nd = r.u32()
            if nd > 8:
                raise Bad(f'tensor with {nd} dims')
            dims = [r.u64() for _ in range(nd)]
            ttype, off = r.u32(), r.u64()
            n = 1
            for d in dims:
                n *= d
            blk, bsz = GGML.get(ttype, (1, 1))
            end = max(end, off + (n // blk) * bsz)
        hdr = r.pos
    head = f'  arch={arch} v{ver} tensors={n_tensors} kv={n_kv} hdr={hdr:,}'
    if end > sz:
        return f'TRUNCATED{head}\n    tensors reach {end:,} but the file is {sz:,} (short by {end - sz:,})'
    return f'OK{head} data_end={end:,} file={sz:,} slack={sz - end:,}'


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    rc = 0
    for p in sys.argv[1:]:
        try:
            res = check(p)
        except Bad as e:
            res = f'BAD: {e}'
        except Exception as e:
            res = f'ERROR {type(e).__name__}: {e}'
        if not res.startswith('OK'):
            rc = 1
        print(f'{p}\n{res}')
    sys.exit(rc)
