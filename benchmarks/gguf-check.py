#!/usr/bin/env python3
"""Structural GGUF check: magic, version, and whether the tensor table's declared
extents fit inside the file (catches a copy truncated by a disk-full event).

SAFETY: this parses metadata with hard caps on every allocation. An earlier version
desynced on GGUF array fields and then honoured a garbage string length as a real
read size, which ballooned to ~3.7 GB of anon memory and triggered a global OOM.
Never read an unvalidated length here.

    python3 ~/benchmarks/gguf-check.py FILE [FILE...]
"""
import os
import struct
import sys

KIND_MAP = {0: 1, 1: 8, 2: 1, 3: 1}          # general.offset_type etc. (unused, kept simple)
MAX_STR = 1 << 20                            # 1 MiB: no GGUF string is legitimately this big
MAX_ARR = 1 << 20                            # 1M elements: metadata arrays are far smaller
MAX_HDR = 1 << 26                            # 64 MiB: abort if metadata exceeds this

# ggml_type -> (elements per block, bytes per block)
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
        self.f = f
        self.pos = 0
        self.total = total

    def raw(self, n, what):
        if n < 0 or n > MAX_STR and what == "string":
            raise Bad(f"absurd {what} length {n} at offset {self.pos} - metadata is desynced")
        if self.pos + n > self.total:
            raise Bad(f"read of {n} bytes at {self.pos} runs past EOF ({self.total})")
        b = self.f.read(n)
        if len(b) != n:
            raise Bad(f"short read at {self.pos}")
        self.pos += n
        if self.pos > MAX_HDR:
            raise Bad(f"metadata exceeds {MAX_HDR} bytes - refusing to continue")
        return b

    def u32(self):
        return struct.unpack("<I", self.raw(4, "u32"))[0]

    def u64(self):
        return struct.unpack("<Q", self.raw(8, "u64"))[0]

    def string(self):
        n = self.u64()
        if n > MAX_STR:
            raise Bad(f"absurd string length {n} at offset {self.pos} - metadata is desynced")
        return self.raw(n, "string").decode("utf-8", "replace")


def scalar(r, t):
    # gguf type ids: 0 u8, 1 i8, 2 u16, 3 i16, 4 u32, 5 i32, 6 f32,
    #                7 BOOL, 8 STRING, 9 ARRAY, 10 u64, 11 i64, 12 f64
    if t == 0: return r.raw(1, "u8")[0]
    if t == 1: return struct.unpack("<b", r.raw(1, "i8"))[0]
    if t == 2: return struct.unpack("<H", r.raw(2, "u16"))[0]
    if t == 3: return struct.unpack("<h", r.raw(2, "i16"))[0]
    if t == 4: return r.u32()
    if t == 5: return struct.unpack("<i", r.raw(4, "i32"))[0]
    if t == 6: return struct.unpack("<f", r.raw(4, "f32"))[0]
    if t == 7: return bool(r.raw(1, "bool")[0])
    if t == 8: return r.string()
    if t == 10: return r.u64()
    if t == 11: return struct.unpack("<q", r.raw(8, "i64"))[0]
    if t == 12: return struct.unpack("<d", r.raw(8, "f64"))[0]
    raise Bad(f"unknown scalar type {t}")


def value(r, t):
    """Parse a metadata value EXACTLY as written - array elements included.

    Iterating only the first few elements of an array leaves the cursor misaligned and
    turns the next field into a garbage length. That is the bug that caused the OOM."""
    if t == 9:                                         # array
        et = r.u32()
        n = r.u64()
        if n > MAX_ARR:
            raise Bad(f"array of {n} elements at offset {r.pos} - refusing")
        return [value(r, et) for _ in range(n)]
    return scalar(r, t)


def check(path):
    sz = os.path.getsize(path)
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            return f"  BAD MAGIC  ({sz:,} bytes)"
        r = Reader(f, sz)
        r.pos = 4
        ver = r.u32()
        n_tensors = r.u64()
        n_kv = r.u64()
        if n_tensors > 1 << 24 or n_kv > 1 << 24:
            return f"  ABSURD HEADER  tensors={n_tensors:,} kv={n_kv:,} ({sz:,} bytes)"
        arch = None
        for _ in range(n_kv):
            k = r.string()
            t = r.u32()
            v = value(r, t)
            if k == "general.architecture":
                arch = v
        end = 0
        for _ in range(n_tensors):
            r.string()
            nd = r.u32()
            if nd > 8:
                raise Bad(f"tensor with {nd} dims")
            dims = [r.u64() for _ in range(nd)]
            ttype = r.u32()
            off = r.u64()
            n = 1
            for d in dims:
                n *= d
            blk, bsz = GGML.get(ttype, (1, 1))
            end = max(end, off + (n // blk) * bsz)
        hdr = r.pos
    head = f"  arch={arch} v{ver} tensors={n_tensors} kv={n_kv} hdr={hdr:,}"
    if end > sz:
        return f"TRUNCATED{head}\n    tensors reach {end:,} but file is {sz:,}  (short by {end-sz:,})"
    return f"OK{head} data_end={end:,} file={sz:,} slack={sz-end:,}"


if __name__ == "__main__":
    rc = 0
    for p in sys.argv[1:]:
        try:
            res = check(p)
        except Bad as e:
            res = f"BAD: {e}"
        except Exception as e:
            res = f"ERROR {type(e).__name__}: {e}"
        if not res.startswith("OK"):
            rc = 1
        print(f"{p}\n{res}")
    sys.exit(rc)
