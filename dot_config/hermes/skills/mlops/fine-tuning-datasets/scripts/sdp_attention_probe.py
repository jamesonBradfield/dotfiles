#!/usr/bin/env python3
"""Check whether the AOTriton attention gate is open on a torch/ROCm build.

Run INSIDE the target env (native unsloth_studio venv or WSL studio venv). The
flag MUST be set before `import torch` — this script does that itself, so it
also serves as the reference pattern for launch scripts.

Verdict:
  - AOTriton backend: prints a UserWarning "Using AOTriton backend for Efficient
    Attention forward..." and peak stays ~100-250 MB at N=4096.
  - MATH fallback (gate shut): no warning, peak ~= B*H*N*N*2 bytes (GiB-scale).

Usage: python sdp_attention_probe.py [B H N D]
"""
import os
import sys

os.environ.setdefault("TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL", "1")

import torch
import torch.nn.functional as F

B, H, N, D = 2, 16, 4096, 64
if len(sys.argv) == 5:
    B, H, N, D = (int(a) for a in sys.argv[1:])

print("flag:", os.environ.get("TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL"))
print("torch:", torch.__version__)

torch.cuda.init()
q = torch.randn(B, H, N, D, device="cuda", dtype=torch.float16)
k = torch.randn(B, H, N, D, device="cuda", dtype=torch.float16)
v = torch.randn(B, H, N, D, device="cuda", dtype=torch.float16)
mask = torch.triu(torch.ones(N, N, dtype=torch.bool, device="cuda"), diagonal=1)

torch.cuda.reset_peak_memory_stats()
F.scaled_dot_product_attention(q, k, v, attn_mask=mask)
torch.cuda.synchronize()

peak_mb = torch.cuda.max_memory_allocated() // 2**20
math_peak_mb = (B * H * N * N * 2) // 2**20
print(f"causal SDPA {B}x{H}x{N}x{D} peak: {peak_mb} MB")
print(f"math-mode expectation at this shape: ~{math_peak_mb} MB")
if peak_mb < math_peak_mb // 4:
    print("VERDICT: efficient backend active (flash/mem-efficient/AOTriton)")
else:
    print("VERDICT: MATH fallback — gate shut; check flag delivery (set in-script, pre-import)")
