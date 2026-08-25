# llama-swap on the 7700 XT rig — detailed recipe

Session-verified (2026-08, Bonsai-27B-Q1_0 integration). Box: RX 7700 XT 12GB / Ryzen 9 5900XT,
Windows, llama-swap as NSSM service on `0.0.0.0:9081`, config `~/.config/llama-swap/config.yaml`
(24 entries as of this session).

## Known-good launcher bat (PrismML HIP build)

`C:/AI/llama-prism/llama-swap-bonsai-launcher.bat` — pattern to copy per entry:

```bat
@echo off
set HIP_PATH=C:\Program Files\AMD\ROCm\7.1
set ROCM_PATH=C:\Program Files\AMD\ROCm\7.1
set PATH=%HIP_PATH%\bin;%PATH%
set ROCBLAS_TENSILE_LIBPATH=C:\Program Files\AMD\ROCm\7.1\bin\rocblas\library
"%~dp0llama-server.exe" %*
```

Env vars are identical to what the terminal tool needs pre-exported when running
llama-server directly from bash.

## Config entry that went live

```yaml
"bonsai-27b":
  name: "Bonsai-27B Q1_0 @32k (PrismML HIP, 46 tps)"
  cmd: |
    C:/AI/llama-prism/llama-swap-bonsai-launcher.bat
    --port ${PORT}
    --model F:/models/Bonsai-27B-Q1_0.gguf
    --ctx-size 32768
    --n-gpu-layers 99
    --flash-attn on
    --reasoning-budget 1024
    -np 1
```

Note: no prompt-cache flags on this entry (other entries append `--cache-reuse 256
--cache-prompt --cache-ram ... --cache-disk C:/AI/.prompt-cache ...` — add per-model).

## Restart + verify sequence

```bash
# admin shell (System error 5 from a normal shell):
net stop llama-swap && net start llama-swap
# then:
curl -s http://127.0.0.1:9081/v1/models | python -c "import json,sys; d=json.load(sys.stdin); print(len(d['data']), [m['id'] for m in d['data']][-3:])"
hermes config set model.default bonsai-27b   # affects NEW sessions only
```

Smoke test through the proxy (first call pays model load):

```bash
curl -s --max-time 150 http://127.0.0.1:9081/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"bonsai-27b","messages":[{"role":"user","content":"Reply with exactly: OK"}],"max_tokens":500,"temperature":0}'
```

## Spawn-test recipe (verify a launcher before trusting the config)

The bat must be exercised exactly the way llama-swap invokes it (plain cmd, no bash env):

```bash
# CRITICAL: single-slash /c. `cmd //c` drops to an interactive prompt in this MSYS build.
cmd.exe /c "C:\path\to\launcher.bat --port 9095 --model F:/models/X.gguf --ctx-size 32768 --n-gpu-layers 99 --flash-attn on -np 1" &
sleep 35
curl -s http://127.0.0.1:9095/health          # expect {"status":"ok"}
# tiny completion, read timings.predicted_per_second, then kill the session
```

Static pre-check script (parses config, verifies launcher form `%~dp0...%*`, exe + model exist,
no drafter/cache strays) caught everything before the live test.

## Measured numbers (Bonsai-27B-Q1_0, PrismML HIP, 7700 XT)

- Plain: **46.4-47.1 t/s**, ~7GB VRAM, ~0 GB RAM @ 32k ctx.
- With dspark drafter (`-md Bonsai-27B-dspark-Q4_1.gguf --spec-type draft-dspark
  --spec-draft-n-max 4`): **13.7 t/s**, 18GB RAM + all 12GB VRAM, 0.79-0.82 accept.
  Root cause in drafter log: `draft-dspark: raising draft ctx n_batch 2048 -> 32772`
  (full-context staging of feature buffers for 5 captured layers; scales with ctx).
  Drafter also warned `n_ctx_seq (32768) > n_ctx_train (4096)`.
- Conclusion: drafter is a NET LOSS on this card despite high acceptance. Measure both.

## Measured numbers (Ternary Bonsai-27B TQ2_0, PrismML HIP, 7700 XT, 2026-08-24)

- Plain @32k (f16 KV): **24.6-24.8 t/s**. Plain @131k (q8_0 KV): **18.2 t/s empty ctx**,
  **14.95 t/s at 10k fill** (attention cost scales with fill; 131k q8_0 KV = 4 GiB,
  model 6.67 GiB, fits 12 GB). Prefill @10k: ~144 t/s.
- With dspark drafter @32k: **5.9-8.1 t/s (3x slower)**, draft acceptance 0.5345
  (271/507) — worse accept than the Q1_0 pairing (0.79-0.82). Same staging root cause;
  at 131k the capture buffers would scale ~4x worse.
- MTP: vinpix Ternary-Bonsai-27B-MTP-TQ2_0.gguf (8.18 GiB) does NOT fit 12 GB at 131k
  (8.18 + 4 GiB q8_0 KV ≈ 13.5 GiB); only feasible <=64k with q4_0 KV, and the model
  card disclaims speedup (grafted, non-jointly-trained predictor).
- Conclusion: all three 27B spec options measured — none (best), dspark (3x loss),
  MTP (does not fit at 131k). The 18 t/s @131k ceiling is VRAM-bandwidth-bound
  (6.67 GiB model read per token on 432 GB/s), not a config issue.

## Thinking-model quirk (Bonsai / qwen35 family)

Without `--reasoning-budget N` all tokens go to `reasoning_content` and `content` comes back
empty (`finish_reason: length`). With budget 1024: proper code answers. Chat template is
`<|im_start|>...<|im_end|>` with `<think>`. KV cheap (hybrid GDN), 256k train ctx, but run at 32k.

## Build notes

- **PrismML HIP build** `C:/AI/llama-prism/` (release prism-b9599-9ca265a, 2026-08-01) is the
  working binary: qwen35 arch + draft-dspark support. Official mainline and the rocmfpx fork
  do NOT load the dspark drafter GGUF (rocmfpx's dspark code expects DeepSeek-V4-style tensor
  names `markov_w1/w2`, `conf_proj` and lacks log-SNR conditioning — arch mismatch, real porting
  work, not a config flag). Use PrismML for anything dspark.
- Drafter GGUF (arch `dspark`, 6 blocks): `F:/models/Bonsai-27B-dspark-Q4_1.gguf` (1.7GB).

## Bonsai-8B + dspark hunt (2026-08-14, test pending at session end)

Goal: does Bonsai-8B-Q1_0 + a dspark drafter beat 27B plain (46-47 t/s) as a coding model?

- **Bonsai-8B is qwen3 arch, NOT qwen35 like the 27B** (`prism-ml/Bonsai-8B-unpacked/config.json`):
  hidden 4096, 36 layers, 32 heads / 8 kv, head_dim 128, vocab **151669**, ctx 65536.
  `prism-ml/Bonsai-8B-gguf` carries `Bonsai-8B-Q1_0.gguf` (1158.7 MB).
- **No Bonsai-8B-specific dspark drafter exists on HF** (checked Danny-Dasilva's full repo list
  and `?search=Bonsai-8B-DSpark` — only 27B pairs). Danny-Dasilva's dspark GGUFs are all
  Qwen3-8B/14B-antidoom or 27B Bonsai.
- Only dimension-compatible candidate: `ankk98/dspark-qwen3-8b-block7-Q4_K_M-GGUF` (1528.4 MB),
  converted from `deepseek-ai/dspark_qwen3_8b_block7`. Remote header probe (see
  hf-repo-downloads skill `scripts/gguf-remote-head.py`) showed: arch `dspark`, 5 blocks,
  embd 4096, 32/8 heads, k/v 128, block_size 7, markov_rank 256, confidence_head_with_markov,
  target_layers `[2,10,18,26,34]`, vocab **151936**, `n_ctx_train 40960`.
- **Compatibility risks**: vocab 151936 vs main 151669 (267-token delta — possible load
  rejection); drafter metadata uses `enable_confidence_head`/`confidence_head_with_markov`
  naming and has NO `mask_token_id`/`log_snr_conditioning` keys (the 27B drafter had
  `dspark.confidence_head`, `mask_token_id=248319`, `log_snr_conditioning` — key naming differs
  between dspark drafter lineages). Same arch + dims is necessary but not sufficient for
  speculative drafters.
- Files downloaded to `F:/models/` (`Bonsai-8B-Q1_0.gguf`, `dspark_qwen3_8b_block7.q4_k_m.gguf`);
  load test (`-m Bonsai-8B-Q1_0.gguf -md dspark_qwen3_8b_block7.q4_k_m.gguf --spec-type
  draft-dspark --spec-draft-n-max 4` per the 27B recipe, `--reasoning-budget 1024`) was the
  next step and had NOT run when the session ended. Verify load + measure tps vs 27B plain
  before declaring a winner.

## qwen35 MTP serving recipe (Qwen3.5-9B family, verified 2026-08-17)

Any Qwen3.5-9B model with MTP heads (GGUF `qwen35.nextn_predict_layers >= 1`) serves on the
ROCmFPX fork with native MTP speculative decode:

    --ctx-size 65536 --n-gpu-layers 99 --flash-attn on -ctk q8_0 -ctv turbo3 \
    --spec-type draft-mtp --spec-draft-n-max 3 --reasoning-budget 1024 -np 1

Verified entries: `dsv4-pro-q4km` (DeepSeek-V4-Pro distill, `--reasoning-budget 2000`) and
`heretic-3.5-9b` (Qwen3.5-9B "DS9 USS Defiant NM" NeoMax merge, `--reasoning-budget 1024`,
39.8 tps). Both are plain `qwen35` arch — the "NeoMax"/"MTP" names in the filenames are merge
branding, NOT a separate fork. Read the header (scripts/gguf-header.py) to confirm before assuming.

Current config conventions (post-2026-08-03 rewrite): entries live under a top-level `models:` key,
use `cmd: |` block scalars with FORWARD-slash paths (`C:/AI/...`, `F:/models/...`), and each carries a
`description:` field alongside `name:`. Primary launcher is
`C:/AI/llama-rocmfpx/build-rdna3/bin/llama-swap-launcher.bat`, which appends prompt-cache flags
(`--cache-reuse 256 --cache-prompt --cache-ram 4096 --cache-disk C:/AI/.prompt-cache ...`) AFTER `%*`.

## Ternary Bonsai-27B TQ2_0 @131k (added 2026-08-24, verified through the live proxy)

Model: `F:/models/Ternary-Bonsai-27B-Q2_0.gguf` (6833 MB = 6.67 GiB, ~2.06 bpw). Header facts that
matter (read them, don't trust the filename or pasted specs): arch `qwen35`, 64 layers, **24 q-heads
/ 4 kv-heads**, `attention.key_length`/`value_length` = **256**, `full_attention_interval = 4` →
16 of 64 layers carry KV (hybrid SSM: conv_kernel 4, state_size 128, group_count 16, time_step_rank
48, inner_size 6144), `context_length` 262144, vocab 248320, chat template `thinking = 1`.
The "Q2_0" in the name is TQ2_0 (ggml type 42, upstream numbering, WHT/PolarQuant 2.06 bpw), NOT
legacy Q2_0.

**Build selection (measured)**: loads ONLY on the PrismML HIP build (`C:/AI/llama-prism/`). The
thetom fork rebadges type 42 as its own `TURBO2_0` (KV-cache type) → `unknown type turbo2` warning
+ warmup fatal in ggml-cpu/ops.cpp (see SKILL.md type-collision pitfall). A bat placed in the thetom
build-hip dir therefore crashes at warmup even though the model is fine — put the entry on the prism
launcher.

**KV sizing (hybrid formula)**: per-token f16 KV = full_attn_layers(16) × kv_heads(4) ×
key_length(256) × 2 B × 2 (K+V) = 64 KiB/token. @131072 → 8 GiB f16 (OOM), 4 GiB q8_0 (fits,
verified: ~11 GiB of 12 total with the 6.67 GiB model). Prism build cache types stop at q8_0 (no
turbo KV): f32/f16/bf16/q8_0/q4_0/q4_1/iq4_nl/q5_0/q5_1. q8_0/q8_0 is the sweet spot at 131k.
Context checkpoints in the log are a fixed ~149.6 MiB each regardless of token count — do NOT use
them to estimate per-token KV.

Config entry (live; first call pays ~6 s model load):

```yaml
"bonsai-27b-ternary":
  name: "Bonsai-27B Ternary TQ2_0 @131k (q8_0 KV, PrismML HIP)"
  cmd: |
    C:/AI/llama-prism/llama-swap-bonsai-launcher.bat
    --port ${PORT}
    --model F:/models/Ternary-Bonsai-27B-Q2_0.gguf
    --ctx-size 131072
    --n-gpu-layers 99
    --flash-attn on
    -ctk q8_0 -ctv q8_0
    --cache-reuse 256
    --reasoning-budget 1024
    -np 1
```

Measured (PrismML HIP, 7700 XT, 2026-08-24):
- 2048 ctx: 27.0 tps decode. 131072 ctx, empty: ~18.2 tps. 131072 ctx, 10k-token fill: prefill
  ~144 tps (10k in ~64 s), decode 14.95 tps. Decode falls with ctx fill (27 → 18 → 15) — expect
  ~15 tps at deep fill for agentic work. All in-VRAM (no GTT collapse).
- Thinking model: `max_tokens` must exceed the reasoning budget or `content` comes back empty
  (budget consumed first) — smoke-test with max_tokens 1500+.
- Contrast with the Q1_0 sibling (46 tps @32k): ternary buys quality + 131k context at ~1/3 the
  decode speed. Both stay resident only if you accept the VRAM cost (6.67 + 3.6 GiB + KVs > 12).

Misc: `llama-swap -listen 127.0.0.1:<testport> -config <path>` validates the config with the Go
parser (27 entries incl. this one). The MSYS/rtk hook can mangle quote-in-quote grep patterns
(`grep -c '"entry"'` returned 0 while the entry existed) — verify config state with plain patterns
or read_file before concluding the file changed.
