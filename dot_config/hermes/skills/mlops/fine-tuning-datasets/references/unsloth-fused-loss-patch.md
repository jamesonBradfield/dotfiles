# Unsloth fused-loss patch duality — the 512 MiB OOM fingerprint and the fix (2026-08-18)

Context: WSL2/ROCDXG bench of an 8.6B 4-bit QLoRA fine-tune (gemma4, vocab 262144) on
RX 7700 XT. Every run OOM'd with a ~512-558 MiB request failing at ~10.2 GiB committed
while torch reported ~1 GiB "available". Run 13's traceback pointed at the loss's fp32
upcast — but run 14 PROVED that was a red herring (below). The wall is a DXG heap cap.

## The failure fingerprint

- OOM at the END of the first step (forward + backward already completed).
- `Tried to allocate ~512-558 MiB` with `~10.2-10.8 GiB allocated` and ~0.7-1 GiB
  torch-visible "free + reserved-unallocated".
- Traceback tail through `unsloth_zoo/fused_losses/cross_entropy_loss.py` line ~124:
  `loss = torch.nn.functional.cross_entropy(input = logits.view(-1, vocab_size).float().contiguous(), ...)`.
- The request is the FULL fp32 upcast of the logits tensor (batch×seq×262144×4B),
  chunked internally by torch — hence the near-fixed ~512-558 MiB shape at any seq.
- After the caught OOM, the process can SEGFAULT ("Segmentation fault (core dumped)")
  during HIP driver teardown — DXG driver hard-faults after a failed allocation.
  The exit code of the wsl wrapper will still report the echo'd BENCH_EXIT=0; read the
  log tail, not the exit code.

## Two competing loss patches (this is the trap)

unsloth ships TWO `patch_loss_functions`, both of which rewrite transformers'
`LOSS_MAPPING` (the `PreTrainedModel.loss_function` property resolves per call by
regex on the class name):

1. `unsloth_zoo/loss_utils.py::patch_loss_functions(_fast_cross_entropy_loss, torch_compile)` —
   patches with **unchunked** `compute_fused_ce_loss`: computes logits via F.linear,
   then `cross_entropy(...).float().contiguous()` — materializes the whole fp32 matrix.
   Memory-heavy. Runs LAST in the loader → WINS by default → this is what gemma4 training used.
2. `unsloth/kernels/cross_entropy_loss.py::patch_loss_functions(torch_compile)` —
   patches with `fast_cross_entropy_loss` → Triton `Fast_CrossEntropyLoss`
   (torch.autograd.Function, BLOCK_SIZE=4096 over vocab): streams logsumexp in fp32 per
   4096-vocab block, forward AND backward. Near-zero buffer, and faster. This is the
   memory-light path unsloth's own llama.py/mistral.py forwards call directly.

Note: the chunked `unsloth_fused_ce_loss` (knobs `UNSLOTH_CE_LOSS_TARGET_GB` /
`UNSLOTH_CE_LOSS_N_CHUNKS`, read at MODULE import in cross_entropy_loss.py lines 33-34)
is invoked by unsloth's llama/mistral model forwards — NOT by transformers-native
modeling files (gemma4's forward just calls `self.loss_function(...)`). So for gemma4
the env vars do nothing; the patch-order battle decides the path.

## The fix (bench script, after model load, before trainer.train())

```python
from unsloth.kernels.cross_entropy_loss import (
    patch_loss_functions as _kernel_loss_patch,
)
_kernel_loss_patch(torch_compile=False)   # re-patches LOSS_MAPPING; resolves per call
print("KERNEL_LOSS_PATCHED")
```

Semantics: the kernel wrapper takes (logits, labels, logit_softcapping, logit_scaling,
n_items); ignore_index=-100 goes to the kernel, any other ignore_index falls back to
torch CE. label_smoothing is NOT in the kernel signature (unsloth trainers default 0).
Re-patching late is safe because the loss_function property resolves LOSS_MAPPING per
forward call; both patchers also strip the property's lru_cache.

## Verified boundary facts (what runs 13-14 proved)

- With towers dropped (9.18 GiB baseline) + seq 1024 + use_cache off: forward + backward
  COMPLETE at 10.17 GiB. The model and activations FIT at seq 1024.
- Run 13 died in the loss's fp32 upcast (558.00 MiB request at seq 1024). At seq 2048 the
  same request shape was 512.00 MiB (runs 10-12) — near-constant because torch chunks the
  .float() work.
- **Run 14 REFUTED the loss as the culprit**: with the Triton kernel loss active (patch
  verified — "KERNEL_LOSS_PATCHED" printed, near-zero buffer) the run STILL OOM'd
  byte-identically: 512.00 MiB request @ 10.28 GiB, 711.74 free / 319.36 reserved — same
  numbers as runs 10-12. Therefore the ~512 MiB request is the caching allocator GROWING
  the heap (expandable_segments new segment) and the DXG driver refuses past
  ~10.5-11 GiB committed regardless of buffer identity. Run 13's loss traceback was
  coincidence: the upcast was simply the allocation that pushed past the cap that run.
  Lesson: **a reproducible OOM with a named traceback is NOT proof the named op is the
  cause — change the op and if the failure is byte-identical, the wall is the allocator,
  not the op.** (Diagnostic for free: byte-identical failure numbers across config
  changes = heap cap, not a specific tensor.)
- The kernel-loss patch remains a genuinely useful memory-light knob for future low-VRAM
  runs (no .float() materialization, faster CE) — it just was not the binding constraint
  for this fit.

## Status

- Run 14 (kernel loss + seq 2048 + towers dropped + use_cache off) RESOLVED: OOM,
  byte-identical to runs 10-12. The loss was NOT the 512 MiB block; WSL/ROCDXG cannot fit
  E4B 4-bit training (9.18 GiB baseline + ~1.1-1.4 GiB transient > ~10.5-11 GiB cap).
- Run 15 (padding_free=True + NATURAL_TOKENS/PADDING_FREE probes) launched at session
  close — VERDICT PENDING. Check wsl_bench15.log. If it steps: WSL fits the model and
  yields the first honest WSL-vs-native s/it at 2048 tokens (native: 183 s/it avg,
  92 s/it late-epoch). If it still OOMs, WSL is dead for this model on this card — take
  the native path.
