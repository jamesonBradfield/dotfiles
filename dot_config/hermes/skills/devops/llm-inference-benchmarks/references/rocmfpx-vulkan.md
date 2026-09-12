# ROCmFPX / ROCMFP4 custom quant layouts (Vulkan, incl. gfx900)

## What it is

A llama.cpp fork with custom GGUF quant types plus matching kernels, upstream `charlie12345/ROCmFPX`. This box has its own fork clone at `/mnt/newvolume/AI/llama-rocmfpx` (remotes: `fork` = the user's GitHub fork, `origin` = upstream). Quant files: `/mnt/newvolume/models/rocmfp4/` (~100 files, many model families at every tier).

The tree's own docs target RDNA3.5/RDNA4 (Strix Halo, gfx1151) and its `v3-design-notes.md` analyses gfx900 as untested territory — which is exactly why measurements on this box are PR material.

## Build (Linux, Vulkan only)

```bash
cd /mnt/newvolume/AI/llama-rocmfpx
cmake -B build-linux-vk -DGGML_VULKAN=ON -DGGML_HIP=OFF -DGGML_CUDA=OFF \
  -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF \
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
cmake --build build-linux-vk -j 30 --target llama-bench llama-server
```

- ~30-60 min. Needs `glslc` (shaderc) on the host.
- The tree's own `build-vulkan/` and `build-rdna3/` directories contain **Windows artifacts only** (`.dll`/`.exe`) — do not run them on Linux, and do not read "it already works on the 7700XT" out of their existence.
- Built binaries land in `build-linux-vk/bin/`.

## Quant types

`Q2_0_ROCMFPX`, `Q3_0_ROCMFPX`, `Q6_0_ROCMFPX`, `Q8_0_ROCMFPX`, `Q4_0_ROCMFP4`, `Q4_0_ROCMFP4_FAST`, `Q4_0_ROCMI4` (defined in `ggml/include/ggml.h`). Vulkan shaders exist for all of them (`ggml/src/ggml-vulkan/vulkan-shaders/dequant_rocmfp4.comp`, `dequant_rocmfp4_fast.comp`, `dequant_funcs.glsl`, `dequant_funcs_cm2.glsl`, `types.glsl`) — that is what makes them runnable on gfx900 without ROCm.

`ggml.h` also carries the file-level (FTYPE) names, which is what a quantizer is actually invoked with — `GGML_FTYPE_MOSTLY_Q4_0_ROCMFP4_COHERENT`, `..._FAST`, `..._FAST_COHERENT`, and `..._Q2_0/Q3_0/Q6_0/Q8_0_ROCMFPX`. Bits per weight (fork README): **ROCmFP4_FAST = 4.25 bpw single-scale** (the speed-first default), **Q4_0_ROCMFP4 = 4.50 bpw dual per-16 scale** (a touch more precision), **Q2_0_ROCMFPX = 2.50 bpw**; ROCmFP4 files land ~12% below a matched Q4_K_M. The `_COHERENT` forms differ by protecting the tensors that keep structured output correct (Q6_K token embeddings; any `*_AGENT` name is the same idea). Measured cost of that protection on one MoE: **FAST_COHERENT vs FAST = 140.3 vs 143.7 (MI25) and 227.4 vs 232.9 (7700XT), i.e. ~2.4%** — take the coherent variant for anything emitting JSON/tool calls, and remember it is also the honest choice when the artifact is a RAG extraction pipeline.

Two shader families: `dequant_funcs_cm2.glsl` is the **coopmat2** path (RDNA3/4); everything else is the generic path taken by non-coopmat devices (gfx900, Polaris, RDNA1/2). Performance differs sharply between them, and gfx900 lives on the generic path.

## Measured (pp512 / tg128 t/s)

| File (size) | MI25 (Vulkan1) | 7700XT (Vulkan0) |
| --- | --- | --- |
| LFM2.5-8B-A1B Q6_0_ROCMFPX (6.5G, MoE ~1B active) | 1077 / **86.9** | 4415 / 159.8 |
| LFM2.5-8B-A1B Q2_0_ROCMFPX (2.6G) | 1127 / 68.2 | 4630 / 233.6 |
| LFM2.5-8B-A1B ROCMFP4_FAST (4.2G, MoE ~1B active) | 1125 / **143.7** | 4605 / 232.9 |
| LFM2.5-8B-A1B ROCMFP4_FAST_COHERENT (4.3G) | 1118 / 140.3 | 4881 / 227.4 |
| Phi-4-mini-instruct Q2_0_ROCMFPX (1.4G, DENSE) | 694 / 35.5 | 3847 / 163.5 |
| Phi-4-mini-instruct ROCMFP4_FAST (1.9G, DENSE) | 705 / 72.9 | 3941 / 136.2 |
| qwen35 9B Q4_0_ROCMFP4_FAST (4.6G, dense) | 331 / 36.2 | 1640 / 68.6 |

Same-MI25 baselines in stock quants: 9B Q4_K_M 34.6, 9B/gemma Q8 43.0, 27B IQ2 14.2.

## Interpretation

1. **MoE / low-active models are the win; dense is a wash.** 143.7 t/s (LFM2.5-8B-A1B ROCMFP4_FAST) is the best MI25 decode recorded on this rig, against 68.2 for the same model at Q2_0 and 87.0 at Q6_0 — at *smaller* size than Q6. **Read the 7700XT column before calling FP4 bad on RDNA3**: there FAST does Q2-class speed (232.9 vs 233.6) while carrying 62% more bytes, which is a quality-per-bit win, not a throughput loss. Do not quote that as "FP4 is slower than Q2" — "X% slower than a 2-bit file" is a statement about bytes and belongs next to the size ratio.
   Same-model dense comparison on the MI25 (this is the honest way to state the dense case): ROCMFP4_FAST 35.4 > Q4_0 34.1 > Q8_0 25.4 t/s. FP4 wins on absolute decode even against Q4; what Q8 keeps is per-byte efficiency (~345 GB/s effective vs ~177) — so "dense is a wash" means "at equal speed the byte savings do not show up", never "Q8 is faster".
2. **gfx900 on these layouts is lookup/latency-bound, not bandwidth-bound.** The MI25 inverts the normal ordering (Q6 86.9 > Q2 68.2) while the 7700XT behaves normally (Q6 159.8 < Q2 233.6). Corroboration: the MI25:7700XT ratio compresses to ~1.9x on FPX layouts versus ~2.3x on IQ-class — gfx900 gains relatively more from float layouts than RDNA3 does.

## Open change worth proposing upstream: table-free dequant

Both ROCMFP4 dequant shaders index a 16-entry table per value:

```
kvalues_rocmfp4[16] = { 0, 1, 2, 3, 4, 6, 8, 10, 0, -1, -2, -3, -4, -6, -8, -10 }
```

That is exactly the E2M1 value set with the sign in bit 3, so it is a pure function of the nibble:

```
m = nib & 7;  mag = m + max(0, m - 4);  val = (nib & 8) ? -mag : +mag
```

Bit-exact and lookup-free. The block scale is worse: `ue4m3_to_fp32()` is a 128-entry LUT (`rocmfp4_ue4m3_fp32_lut`) in `types.glsl`, while an arithmetic `ue4m3_to_fp32_build()` already exists in the same file but is wired only under the newer `*_ROCMFPX` family defines — reusing it for the ROCMFP4 path is a small change.

### Prior art — read it before claiming, and gate per arch, never globally

The fork's own `ggml/rocmfp4/README.md` records that an arithmetic Codebook10 decoder was tried and **rejected** — it regressed a focused Vulkan FAST `n=1` guard on Strix Halo. A blanket "replace the table" PR contradicts the author's own measurement.

The escape hatch is that the rejection was measured on the **coopmat2 path** (`dequant_funcs_cm2.glsl`, RDNA3/4). gfx900 runs the **generic** path (`dequant_funcs.glsl` plus the `mul_mat_vec*` repackers), which was never A/B'd. The defensible proposal is therefore per-arch/per-path selection — e.g. choose the decode at pipeline creation from coopmat support — backed by numbers for both cards, not a silent global swap.

Both hot tables are LDS-staged shared memory, which is the mechanism behind the gfx900 dense gap:

```
shared int8_t kvalues_rocmfp4[16];
shared float  rocmfp4_ue4m3_fp32_lut[128];   // populated at shader init from rocmfp4_ue4m3_to_fp32_build()
```

One shared-memory access per decoded value, plus one per block scale. Because the scale LUT is *built by* that arithmetic function at init, calling it inline is bit-exact by construction — that is the correctness argument, and it is testable via greedy-output parity between the two binaries.

Patch shape (implemented, unmeasured): 32 call sites across five files — `dequant_funcs.glsl`, `dequant_rocmfp4.comp`, `dequant_rocmfp4_fast.comp`, `mul_mat_vecq_funcs.glsl`, `mul_mmq_funcs.glsl` — with the coopmat path left untouched. **Two helper forms are required**: the dequant paths index the table for a float result, but the hot MMVQ/MMQ weight-repack paths index it inside `i8vec4(...)` and need an int8-returning helper with a float wrapper on top. Patching only the float sites silently skips the hot decode path.

## Mixing formats across the two cards (per-tensor types + per-device placement)

Asking for "FP4 on the 7700XT and Q8 on the MI25" is legal and needs no new file format:

- GGUF already stores a **type per tensor** (that is how every K-quant mix works). Generate one with `llama-quantize --tensor-type <name|regex>=<ggml_type> ...` or `--tensor-type-file types.txt`.
- Place tensors per device with `llama-server -ot/--override-tensor <tensor pattern>=Vulkan0|Vulkan1` alongside `-sm layer` / `-ts N0,N1`. `-ot` also accepts a type, but that re-quantizes on load — it converts, it does not recover quality.
- **Whole layers per card, not scattered tensors.** A layer split costs one handoff per token; per-tensor cross-device placement multiplies that, and gfx900/radv will not split buffers for you (row split is unavailable).
- A mixed recipe is a hypothesis, not a plan: mixed *types* fragment the uniform-type fast paths (the ~2.6x RDNA3 tax above), so a per-card-optimal recipe can still lose to a uniform one. Measure it against a uniform file of the same model.
- Stock `llama-quantize` cannot emit these types at all (`--help | grep -i rocmfp` = 0 hits), and the repo's own quantizer build here is a **Windows .exe** under `build-rdna3/`, so either `cmake --build build-linux-vk --target llama-quantize` on Linux (pure CPU, no GPU contention) or do the conversion on the Windows box.

**"Can a shared/hashed LUT let both cards read one weight representation?"** No, and the reasoning generalises to any cross-format scheme: a LUT is a *decode aid*, not storage — each weight must be materialized in some format on whichever card computes it, so there is nothing to share and neither card's byte count moves. It cannot make gfx900 read 4-bit at Q8 speed (its cost is int→float plus sign-select at quarter rate) or make RDNA3 care about anything but bytes. The direction is also empirically backwards here: replacing the LDS tables with arithmetic decode cost -45% (MI25) / -15% (7700XT) — the table *is* the fast path.

## Repo workflow gates (the user's Ask-First protocol)

- Branch names are **proposed and approved before** `git checkout -b`; push/merge/rebase are never autonomous.
- Base PR branches on `origin/main` — local `main` carries unpublished session-log/requant commits that would pollute a PR.
- `git checkout -b <branch> origin/main` refuses when a tracked file differs between the two (this fork keeps session-notes files dirty on `main`). Clear it with `git stash push <file> -m "<label>"`; do not commit the user's notes onto a PR branch.
- A PR needs: the support matrix (which formats run, on which device), the bottleneck interpretation, and before/after numbers for any code change.

## Harness

`~/benchmarks/fpx-matrix.py` iterates (file, device) pairs against the fork's `llama-bench -o json`, appends rows to `~/benchmarks/fpx-matrix.csv`, skips completed pairs, kills resident `llama-server` first, and records parse/OOM failures in an `err` column instead of aborting.

For an engine-level A/B (two builds of the same fork), `~/benchmarks/ab-tablefree.py` is the pattern: **build each variant into its own build directory** — never rebuild over a binary that a running campaign is invoking, or the long campaign silently switches variants mid-dataset. Interleave the variants per (file, device) instead of running all of A then all of B (drift control), use `-r 3` for tight error bars, and finish with a **greedy-output parity check between the two binaries** so "bit-exact" is a measurement rather than a claim.

Controlled comparisons are what the on-disk inventory is for: several families ship the same model at every tier (an 8B-A1B MoE at Q2_0/Q3_0/Q6_0/ROCMFP4_FAST/COHERENT, Phi-4-mini with EVEN/IMATRIX ablations). Prefer those over cross-model comparisons when attributing an effect to the format — **and confirm which architecture the file actually is before attributing anything**: `Phi-4-mini-instruct` (arch `phi3`, dense) and `Phi-mini-MoE-instruct` (arch `phimoe`, 16 experts top-2) both sit in this inventory, and the MoE sibling has never been benched. Verify with `scripts/gguf-arch.py <file>`, which prints arch / expert_count / `_exps` census and a DENSE|MoE verdict, and record that verdict beside the numbers.
