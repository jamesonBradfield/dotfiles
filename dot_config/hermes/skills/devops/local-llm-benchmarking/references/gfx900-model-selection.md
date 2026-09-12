# Model + quant selection, dead ends and levers per card (MI25 gfx900 16GB / 7700XT gfx1101 12GB)

Decode t/s, llama-bench (pp512/tg128), ROCmFPX fork Vulkan build unless noted.

## Cardinal rule: active parameters, not total size

| Model | Format | Size | MI25 | 7700XT |
|---|---|---|---|---|
| 8B-A1B MoE | ROCMFP4_FAST | 4.3G | 143.7 | 232.9 |
| 8B-A1B MoE | Q6_0_ROCMFPX | 6.5G | 86.6 | 161.7 |
| 8B-A1B MoE | Q2_0_ROCMFPX | 2.6G | 68.0 | 233.6 |
| 35B-A3B MoE | Q2_0_ROCMFPX | 11.0G | 34.0 | 96.1 |
| 27B dense | Q2_0_ROCMFPX | 8.6G | 5.3 | 32.9 |
| 9B dense | ROCMFP4_FAST | 4.6G | 35.4 | 68.4 |

A dense 27B (8.6G) is both smaller and ~6x slower on the MI25 than a 35B-A3B MoE (11.0G). For gfx900,
choose MoE with <=3B active; dense beyond ~10B is not salvageable there in any format tested.

## Per-card format rules

- gfx900 (MI25) prefers float layouts: ROCMFP4_FAST > Q6_0_ROCMFPX > Q2_0 for MoE. It is NOT cleanly
  bandwidth-bound, which inverts the RDNA3 ordering. Q3_0_ROCMFPX is a reproducible trap (slower than
  both Q2 and Q6 across model sizes). IQ-class quants are also poor here (IQ2 27B 14.2 t/s vs a Q8 9B at
  43.0): gfx900 has no dp4a and punishes lookup-heavy dequant.
- 7700XT is cleanly bandwidth-bound: fewer bytes = faster.
- The inversion is worth stating explicitly in any writeup: on the same model, ROCMFP4_FAST is ~2x faster
  than Q2_0 on the MI25 while being ~19% SLOWER than Q2_0 on the 7700XT.
- Dense 9B sits on a hard plateau ~35 t/s on the MI25 across unrelated models — that is the dequant/
  latency wall, not a model property.
- Engine parity: the ROCmFPX fork and stock llama.cpp measure the same on stock formats (Q4_0/Q5_0/Q8_0
  within noise). The fork's entire edge is its custom formats — so a fork-vs-stock A/B on a stock format is
  a null comparison, and a fork regression claim needs a custom-format file to be meaningful.

## Dual-GPU rules

- Never layer-split a DENSE model: measured 8-11 t/s vs 32.9 for the same 27B solo on the 7700XT at a
  smaller quant. The sequential pipeline collapses; no flag (-ts rebalance, -fa off, GTT env knobs) fixes it.
- MoE layer-splitting tolerates the PCIe hop (~-23% vs the faster card alone), so a 12-19GB MoE that fits
  neither card solo is the one legitimate case for using both cards together. Bias the split toward the
  big-memory card: `-ts 4,14 > 5,13 > 7,11` (18GB MoE: 56.3 / 52.0 / 47.1 t/s). Pushing more onto the
  12GB display card spills it into GTT and costs more than the extra speed buys.
- Row split is unavailable (radv refuses split buffers), so layer split is the only multi-GPU mode.
- With `-sm layer` the MTP head cannot be placed — it lands on whichever card owns its block; only `-ot`
  per-tensor placement can pin it.

## Context / KV

Hybrid DeltaNet-attention models (qwen35 arch: a few full-attention layers, the rest fixed recurrent
state) keep KV nearly free — a 35B-A3B held VRAM flat at 13.6GiB from 32K to 262K context (decode
76.7/75.4/57.9 t/s at 64K/128K/256K). Prefer hybrid models when long context matters on a 16GB card.

## Speculative decoding

Embedded MTP head + `--spec-type draft-mtp` is the biggest single-stream lever on gfx900 — for step-bound
MoE models. Set `--spec-draft-n-max` explicitly (3-5); the fork's default of 16 is a net loss because
acceptance dies by position 5. Dense gets ~+9% only (verify-pass cost scales with verified tokens).
Verify the tokenizer matches before attempting any external draft (3.5/3.6/3.8 in this family share a
248,320 padded vocab; `llama-tokenize` the probe string and compare token IDs), and note that external
drafts measured poorly here in every form tried (foreign 2B: 0.000 acceptance; requantized 1-bit self:
0.039; same-family 9B IQ1_M: ~2.5 mean length) — the target's own MTP head wins.

## Dead ends — measured, do not re-run

- **Table-free arithmetic Codebook10 + arithmetic UE4M3 scale decode**: -45% on MI25, -15% on 7700XT, with
  the unpatched format family as a 0-4% null control. A 16-entry LDS lookup beats per-value int->float
  conversion plus sign select on quarter-rate GCN5 ALU.
- **Vulkan submission knobs**: `GGML_VK_DISABLE_ASYNC` 0%, `GGML_VK_ALLOW_GRAPHICS_QUEUE` -4.4% (both
  -4.6%). Defaults are optimal; the MoE per-step bottleneck is inside the kernels.
- **Format substitution to rescue dense models**: Q4_0 34.1 / Q8_0 25.4 / Q5_0 23.9 / FP4_FAST 35.4 t/s on
  the same 9B — per-byte decode efficiency and file size cancel, so the wall is format-independent.
- **More draft depth** (see above) and **dense dual-GPU splits**.
- `RADV_PERFTEST=nogttspill` is for the known driver GTT-spill bug, not a decode speed knob.

## Hardware limits and the starvation test

- hwmon exposes `power1_input`; `power1_average` does NOT exist on this card (verify a sysfs path exists
  before building a sampler around it).
- `power1_cap == power1_cap_max == 110W`: the ceiling is pinned in the VBIOS and hwmon can only LOWER it.
  Raising it needs a VBIOS flash (WX9100-class ROM) — dump and checksum the stock ROM first.
- `OD_MCLK` writes are silently clamped at 945MHz (readback proves it — a write that does not error is not
  evidence of a change). `OD_SCLK` lists states 0-7 up to 1500MHz, yet load commonly sits at 991MHz
  (state 3) with junction 30-42C, i.e. not thermally throttled.
- Starvation test before flashing: sample sclk + `power1_input` across an actual decode burst under DPM
  `auto` vs forced `high`. Rising t/s with power pinned at the cap => genuinely starved; flat t/s well under
  the cap => the silicon is the limit and the flash buys nothing for decode. Forcing `high` pins max clocks
  permanently, so treat it as a diagnostic or per-job toggle, never a default on passive cooling.
- Single samples taken during model load say nothing about clocks — sample continuously across decode.

## Unported upstream levers (check before declaring the card maxed)

- `LaurentZuijdwijk/llama.cpp` (same ROCmFPx lineage) carries branches aimed at exactly this card's
  weaknesses: mat-vec width / register-spill fixes (upstream is ~5x slower at the batch width speculation
  needs — which explains why deeper drafts gained nothing here), LDS stride pad, tiled concat-transpose
  (large MoE gains claimed), and `--spec-draft-adaptive` drafting that follows measured acceptance.
- Community Vega-toolkit settings worth an A/B: `-fa 0` (FA ON costs a large share of prefill on GCN5),
  `-ub 2048` (prefill), `-ctk q8_0`. gfx900 has no dp4a, so quantized mat-mat paths run emulated.
- Untried flags in the current fork: `--spec-draft-p-min` (default 0.75 is high relative to the observed
  acceptance curve), `--spec-draft-n-min`, `--spec-mtp-strict-qwen`, the `--spec-ngram-*` family
  (draft-model-free speculation — attractive for repetitive structured output), `GGML_VK_FORCE_MMVQ`,
  `GGML_VK_DISABLE_FUSION`, `GGML_VK_DISABLE_F16`.

## GGUF artifact checks

- MTP files: metadata declaring `nextn_predict_layers=1` but containing zero `blk.N.nextn.*` tensors fails
  to load on EVERY device with only a generic `failed to load model`. Healthy MTP files carry exactly four
  nextn tensors; the broken one had 681 tensors vs 753. Check the tensor census before blaming the driver.
- Parse GGUF headers directly in Python (magic/version/n_tensors/n_kv, then tensor infos) for a type census
  and a truncation check; the distro `llama-gguf` binary is not dependable in this environment.

## Pre-bench checklist for a newly published quant

1. `kill $(pgrep -x llama-server)` (residency spill guard).
2. Confirm it loads; record a load failure as an artifact finding (see GGUF checks above).
3. MI25: prefer the fork's Vulkan build; never HIP on gfx900.
4. Two devices x `-r 3`, rows appended to a CSV with file/device/variant columns.
5. Cross-device output agreement is NOT bit-exact by design (matmul accumulation order); check for coherent
   non-empty text instead, and say plainly when a check is inconclusive.
