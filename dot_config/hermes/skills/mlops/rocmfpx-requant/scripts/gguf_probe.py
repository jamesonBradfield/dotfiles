#!/usr/bin/env python3
"""gguf_probe.py - inspect a GGUF file header, including PARTIAL/TRUNCATED files.

Purpose: verify a remote GGUF's metadata and tensor layout (especially MTP/nextn
heads) by downloading ONLY the first ~20MB (see below) and parsing that slice.
Works on full files too. Handles GGUF v1/v2/v3.

Usage:
    python gguf_probe.py <file.gguf> [<file2.gguf> ...]

Remote pre-flight (bash):
    curl -sS -r 0-20000000 -L "https://huggingface.co/<repo>/resolve/main/<file>.gguf" \
         -o head.bin
    python gguf_probe.py head.bin

Why 20MB and not 2MB: a 248k-token vocab serializes ~5-10MB of tokenizer KV
arrays, pushing the tensor-info section past small range requests. 2MB head
slices fail with "unpack requires a buffer of 8 bytes" mid-KV; 20MB is safe.

Fast presence check (when only MTP/nextn matters, no python needed):
    grep -ao "nextn[a-z_.]*" head.bin | sort -u        # nextn.* tensors
    grep -ao "model\.mtp\.[a-z_.]*" head.bin | sort -u # mtp.* tensors
    grep -ao "nextn_predict_layers" head.bin           # the KV flag

GGUF value type enum (GGUF_TYPE_*):
    0 uint8, 1 int8, 2 uint16, 3 int16, 4 uint32, 5 int32, 6 float32,
    7 bool, 8 string, 9 ARRAY (u32 elem_type + u64 count + elems),
    10 uint64, 11 int64, 12 float64
"""
import struct
import sys

KEEP_KV = (
    "general.architecture", "general.name", "general.file_type",
    "general.quantization_version", "general.size_label",
    "llama.vocab_size", "llama.attention.head_count",
    "llama.attention.head_count_kv", "llama.attention.key_length",
    "llama.attention.value_length", "llama.block_count",
    "llama.context_length", "llama.embedding_length",
    "llama.expert_count", "llama.expert_used_count",
    "general.alignment",
)


def read_str(f):
    ln = struct.unpack("<Q", f.read(8))[0]
    return f.read(ln).decode("utf-8", "replace")


def read_val(f, t=None):
    if t is None:
        t = struct.unpack("<I", f.read(4))[0]
    if t == 0: return struct.unpack("<B", f.read(1))[0]
    if t == 1: return struct.unpack("<b", f.read(1))[0]
    if t == 2: return struct.unpack("<H", f.read(2))[0]
    if t == 3: return struct.unpack("<h", f.read(2))[0]
    if t == 4: return struct.unpack("<I", f.read(4))[0]
    if t == 5: return struct.unpack("<i", f.read(4))[0]
    if t == 6: return struct.unpack("<f", f.read(4))[0]
    if t == 7: return struct.unpack("<B", f.read(1))[0]  # bool
    if t == 8: return read_str(f)                          # string
    if t == 9:                                            # ARRAY
        et = struct.unpack("<I", f.read(4))[0]
        n = struct.unpack("<Q", f.read(8))[0]
        return [read_val(f, et) for _ in range(n)]
    if t == 10: return struct.unpack("<Q", f.read(8))[0]  # uint64
    if t == 11: return struct.unpack("<q", f.read(8))[0]  # int64
    if t == 12: return struct.unpack("<d", f.read(8))[0]  # float64
    return f"<type {t}>"


def probe(path):
    print(f"--- {path} ---")
    with open(path, "rb") as f:
        magic = f.read(4)
        if magic != b"GGUF":
            print("  NOT GGUF")
            return
        ver = struct.unpack("<I", f.read(4))[0]
        n_tensors = struct.unpack("<Q", f.read(8))[0]
        n_kv = struct.unpack("<Q", f.read(8))[0]
        print(f"  ver={ver} tensors={n_tensors} kv={n_kv}")
        for _ in range(n_kv):
            k = read_str(f)
            try:
                v = read_val(f)
            except struct.error:
                print(f"  !! truncated inside KV block at key '{k}' "
                      f"(need a larger range request)")
                return
            if k in KEEP_KV:
                print(f"  {k} = {v}")
        # NO v3 "alignment field" after the KV block (2026-08-10, proven on a v3
        # Q8_0 file): the C reader derives alignment from the general.alignment KV
        # (default 32) and tensor-info follows the KVs DIRECTLY. Reading a phantom
        # u32 here eats 4 bytes of the first tensor name length and misaligns all
        # subsequent reads. (An earlier version of this script did read one and
        # printed len("output.weight")=13 as a bogus "alignment field".)
        mtp = 0
        shown = 0
        for i in range(n_tensors):
            try:
                name = read_str(f)
                nd = struct.unpack("<I", f.read(4))[0]
                dims = struct.unpack(f"<{nd}Q", f.read(8 * nd))
                typ = struct.unpack("<I", f.read(4))[0]
                f.read(8)  # offset
            except struct.error:
                print("  !! truncated inside tensor-info section")
                break
            low = name.lower()
            if "mtp" in low or "nextn" in low:
                mtp += 1
                if shown < 8:
                    print(f"  MTP {name} type={typ} dims={dims}")
                    shown += 1
        print(f"  MTP/nextn tensors: {mtp}")
        # MTP-head heuristic: +~20 tensors vs the non-MTP sibling of the same
        # model, and/or the nextn_predict_layers KV, and/or mtp.* / nextn.* names.


for p in sys.argv[1:]:
    try:
        probe(p)
    except Exception as e:
        print(f"{p}: ERR {e}")
