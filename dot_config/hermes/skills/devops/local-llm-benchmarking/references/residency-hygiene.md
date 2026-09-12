# Bench residency hygiene: one resident model, measured fits, contamination flags

## The rule

**Never bench next to a resident model.** A bench must run on an otherwise-idle card. This is a
correctness gate, not an optimisation - do not trade it for cycle time.

Why it matters more than it looks: a spill does NOT fail. The bench completes, llama.cpp reports a
number, and the number is wrong by 2-5x while nothing in the output says so.

Observed on this rig (same day, same files):
- `Genesis ROCMFP4_FAST -ts 4,14`: **7.64 t/s** reported, card1 at 0.01 GiB used - the 17.64 GiB model
  was never resident. The row looked like a legitimate slow placement.
- A resident extraction lane measured **108 t/s against a benched 148** (73% of spec) carrying
  **1.56 GiB in GTT** (shared host memory) - invisible everywhere except `/sys/class/drm/cardN/device/
  mem_info_gtt_used`.
- Host side counts too: two mmap'd 12 GB models + LightRAG + browser on 32 GB gave 3.9 GB swap in use
  and ~20 major faults/sec. A bench while the host is faulting is contaminated even if VRAM fits.

## Why "co-residency is fine if it fits" is the wrong shape of argument

Fit is model-dependent, so any rule that benches alongside a resident model is conditional, and the
condition is an *estimate*. Static heuristics misjudge: `USABLE = {v0: 10.2, v1: 15.4}` plus a flat
`+1.5 GiB` overhead does not know that KV grows with context, that the arch is a hybrid, or that the
desktop already took 1.3 GiB. Misjudgement is silent and contaminates the knowledge base, which is
worse than a slow run: the optimiser later treats the bad row as a measured fact.

## What to do instead

1. **Unconditional unload** before every bench, then gate on released memory: poll both cards until
   VRAM *and* GTT return to baseline. Abort the cell if they do not.
2. **Derive the requirement, do not estimate it - and do not get the arithmetic subtly wrong.**
   KV per token = `attention_blocks x head_count_kv x (key_length x k_dtype_bytes + value_length x
   v_dtype_bytes)`, where `attention_blocks` is NOT `block_count` for a hybrid arch: a model declaring
   `<arch>.full_attention_interval = N` keeps a growing KV cache on only 1 block in N (the rest are
   Gated-DeltaNet / linear), so the naive formula over-counts by ~N - 84 KB/token computed vs ~27
   measured on a 35B-A3B hybrid. Record which path produced the figure (`kv_src` = meta+hybrid vs
   empirical) so the assumption is visible. Convert file sizes to GiB before comparing against a GiB
   budget: a decimal-GB figure understates the requirement by ~7%. Then compare against *free* VRAM
   read live at that moment, not a fixed usable-VRAM table.
3. **Promote to a fast path only by measurement.** A (file, format, device) may skip the unload only
   after an A/B shows co-resident == alone within noise. Store that verdict as data; let the DB
   decide, never a formula.
4. **Flag contamination on every row, regardless of origin.** If `gtt_max_gib` > ~0.5 or VRAM max
   is >95% of total, or host swap grew during the run, mark the row contaminated. Contaminated rows
   are excluded from champions/comparisons and are never cited as evidence.
5. **Sample residency DURING the run.** Post-run reads prove nothing: llama-bench frees the model
   before it exits.
6. **Batch the reasoning, not the residency.** With a resident reasoner model driving a campaign, let it
   propose N experiments in ONE call and then unload it for the whole batch, rather than swapping per
   cell. The single-resident invariant holds, and swap cost falls from 5-8% of a cycle to ~1-2% - the
   gate is paid for by amortisation instead of being traded away.
