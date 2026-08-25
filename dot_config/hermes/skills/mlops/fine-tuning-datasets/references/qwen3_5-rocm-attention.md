# Qwen3.5 / Qwen3.8 head_dim-256 ROCm training: kernel-discovery evidence (2026-08-19)

Measured on the RX 7700 XT (gfx1102), native Windows ROCm, unsloth_studio env
(torch 2.11.0+rocm7.13.0, triton 3.7.1, unsloth 2026.8.18), model
`F:/models/hf/Qwen3.8-9B-Distill` (= empero-ai/Qwen3.8-9B, creator rename,
sha256 90d46f174c3cfc0d29a782f49402d7474f46c035df29afd0c815240427f6f062),
dataset `train_hf.jsonl` (1090 Hermes FC examples), script `qwen38_train.py`.

## The problem: per-shape Triton-JIT compile storm

Qwen3.5 uses head_dim **256**. The AOTriton prebuilt images ship ONLY
`bf16@16_128` kernels (verified: `torch/lib/aotriton.images/amd-gfx11xx/flash/attn_fwd/`
contains only `*16_128*` variants). There is no flash kernel for head_dim 256
anywhere: AOTriton images don't have it, so `TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1`
has nothing to unlock. SDPA then falls back to torch's Triton-JIT flash kernel,
which recompiles per (M, seq) shape. Signature in the training log: endless
`a_grid_desc_m_ak_container_{M, 32}` / `e_grid_desc_mblock...` lines (these are
the Triton SDPA tile descriptors — NOT FLA, see below).

Evidence:
- Run with AOTriton flag only: step 1 never completed in 35+ min (compile storm).
- The flag=0 runs STILL showed the same grid_desc spam → the env var never
  controlled this path; only the in-script backend flags do.

## The fix (verified): force math SDPA in-script

```python
import torch
torch.backends.cuda.enable_flash_sdp(False)
torch.backends.cuda.enable_mem_efficient_sdp(False)
torch.backends.cuda.enable_math_sdp(True)
```

Math attention at seq 4096: score matrix = 16 heads × 4096² × 2 bytes = 537 MB,
materialized briefly per layer — fits under the 11.98 GiB wall (model 9.18 GiB
towers-dropped baseline + activations). No Triton compile at all → grid_desc
spam disappears (verified `grep -c grid_desc` = 0).

## FLA (flash linear attention) — keep it ON

24 of 32 layers are `linear_attention` (gated-deltanet); only 8 are
full_attention. Unsloth vendors FLA kernels (`unsloth_zoo/_vendored/fla`) and
enables them by default; they compile silently and are FAST (chunked-parallel
vs the sequential pure-torch fallback). `UNSLOTH_DISABLE_HOPPER_FLA_BWD=1`
forces the pure-torch path — step 1 measured 8:25 (pure-torch) vs **4:56**
(FLA). The FLA kernels are NOT the source of grid_desc spam.

## Smoke run table (step 1, same deterministic loss 0.6483 every time)

| Config | Step 1 | Notes |
|---|---|---|
| AOTriton flag=1 (script default) | 35+ min, never completed | Triton-JIT SDPA + everything compiling |
| flag=0, FLA off | 8:25 | pure-torch deltanet sequential floor |
| flag=0, FLA on, math forced | **4:56** | winner — full run uses this |
| flag=0, FLA on, math forced | — | packing=True ignored (processor model) |

Steady state: steps stay elevated while new sequence lengths compile (epoch 1),
fall toward the floor as shapes repeat — same curve as the E4B (338s → 92s).
Target 120-250 s/it steady → 274 steps ≈ 11-18 h for 2 epochs. Checkpoints
every 50 steps (save_steps=50, total_limit=3) make epoch-1-only a safe fallback.

## Other landmines hit (all fixed in qwen38_train.py)

- **Qwen3VLProcessor**: `from_pretrained` returns a processor, not a tokenizer.
  `len(processor)` raises TypeError. Unwrap `processor.tokenizer` for vocab ops
  (add_special_tokens, resize, convert_ids_to_tokens, eos_token_id).
- **Chat template args**: model chat_template.jinja renders tool calls as
  `<tool_call><function=name><parameter=key>value</parameter></function></tool_call>`
  and iterates `tool_call.arguments|items` — arguments MUST be a dict, not a
  JSON string (`TypeError: Can only get item pairs from a mapping.`). The
  converter's json.dumps of args was the bug; pass the dict through.
- **AutoProcessor import crashes in probe scripts**: `torch._C._distributed_c10d`
  is missing from this ROCm-Windows build (no torch.distributed compiled);
  transformers auto-classes → torchao → torch.distributed chain dies even with
  torch imported first. The training script is unaffected (unsloth never takes
  that path). Don't build render-check probes on AutoProcessor — print a
  rendered sample from inside the training script instead (debug print before
  trainer.train()).
- **uv launcher shim**: studio `Scripts/python.exe` re-execs the real
  Python312 (`C:/Users/mcraf/AppData/Local/Programs/Python/Python312/python.exe`).
  Process trees: bash wrapper → shim → Python312. GPU-engine counter filters
  (`InstanceName -match 'pid_N'`) must use the real grandchild PID, and the
  shim's child is where CPU/WS live.

## Launch (full run) — MUST be detached from the Hermes session

**Do NOT launch via terminal(background=true).** Session-scoped background processes
are reaped silently when the launching session closes — MEASURED 2026-08-19: the first
full run died at step 1/274 this way (log stopped mid-write, no traceback, process
gone). Launch detached instead:

1. Launcher bat `C:\AI\unsloth-dataset\relaunch_qwen38.bat`:
   ```bat
   @echo off
   cd /d C:\AI\unsloth-dataset
   set PYTHONUNBUFFERED=1
   "C:\Users\mcraf\.unsloth\studio\unsloth_studio\Scripts\python.exe" qwen38_train.py 0 > qwen38_train_full.log 2>&1
   ```
   (argv 1: smoke step count, 0 = full 274-step run)
2. Spawn: `powershell Start-Process -FilePath "C:\AI\unsloth-dataset\relaunch_qwen38.bat" -WindowStyle Hidden`
3. Verify ~90 s later: `Get-CimInstance Win32_Process | ? { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'qwen38_train' }` shows a PID with GBs of WS, and the log shows "Loading weights: N/760" advancing. The .bat's child python survives session close.

No AOTriton env var needed (script sets it via setdefault, harmless); the
in-script backend flags are the actual fix. Monitor:
`tr '\r' '\n' < qwen38_train_full.log | grep -oE ' [0-9]+/274 \[[^]]*\]' | tail -1`
