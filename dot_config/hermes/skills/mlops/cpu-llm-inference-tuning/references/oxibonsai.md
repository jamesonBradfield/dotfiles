# OxiBonsai — session detail (measured 2026-08-11)

## What it is
OxiBonsai v0.2.3 — zero-FFI pure-Rust inference engine for PrismML's sub-2-bit Bonsai
family (Q1_0_g128 1-bit, TQ2_0_g128 ternary ~1.585 bit). Full Qwen3 arch (GQA, SwiGLU,
RoPE, RMSNorm). CPU SIMD (AVX2+FMA / AVX-512 / NEON), Metal, CUDA (only `native-cuda`
is real GPU; the scirs2 `cuda` tier falls back to CPU). GitHub: cool-japan/oxibonsai
(default branch master). Apache-2.0, ~197k lines Rust, 5,158 tests.

## Install & paths (user's box)
- Binary: C:\Users\mcraf\scoop\apps\rustup\current\.cargo\bin\oxibonsai.exe
  (installed via `cargo install oxibonsai-cli`)
- Model: C:\Users\mcraf\Downloads\Bonsai-8B-Q1_0.gguf (1105 MB on disk)
- Tokenizer: C:\Users\mcraf\.config\hermes\oxibonsai\tokenizer.json
  (Qwen3 BPE: 151643 vocab + 26 added = 151669 — EXACT match to tensor vocab;
  the one shipped via `oxibonsai tokenizer download` works too)
- WARNING: `.config/hermes/oxibonsai/` is the DOCS-RAG MCP folder — it runs
  llama-swap (GPU llama.cpp), NOT the oxibonsai engine. Same name, separate things.

## Measured baselines (Ryzen 9 5900XT, 16C/32T Zen 3, AVX2+FMA tier)
- Kernel benchmark (no weights): 181.7 t/s (200 tokens in 1.10s, warmup 20)
- Real decode Bonsai-8B Q1_0: 2.5 t/s — BUT measured with a BROKEN setup
  (no tokenizer found -> raw token IDs, prompt_len=1). A proper tokenized run was
  still in flight when the session ended. RE-MEASURE before trusting any number.
- Model load: ~0.7s from mmap (Defender exclusion of the GGUF matters for first pass).
- Tuning A/B results: NOT yet collected. The Process Lasso recipe in SKILL.md is
  the plan, not a validated outcome.

## Model metadata (Bonsai-8B-Q1_0.gguf)
Qwen3 arch, 36 layers, hidden 4096, Q heads 32, KV heads 8, head dim 128,
vocab 151669 (tensor; GGUF metadata says 151936 — benign mismatch, engine warns),
max ctx 65536, intermediate 12288. Tensors: 254 Q1_0_g128 + 145 F32.

## Quant families
- Q1_0_g128: 1.0 bit/weight, 128-weight blocks + FP16 group scale. Bonsai-8B = 1.15 GB.
- TQ2_0_g128: ~1.585 bit/weight, 34 B per 128 weights + FP16 scale.
  Ternary-Bonsai-8B ~1.75 GB / Ternary-4B ~900 MB / Ternary-1.7B ~390 MB.
  Ternary trades ~+600 MB for ~+5 benchmark points vs 1-bit.
- Ternary ships as unpacked safetensors -> `oxibonsai convert --quant tq2_0_g128`
  (or scripts/download_ternary.sh) to repack GGUF. ONNX (MatMulNBits bits=2) also supported.

## Useful commands
- oxibonsai benchmark --tokens N --warmup N   (no weights needed; kernel ceiling)
- oxibonsai info -m <model> [--json]           (Windows path required!)
- oxibonsai run -m <model> --tokenizer <path> -p "<prompt>" --max-tokens N --temperature 0.0
- oxibonsai tokenizer download / info
- oxibonsai serve                              (OpenAI-compatible /v1/chat/completions, SSE,
                                               /v1/models; health endpoint; Prometheus gauges)
- oxibonsai chat / repl / image (Bonsai-Image TE->DiT->VAE->PNG) / quantize / validate / convert
- Auto-loads .env from cwd or parents; env var OXI_MODEL supplies the default -m.
- Sampling presets: Greedy 0.0, Balanced 0.7/40/0.9, Creative 1.0/100/0.95, Code 0.2/10/0.8.

## Log noise to ignore
- `[rtk] /!\ No hook installed` — rtk token-saving tool, not the engine.
- "uploading model weights to GPU ... complete" appears even when the CPU
  AVX2+FMA tier is selected; trust the `kernel="Q1_0_g128 AVX2+FMA (256-bit)"` line.
