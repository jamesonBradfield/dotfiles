# ROCm Windows attention gate (AOTriton) — why AMD fine-tunes crawl

Researched 2026-08-18 (primary sources: unsloth PRs, AMD docs, local measurement).
Answer to "why is Unsloth training so slow on my 7700 XT / would Strix Halo fix it?": NO hardware
limit — a SOFTWARE gate in torch forces attention onto the O(N^2) MATH kernel.

## The gate

On ROCm builds, torch hides its fused flash / mem-efficient SDPA kernels behind
`TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1`, read ONCE while torch's C++ extension loads.
Gate shut -> every sub-quadratic backend declines -> SDPA falls back to MATH, which materializes
the full B x H x N x N score matrix. Training pays it TWICE (fwd + bwd scores).

Measured (unsloth PR #8821, torch 2.11.0+rocm7.13.0 — the EXACT build this box runs,
B=1 H=16 N=9408): math 387.2 ms / 12.14 GiB vs flash 17.3 ms / 0.18 GiB vs mem_efficient
24.6 ms. Accuracy diff = fp16 epsilon (2^-13). So up to ~22x / 67x memory.
Score matrix alone: 32-head fp16 = 1.07 GB @ 4k tokens, 4.3 GB @ 8k, 17.2 GB @ 16k.

Consequence on this box: step time scales QUADRATICALLY with sequence length under MATH.
The 268 -> 87 s/it collapse mid-run was long examples being front-loaded in the source file,
not a config change. "Overhead-bound" was the wrong label; it is length-bound via O(N^2) MATH.

## Verified locally (2026-08-18)

- Trainer process (launcher spawns Python312) has `aotriton_v2.dll` loaded, resolved from
  `C:\Users\mcraf\.unsloth\studio\unsloth_studio\Lib\site-packages\torch\lib\`,
  with `aotriton.images\amd-gfx11xx\` beside it -> gfx1102 (7700 XT) kernels EXIST in the wheel.
- Check: `(Get-Process -Id <pid>).Modules | ? ModuleName -match 'aotriton'` + list the
  `aotriton.images` dir next to the DLL.
- Installed unsloth-2026.8.18 does NOT contain the gate-fix (PRs #8821/#8922 still open,
  unmerged) -> the env var MUST be set by the training script itself, before any torch import
  (os.environ.setdefault at the very top; torch reads it once at extension load).
- PR author confirmed on this exact wheel, Windows: 16/16 forced flash/mem_efficient calls fail
  with gate shut ("No available kernel"), 16/16 pass with it open.

## What to do

`train_hf_fast.py` = batch 2 + grad-accum 4 + seq 4096 + the flag. Bench it after any current run:
launch with a 5-10 step budget, compare s/it vs the MATH-path baseline, sanity-check loss
direction + grad_norm. Expected 2-4x+ on steps; fall back to known-good config if it crashes
or helps nothing (gate was not the whole story).

## AMD official support matrix (as of ROCm 7.2.1 / docs 'latest')

- Windows PyTorch support: ONLY gfx1150/gfx1151 = Ryzen AI Max+ 395 / Max 390 / Max 385 /
  AI 9 HX 375/370/365 / HX 475/470/465. PyTorch 2.9.1 + ROCm 7.2.1, Python 3.12, FP16 only.
  Footnote: "the entire ROCm stack is not yet supported on Windows."
- Radeon dGPUs (gfx110x/gfx120x incl. our 7700 XT) are NOT in the Windows matrix. Our working
  stack = unsloth Studio community build (torch 2.11.0+rocm7.13.0) — beyond AMD's official line,
  which explains TDR storms, BNB_ROCM_VERSION hack, the gate, etc.
- Ryzen Windows limitations page, verbatim: "No ML training support", only Python 3.12, no
  torch.distributed, "only LLM batch sizes of 1 are officially supported", disable WDAG + Smart
  App Control. Linux: "lower than expected performance" on some LLM workloads for the MAX+ 395.
- Strix Halo verdict: capacity machine (up to 128 GB unified, GTT-backed, ~50% RAM default,
  expandable via TTM pages limit), NOT a training-speedup (40 RDNA3.5 CUs < 54-CU 7700 XT, and
  no training on Windows at all). Same torch gate applies.
- Radeon on Linux = full training support; Windows = inference-flavored PyTorch only.
- AMD docs URLs block curl (empty responses) — use the browser. rocm.docs.amd.com ReadTheDocs
  pages have a OneTrust cookie overlay: click "Reject All" before clicking nav elements.

## Diagnostic probes that work on this box

- GPU duty: `Get-Counter '\GPU Engine(*)\utilization percentage'` — instance
  `pid_<pid>_..._eng_2_engtype_compute` is the trainer's compute engine. Duty ~90% while slow
  does NOT disprove the gate: duty measures busy-time, not useful work (wasteful kernels still
  peg the engine). 26% launch gaps = more evidence of the un-fused path.
- Disk: `Get-Counter '\PhysicalDisk(*)\Disk Bytes/sec'` — instance names are `<disk#> <letter>`,
  e.g. `0 f:`. F: at 0 bytes/sec during steps = model in VRAM, dataset in RAM, no checkpoints.
- Threads: `(Get-Process -Id <pid>).Threads.Count` (100+ normal); CPU delta over 5 s via
  TotalProcessorTime. CPU ~0% + GPU pinned = GPU-bound by design, not thread-starved.
- PowerShell in git-bash: NEVER inline `-Command` with `$_` (bash expands it) — write a .ps1
  file and run `powershell -NoProfile -ExecutionPolicy Bypass -File`.

## Sources

- unsloth PR #8821 (2026-08-14) — gate mechanism + benchmark + Windows wheel verification
  https://github.com/unslothai/unsloth/pull/8821
- unsloth PR #8922 (2026-08-15) — library-path gate fix https://github.com/unslothai/unsloth/pull/8922
- AMD "Use ROCm on Radeon and Ryzen" https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/
- AMD Windows support matrices (gfx1150/1151 only) — compatibilityryz/compatibility.html
- AMD Ryzen Limitations (no ML training on Windows) — limitations/limitationsryz.html
- AMD RDNA3.5 system optimization (unified memory) — reference/system-optimization/rdna3-5.html
