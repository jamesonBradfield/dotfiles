# Per-card quant format placement (mixed-format GGUFs on a two-card rig)

Answers the recurring design question: "load ROCMFP4 weights on the 7700XT and Q8_0 weights on the MI25 in the same model".
Per-format, per-card throughput numbers are NOT repeated here — they live in `references/rocmfpx-fork.md` and the `llm-inference-benchmarks` skill's `references/rocmfpx-vulkan.md`.

## Mechanism: one GGUF, per-tensor types, device-pinned

- A GGUF carries a type per tensor. That is already how the K-quant recipes ship (Q4_K_M contains Q6_K tensors), so nothing exotic is needed to express a mixed model.
- Build it: `llama-quantize --tensor-type 'blk.<N>.<tensor>=<ggml_type>'` (repeatable) or `--tensor-type-file tensor_types.txt`, plus `--output-tensor-type` / `--token-embedding-type` for the globals. Regex per layer range lets you assign "everything the MI25 hosts" in a few arguments.
- Place it: `llama-server -ot/--override-tensor '<regex>=Vulkan0|Vulkan1'` together with `-sm layer` and `-ts <layers0>,<layers1>`. Stock llama.cpp and the ROCmFPX fork builds on this box both accept `-ot`, `-ts`, `-sm`.
- Keep placement **whole-layer per card**. Layer split hands off once per token (contiguous blocks); pinning individual tensors of one layer to different cards costs a handoff per tensor per token.
- Verify placement by per-card VRAM after load, not from the flags: a `-dev Vulkan1` process opens BOTH render nodes while only allocating on one.

## Which format on which card

- **MI25 (gfx900):** ALU/dequant-bound, no dp4a. Q8_0/Q4_0-class pure-ALU decode runs near the card's effective-bandwidth peak and IQ-class dense falls to roughly a quarter of it — but ABSOLUTE speed still favours the FP4 layout there (dense 9B: ROCMFP4_FAST 35.4 t/s vs Q4_0 34.1 vs Q8_0 25.4; MoE 8B-A1B: FP4 143.7 vs Q6_0 87.0 vs Q2_0 68.2). Q8_0's virtue is per-byte efficiency, which matters when SIZING a model to fit, not for raw t/s. Verify per model rather than carrying a ranking over.
- **7700XT (gfx1101, also the display card):** cleanly bandwidth-bound — the only lever is fewer bytes per weight, so choose by file size and measure. A "faster dequant" layout buys nothing here.
- Shape that follows: MI25 takes as many layers as fit at Q8_0/Q4_0; the 7700XT takes the remainder at the fewest bytes that survive quality. That is a mixed-format layer split, and it is exactly what `--tensor-type` + `-ts` express.

## Reading a format comparison correctly

- Compare formats at EQUAL bit width. The ROCMFP4 family is `_FAST` 4.25 bpw / `_COHERENT` 4.70 bpw — Q4-class — so a ROCMFP4-vs-`Q2_0_ROCMFPX` (2.50 bpw) gap measures BYTES, not layout quality. On the 7700XT, FP4_FAST matched Q2_0's speed while carrying 62% more bytes: a quality-per-bit win, not a speed loss. A conclusion drawn across bit widths is a bandwidth statement.
- Confirm a model's architecture from its GGUF before reasoning about it: `~/benchmarks/gguf-arch.py <file.gguf>` prints arch, block_count, expert_count/expert_used_count and counts `_exps` tensors for a DENSE/MoE verdict. Similarly-named files can be different architectures (a dense `Phi-4-mini-instruct` sits next to a MoE `Phi-mini-MoE-instruct`), and dense-vs-MoE decides which bottleneck explains a measurement — fixed-step-cost with speculation upside for MoE, ALU dequant with format substitution for dense.

## The "hash both formats into one LUT" idea is a dead end

- A LUT is decode hardware, not storage. In a layer split the two cards hold DISJOINT tensors, so there is nothing to merge; a shared or hashed table cannot remove a byte from either card.
- It also cannot move the bottlenecks: the MI25's per-value cost is int->float + sign-select at quarter-rate ALU, the 7700XT's is raw byte traffic. Neither is table-indexing cost.
- Measured here and already a documented negative result: replacing the 16-entry LDS kvalues lookup with arithmetic decode cost -45% on the MI25 and -15% on the 7700XT. The table lookup IS the fast path; hashing it adds work rather than saving it.
- The only genuinely shared cost in a split model is the cross-device handoff per token — a placement problem, solved by whole-layer assignment, not by a table.

## Producing fork-format GGUFs (the quantizer gap)

- Stock `llama-quantize` cannot emit the ROCmFPX custom type ids (grep `--help` for `rocmfp` → 0 hits), so any recipe mixing them with Q8_0 must be built by the FORK's quantizer.
- Build that quantizer on Linux first: `cmake --build <fork>/build-linux-vk --target llama-quantize`. The fork tree on this box ships Windows artifacts (`.exe`) for its bundled dirs, and a Linux `llama-server` build does not imply a Linux `llama-quantize`.
- **Verified recipe (2026-09, works, ~40 s):** configure a SEPARATE dir with the Vulkan backend OFF — `cmake -B build-quantize -S . -DCMAKE_BUILD_TYPE=Release -DGGML_VULKAN=OFF -DGGML_HIP=OFF -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_EXAMPLES=OFF`, then `cmake --build build-quantize --target llama-quantize -j 20` → `build-quantize/bin/llama-quantize`. Skipping Vulkan skips all shader generation (that is the 40 s, vs tens of minutes with shaders), and the custom type ids still come through because `rocmfp4.c` is compiled into ggml-base. Script: `~/benchmarks/build-fork-quantize.sh`. It leaves `build-linux-vk` (the validated server build) untouched — check what the RUNNING servers map via `/proc/<pid>/maps` before assuming a build dir is safe to relink.
- bpw it can emit: `Q4_0_ROCMFP4_FAST` 4.25 / `_FAST_EVEN` 4.25 (implies `--pure`) / `_FAST_COHERENT` ~4.45 / `Q4_0_ROCMFP4` 4.50 / `_EVEN` 4.50 / `_LEAN` 4.60 / `_COHERENT` 4.70 (+Q6_K token embeddings). Size sanity: 35B-A3B at 4.25 bpw = 18 GB, so COHERENT is ~21 GB → dual-GPU layer split only, never MI25 solo.
- The quantize step is CPU-only, so it can be built and run while both GPUs are occupied.

## TurboQuant KV is ALREADY IN THE ROCmFPX FORK — do not go hunting for it

- `ggml.h`: `GGML_TYPE_TURBO3_0 = 105` (3.5 bpw KV), `GGML_TYPE_TURBO4_0 = 106` (4.5 bpw KV), plus `TQ1_0`/`TQ2_0`. Vulkan shaders `dequant_turbo3_0/4_0.comp` and `set_rows_turbo.comp` are compiled in every fork build dir; `common/arg.cpp` exposes `-ctk/-ctv` and `-ctkd/-ctvd`.
- TurboQuant is a RUNTIME KV-cache type, NOT a weight quant — that is why the fork's quantizer never lists it, and why the sibling turboquant forks (johndpope planar/iso KV, TheTom `turboquant_plus` with `TQ3_1S`/`TQ4_1S` weight formats + a `turbo2` KV tier + sparse-V gating) are separate engines rather than a patch to apply.
- **Settle bpw from the source, never from prose or a derived byte count.** Ground truth is `ggml/src/ggml-common.h` (`#define TURBO3_BLOCK_SIZE 32`, `typedef struct { ggml_half d; uint8_t qs[12]; } block_turbo3_0;` → 14 B per 32 values) plus `ggml.c`'s type traits (`.blck_size = TURBO3_BLOCK_SIZE`, `.type_size = sizeof(block_turbo3_0)`): **bpw = sizeof(block) × 8 ÷ blck_size** → 3.5 for turbo3 and 4.5 for turbo4 (`qs[16]` = 18 B/32), which is also what the fork's own comments in `ggml-quants.c` state. The block is **32, not the head dimension**: a claim that the block is 128 "to match head_dim for the WHT" is the tell that the arithmetic was invented, and it lands on numbers (3.25/4.25) that suit a fabricated byte count instead of the struct.
- Fork's own recommended policy is ASYMMETRIC: `-ctk q8_0 -ctv turbo4` (K carries attention/tool-call coherency, V compresses cheaply), draft K/V mirrored, `SPEC_DRAFT_N_MAX=4`. Wrapper: `scripts/run-rocmfpx-turboquant-asym-server.sh`. Own notes also record a `turbo3`-on-3B KV quality failure, consistent with "keep K high-bit".

## How to bench models for the extraction workload (measured pitfalls)

- **This build's `llama-bench` has NO `-c/--ctx-size`.** It derives `n_ctx` from `n_prompt + n_gen + n_depth`, so `-p 512 -n 128` benches at ~640 tokens of depth, and passing `-c 8192` makes it print the usage banner and exit (`Multiple values can be given for each parameter...` — that output in a results file means an argument was rejected, not that the run failed silently).
- **Bench at the depth the workload runs.** LightRAG extraction sends ~6.4K-token prompts, so measure with `-p 6144 -n 128 -r 3`. Measured difference on this rig: the 7700XT 2507 IQ2_XXS scores pp512 1728.77 but pp6144 **421.47** (prefill collapses 4x with prompt length), while decode is nearly depth-independent (tg 147.22 -> 148.27 on the 7700XT; 55.18 -> 55.04 on the MI25, which is fixed-step-bound). Ranking engines on `-p 512` numbers overstates prefill by 4x.
- **Per-file tensor-split placement does NOT transfer between files.** On an 18 GB KAT-Coder FP4 MoE, `-ts 4,14` was best (56.1 > 5,13 52.0 > 7,11 47.1). On the 17.64 GiB Genesis-V7 FP4 file the same ladder gives `4,14` **7.64** t/s (!), `5,13` **32.62**, `7,11` ~32 — because 14/18 of 17.64 GiB (~13.7 GiB) plus KV and compute buffers saturates the 15.98 GiB MI25 and spills into GTT (sub-10 t/s on a resident-sized MoE = spill signature). Always sweep `-ts` per file and confirm with per-card VRAM *during* the run.
- Capture VRAM DURING a bench cell, not after: llama-bench frees the model on exit, so a post-run reading always shows the unloaded baseline and cannot distinguish a clean fit from a spill.
- MTP/spec-decode cannot be measured with llama-bench (no embedded-draft support) - use llama-server with `--spec-type draft-mtp --spec-draft-n-max 3` and read the slot timings.

## How to treat it (experiment discipline)

- Baseline first: the same model uniform on each card, then the mixed recipe. Without the uniform control you cannot attribute a win to placement rather than to a loose measurement.
- Mixed-format decode on this rig is noisy (2.5x run-to-run spread on dual-GPU dense rows) — use multi-rep means.
- Run it with the GPUs idle: a benchmark started while an extractor holds 11 GB on each card produces spill-contaminated numbers with no error message.
