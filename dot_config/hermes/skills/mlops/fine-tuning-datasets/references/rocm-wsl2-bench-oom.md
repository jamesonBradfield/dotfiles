# WSL2 ROCm training bench — OOM diagnostics (2026-08-18)

Context: unsloth fine-tune bench inside WSL2 Ubuntu-24.04 (F:\WSL), unsloth 2026.8.18,
torch 2.9.1+rocm7.2.1 (official Radeon-on-WSL combo), librocdxg, gfx1101 enumeration,
RX 7700 XT. Native baseline for comparison: batch 1 x seq 8192 peaked 11.984 GiB and
completed; WSL card reports total 11.80 GiB.

## Confirmed facts

### 1. Env-var delivery channels (the gauntlet)

- `wsl.exe -d Ubuntu-24.04 -u root -- bash -lc '...'` is a NON-INTERACTIVE login shell:
  /root/.bashrc NEVER runs (only .bash_profile/.profile, and those source .bashrc only
  for interactive shells). The installer's HSA_ENABLE_DXG_DETECTION / TORCH_ROCM_AOTRITON
  exports in .bashrc are therefore dead for this launch pattern.
- `export VAR=1` INSIDE the bash -lc argument string is ALSO dropped. Verified by writing
  the env to a file from inside the distro (cat from Windows side, no gauntlet on read):
  `export TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1 HSA_ENABLE_DXG_DETECTION=1; { echo
  "AOTRITON=${...:-UNSET}"; ... } > /tmp/envtest.txt` → both printed UNSET.
- The ONLY verified-working channel: `os.environ.setdefault(...)` in the python script
  BEFORE `import torch`. Isolation test with the real import chain (torch → datasets →
  unsloth) printed "flag at torch import: 1" / "flag after unsloth import: 1".
- Practical alternative not yet needed: put the whole inner command in a script file under
  /mnt/c and invoke `wsl ... bash -lc 'bash /mnt/c/.../run.sh'` — one level of quoting.

### 2. AOTriton gate works in the WSL torch build

- Causal SDPA with flag set: UserWarning "Using AOTriton backend for Efficient Attention
  forward..." (aten/src/ATen/native/transformers/hip/attention.hip:1452), peak
  128 MB at B=2 H=16 N=4096 d=64; 240 MB at B=1 H=16 N=4096 d=256.
- Without the flag the same shapes would materialize B*H*N*N fp16 score matrices
  (~1-2 GiB), which is what killed the earlier native runs (MATH fallback).
- So in WSL the gate is NOT the limiter. The probe is reusable:
  scripts/sdp_attention_probe.py in this skill.

### 3. OOM run-by-run (all exited via torch.OutOfMemoryError, BENCH_EXIT echoed 0 — the
   `; echo` after python also captures the exit of the *echo* chain, don't trust it)

| Run | Config | Alloc at fail | Failing req | Card total | Notes |
|-----|--------|---------------|-------------|------------|-------|
| 1 | batch 2, seq 4096, no device_map | crash at LOAD (ValueError: modules on CPU/disk) | — | 12.67 GB | accelerate auto device_map mis-budgets under DXG → pass device_map="cuda:0" |
| 2 | batch 2, seq 4096, device_map="cuda:0" | 10.68 GiB | 300 MiB | 11.80 GiB | OOM inside sdpa_attention_forward |
| 3 | same as 2 + flags in launch line | same 10.68 GiB / 300 MiB | | | flags never arrived (gauntlet) |
| 4 | batch 1, seq 4096, device_map | 10.23 GiB | 1.08 GiB | 11.80 GiB | 1.08 GiB ≈ math score matrix H=16 N=4096 — but gate OPEN, so not attention |
| 5 | batch 1, seq 2048 + GC probe/force-enable | 10.80 GiB | 256 MiB | 11.80 GiB | GRAD_CKPT_ENABLED=False printed; force-enable did NOT fix the OOM → model floor dominates |
| 6 | probe run (config print) | — | — | — | crashed at load-probe: PretrainedConfig has no .get() → use getattr(config, "quantization_config") |
| 7 | probe run (fixed) | 10.80 GiB | 256 MiB | 11.80 GiB | **THE SMOKING GUN**: QAT_CONFIG confirms nf4/double_quant, Q_PROJ_DTYPE=torch.uint8 (4-bit real), MODEL_BYTES=10.03 GB (8.6 GB uint8 UNPACKED + 1.34 GB fp16 embeddings), MEM_AFTER_LOAD=10.14 GB. The model alone is ~10 GB; ~1.1 GiB remains. GC still False → force-enabled. |
| 8 | batch 1, seq 1024 + PYTORCH_ALLOC_CONF + GC force | 10.78 GiB | 128 MiB | 11.80 GiB | OOM — deprecation warning GONE (new alloc name landed, expandable segments ON) → PURE CAPACITY, not fragmentation. seq is irrelevant: model floor 10.03 + ~0.75 transient > 11.80 wall |
| 9 | towers DROPPED + batch 1, seq 4096 | 10.19 GiB | 370 MiB | 11.80 GiB | MEM_AFTER_TOWER_DROP=9.18 GiB (from 10.14, -0.96 GiB). STILL OOM: 331.82 free + 393.61 reserved-unalloc = 725 MiB "available" but 370 MiB FAILED → HIP driver pool exhausted beyond torch's accounting (~0.9 GiB unaccounted: 11.80−10.19−0.33−0.39) |
| 10 | towers DROPPED + batch 1, seq 2048 | 10.28 GiB | 512 MiB | 11.80 GiB | OOM: 711.73 free + 319.36 reserved-unalloc = 1.03 GiB "available" but 512 MiB FAILED — the driver-wall signature again, now at seq 2048 |
| 11 | same as 10 + .wslconfig memory 20->28GB, VM restart | 10.28 GiB | 512 MiB | 11.80 GiB | **BYTE-IDENTICAL failure (711.73/319.36/10.28)** — VM-RAM/GTT theory REFUTED. The DXG wall is not a host-RAM cap; the ROCm#6022 "memory=20GB covers it" note does not apply to this failure |
| 12 | towers dropped, seq 2048 + use_cache=False (all 3 gemma4 configs) + memory_summary on OOM | 10.28 GiB | 512 MiB | 11.80 GiB | **IDENTICAL OOM (570.78 free). use_cache=False is a NO-OP for the wall — the KV-shared cache was NOT the block.** Census: 10530 MiB allocated, 140 reserved segments, 84164 MiB tot-alloc vs 73633 tot-freed in the first step (bnb dequant churn); no single named 512 MiB block |
| 13 | towers dropped, seq 1024 + use_cache=False | 10.17 GiB | 558 MiB | 11.80 GiB | forward + backward COMPLETED — died in the LOSS (`compute_fused_ce_loss` line 124 fp32 upcast of logits). LOOKED like root cause; REFUTED by run 14 (segfault after the caught OOM = HIP teardown crash) |
| 14 | towers dropped, seq 2048 + kernel TRITON CE loss (KERNEL_LOSS_PATCHED) | 10.28 GiB | 512 MiB | 11.80 GiB | **BYTE-IDENTICAL to runs 10-12 (711.74 free / 319.36 reserved / 10.28) with a near-zero-buffer loss → the 512 MiB request is the ALLOCATOR GROWING the heap, not any tensor. DXG heap cap confirmed as the binding constraint; the loss was a red herring** |
| 15 | towers dropped, seq 2048 + padding_free=True + NATURAL_TOKENS/PADDING_FREE probes | ? | ? | 11.80 GiB | IN FLIGHT at session close — last untested lever (unpadded batches shrink the activation transient ~3-4x if examples are ~400-700 tokens). Check wsl_bench15.log |

- Native comparison: batch 1 x seq 8192 = 11.984 GiB max alloc, completed on a ~12.0 GiB
  card. WSL batch 1 x seq 4096 (HALF the tokens) at 10.23 GiB ≈ 4 GiB more per token —
  this is the real anomaly, not the 0.2 GiB card difference.
- **ANOMALY RESOLVED (run 7)**: there is no per-token anomaly. bnb 4-bit on ROCm stores
  weights UNPACKED as uint8 — ~1 byte/param, not 0.5. The 8.6B gemma4 = 10.03 GB
  (8.6 GB uint8 + 1.34 GB fp16 embeddings; nf4/double_quant confirmed via
  quantization_config, dtype torch.uint8). Native's 11.984 GiB at 2x tokens = 10.03 GB
  model + ~2 GB activations/optimizer at seq 8192. WSL at batch 1 x seq 4096 = 10.23 GiB
  = 10.03 GB model + ~0.2 GiB before the first backward even started — of course it OOMs.
  torch's OOM accounting also shows ~0.6 GiB invisible DXG/driver overhead (allocated +
  free < reported total 11.80 GiB), shrinking real headroom further.

### 4. Misc

- torch 2.9.1: "PYTORCH_CUDA_ALLOC_CONF is deprecated, use PYTORCH_ALLOC_CONF instead".
  Script-side setdefault of either works (warning proves delivery).
- 4-bit loading is REAL in WSL (quantization_config nf4, dtype uint8) — the big memory
  number is the UNPACKED uint8 storage (~1 byte/param), NOT a quantization failure.
- Probe gotcha: model.config is a PretrainedConfig (Gemma4Config), not a dict —
  `model.config.get(...)` raises AttributeError; use getattr(config, "quantization_config").

## Resolved / open (session ended 2026-08-18)

- Speed verdict: STILL OPEN — no real training step ever completed (every run OOM'd before
  step 1 finished). The WSL-vs-native s/it comparison is undecided.
- Run 8 RESOLVED: seq 1024 OOM'd (10.78 GiB, 128 MiB req). The earlier "seq 1024 is likely
  the ceiling" guess was WRONG — without dropping towers, NOTHING below 2048 fits either.
- Runs 10-11 RESOLVED: towers dropped + seq 2048 STILL OOMs (10.28 GiB, 512 MiB req vs
  1.03 GiB torch-visible "available"), and .wslconfig memory 20->28GB changed NOTHING
  (byte-identical numbers across a VM restart). Two theories REFUTED:
  (a) VM-RAM/GTT cap — the DXG wall is not host-RAM-bound; the ROCm#6022 "memory cap"
  workaround note from the plan does not apply to this failure;
  (b) attention gate as the OOM cause — discriminating probe (scripts/sdp_attention_probe.py
  pattern): AOTriton backend engages for BOTH calling conventions at the training shape,
  attn_mask peak 92 MB / is_causal peak 68 MB (warning "Using AOTriton backend for
  Efficient Attention forward"), so the training-path 512 MiB alloc is NOT a math score
  matrix.
- REFUTED hypothesis (run 12): the KV-shared cache as the 512 MiB block. use_cache=False
  forced on ALL THREE gemma4 config layers (model.config, config.text_config,
  language_model.config) changed NOTHING — identical 512 MiB OOM. Census on OOM:
  10530 MiB allocated / 140 reserved segments / 84164 tot-alloc vs 73633 tot-freed in the
  first step (bnb dequant churn).
- **REFUTED (runs 13-14) — the loss was NOT the 512 MiB block**: run 13 died in
  `compute_fused_ce_loss` line 124 `cross_entropy(logits.view(-1, 262144).float().contiguous())`
  after forward+backward completed at 10.17 GiB (seq 1024), which looked like the smoking
  gun. Run 14 replaced the loss with unsloth.kernels' Triton fused CE (near-zero buffer,
  KERNEL_LOSS_PATCHED printed) and STILL OOM'd byte-identically (512.00 MiB @ 10.28 GiB,
  711.74/319.36). The ~512 MiB request = caching-allocator heap GROWTH (expandable_segments
  new segment); the DXG driver refuses past ~10.5-11 GiB committed no matter the buffer.
  **Lesson: a named traceback on a reproducible OOM is not proof the named op is the cause
  — substitute the op; if the numbers are byte-identical, the wall is the allocator.**
  See references/unsloth-fused-loss-patch.md for the patch mechanism (still a valid
  memory-light knob, just not the binding constraint here).
- **Open (run 15, in flight at session close)**: padding_free=True on UnslothTrainer —
  unsloth's collator pads batches to max_seq_length by default; batch 1 + natural
  ~400-700-token examples means unpadded training shrinks the transient ~3-4x and may
  finally fit. Unsloth auto-enables padding-free unless blocklisted (gemma2, gpt_oss;
  gemma4 not listed). UNVERIFIED — check wsl_bench15.log before drawing conclusions.
- **The real lever: drop the vision/audio towers after load.** `del model.vision_tower /
  audio_tower / embed_audio / embed_vision` (unwrapped model; fall back to
  getattr(model.model, name)) + gc.collect() + torch.cuda.empty_cache() — text-only
  training never touches them (proven by the text-only GGUF merge/serve). Measured:
  10.14 → 9.18 GiB (-0.96 GiB). With towers dropped, seq 4096 (run 9), seq 2048 (runs
  10-12 use_cache off, run 14 kernel loss) all still OOM'd; seq 1024 (run 13) got through
  forward+backward then died in the loss (red herring — see REFUTED bullet above).
- Runs 10-14 all OOM'd (towers dropped, use_cache off, kernel loss). Remaining levers:
  (1) padding_free=True (run 15, in flight at close — check wsl_bench15.log); (2) quantize
  the 1.34 GB fp16 embeddings (non-standard bnb — manual Params4bit + forward patching);
  (3) accept that WSL cannot fit the 8.6B 4-bit gemma4 on this card (DXG wall
  ~10.5-11 GiB torch-committed vs model+transient ~10.6) and take the native path, which
  already completes (183 s/it avg, 274/274).
- Driver-wall finding: torch "free + reserved-unallocated" can exceed REAL headroom —
  run 9 showed 725 MiB torch-visible available yet a 370 MiB request failed; run 14 proved
  the same for a 512 MiB request with a memory-light loss. The HIP driver pool is
  exhausted first (~0.6-0.9 GiB unaccounted vs the reported 11.80 GiB total).
- Unsloth's TRAINING attention path (vs the bare-F.sdpa probe) still never logged the
  "Using AOTriton backend" warning — open question, but attention is NOT the OOM cause
  (the is_causal probe engaged AOTriton at 68 MB peak; the wall is the heap cap).

## Bench hygiene (already in SKILL.md, repeated here)

- Bench copy = sed-translate Windows paths to /mnt/... forms; cap with max_steps=8;
  ALWAYS redirect OUT to a scratch dir (a capped run still runs the final
  save_pretrained and would overwrite the real LoRA).
- Log inside WSL (/mnt/c/AI/... .log) to avoid UTF-16/MSYS mangling of wsl.exe stdout
  (also pipe wsl.exe output through `tr -d '\0'`).
- Probe BEFORE theorizing about OOMs: quantization_config, MODEL_BYTES
  (sum(p.numel()*p.element_size())), a layer-0 q_proj weight dtype, max_memory_allocated
  after load — 7 runs were wasted guessing before the probe run settled it in one shot.
