# OxiBonsai + Bonsai-8B Q1_0 on the Ryzen 9 5900XT (measured 2026-08-12)

## Engine
- oxibonsai v0.2.3 — pure-Rust, zero-FFI inference engine for PrismML's Bonsai family:
  Q1_0_g128 (1-bit, 1.0 bits/weight, FP16 group scale, 128-weight blocks) and
  TQ2_0_g128 (ternary, ~1.585 bits/weight). Full Qwen3 arch (GQA, SwiGLU, RoPE, RMSNorm).
- CPU tiers auto-selected at runtime (AVX-512 -> AVX2+FMA -> scalar). NO INT8 dot-product
  tier (kernels expand weights to +/-scale, accumulate FP32 FMA).
- GPU tiers: Metal (Apple Silicon), native-cuda (NVIDIA). No ROCm — irrelevant on this rig.
- Binary: C:\Users\mcraf\scoop\apps\rustup\current\.cargo\bin\oxibonsai.exe
- Latest on crates.io is 0.2.3 (updated 2026-07-22) — no newer version to chase.
- Subcommands: run, serve (OpenAI-compatible API), repl, chat, benchmark, info, quantize,
  validate, convert, tokenizer, image. Global --config TOML; run honors env OXI_MODEL.
- Family table (PrismML): Bonsai-8B Q1_0 (1.15GB), Ternary-Bonsai-8B (~1.75GB),
  Ternary-Bonsai-4B (~900MB), Ternary-Bonsai-1.7B (~390MB). Only 8B ships in Q1_0.

## Files on disk
- Model: C:\Users\mcraf\Downloads\Bonsai-8B-Q1_0.gguf (1105 MB; Qwen3 arch, 36 layers,
  hidden 4096, heads 32, kv_heads 8, head_dim 128, vocab 151669, ctx 65536;
  254 Q1_0_g128 tensors + 145 F32).
- Tokenizer: C:\Users\mcraf\.config\hermes\oxibonsai\tokenizer.json (BPE, 151643 + 26
  added = 151669 — exact match for tensor_vocab). `oxibonsai tokenizer download` saves
  next to the model; pass with `run --tokenizer <path>`. Without a tokenizer, run falls
  back to raw token IDs (prompt_len=1, useless output).
- NOTE: C:\Users\mcraf\.config\hermes\oxibonsai\ also hosts the docs-rag MCP server files,
  which run llama-swap (llama.cpp/ROCm) — unrelated to the oxibonsai engine. Don't conflate.

## Measured numbers (Ryzen 9 5900XT, 16C/32T Zen 3, Process Lasso ruleset active)
- Synthetic kernel benchmark (`oxibonsai benchmark`): 181.7 tok/s — NOT end-to-end.
- Real decode, Bonsai-8B Q1_0, temperature 0: 2.5 / 2.7 / 2.7 / 2.8 tok/s (stable ~2.7).
- CPU during decode: ~1624% avg, 1843% max of 3200% Processor Time = ~16-18 of 32 cores
  busy (layer-parallelism capped at half the threads by design).
- Priority change (default -> High) moved tps by ~0.2 = noise. Engine-bound, not scheduler-bound.

## Kernel source map (v0.2.3, cargo registry src)
- gemv.rs — naive reference Q1_0 GEMV (fallback only; header says "Reference (naive)").
- dispatch.rs — KernelTier::Avx2 maps Q1_0 GEMV to
  simd_avx2::gemv_1bit_g128_avx2_prefetch (prefetch variant).
- parallel.rs — gemv_1bit_g128_par (Rayon row-split over n_rows);
  LayerParallelism caps at num_threads/2, min 1, max num_layers.
- engine_pool.rs — default_cpu_pool_size = available_parallelism().min(4) = REPLICA
  pool (concurrent generations), NOT per-forward-pass threads. Easy to misread.
- gemv_q2k..q8k / gemv_q4_0 / gemv_q8_0 — Rayon row loops (llama.cpp-style K-quants).
- No dedicated SIMD file for Q1_0 GEMV beyond simd_avx2.rs; ternary handled via
  gemv_ternary.rs + dequant_ternary.rs.

## Process Lasso ruleset (established, user-built, verified correct)
- processName oxibonsai.exe: priorityClass High, ioPriority High,
  appPowerProfile "Bitsum Highest Performance", performanceMode true,
  probalanceExclusion true, NO cpuAffinity rule. First in appPowerProfileRuleOrder.
- Rationale: protection (no throttle, no core parking, fast mmap load), not acceleration.
  Name-based rule covers both `run` and `serve` invocations.

## Projections / levers
- Ternary-Bonsai-4B (~900MB): est ~4-5 tok/s. Ternary-Bonsai-1.7B (~390MB): est ~8-12 tok/s.
- AVX-512 tier would need Zen 4+ — 5900XT is Zen 3, capped at AVX2+FMA.
- Engine is ~7% of the DDR4-3200 memory-bandwidth floor (~39 tok/s) — upstream kernel
  work is the real headroom, not OS tuning.
