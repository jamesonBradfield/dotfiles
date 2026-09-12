# ROCmFPX / ROCMFP4 custom quant forks — state on this machine

## What it is

ROCmFPX is a custom FP4/FP8 GGUF layout (~4.26 bpw for the 27B preset) plus a fork engine (upstream `charlie12345/ROCmFPX`), engineered for AMD Strix Halo / RDNA3.5 (gfx1151) and RDNA4, with RADV/Vulkan tuning. It ships Vulkan-by-default now, ROCm optional; the author's own measurement is that decode is bandwidth-bound and the ROCm vs Vulkan builds are statistically identical (~13.6 t/s both) — the layout's win is memory footprint and quality-per-bit, not backend speed.

## What is on this box

- Fork source tree: `/mnt/newvolume/AI/llama-rocmfpx` (with `build-vulkan` GGML_VULKAN=ON/GGML_HIP=OFF and `build-rdna3` dirs). Sibling forks: `/mnt/newvolume/AI/llama-cpp-turboquant`, `/mnt/newvolume/AI/llama-turboquant-thetom`.
- The tree's own `build-vulkan`/`build-rdna3` dirs hold WINDOWS artifacts (`.dll`/`.exe`) only; a Linux build is a separate step. Recipe (~30-60 min, needs `glslc`), the measured gfx900 matrix, and the upstream table-vs-arithmetic prior art live in the `llm-inference-benchmarks` skill's `references/rocmfpx-vulkan.md` — do not duplicate the numbers here.
- Quant inventory: `/mnt/newvolume/models/rocmfp4/` (~460GB, 6.7B-12B classes, `*ROCMFP4_FAST`, `*ROCMFP4_COHERENT`, `*ROCMFPX Q2_0/Q3_0/Q6_0`).
- Stock llama.cpp cannot load these files: the quant type ids are fork-only.
- The fork tree's own `v3-design-notes.md` carries an MI25 section: gfx900 was dropped from ROCm ~6.0 (HIP path dead on this card, on Windows and Linux), Vulkan is the only path, and its conclusion is that the MI25 shines on bandwidth-bound work (KV, embeddings) with best ROI as a draft model beside a bigger card.

## Why it might pay on the MI25 (and why it might not)

The MI25's measured pathology is IQ-class dequant cost — no dp4a/WMMA on gfx900, so IQ2 dragged at ~128 GB/s effective while Q8_0 hit ~340 GB/s. A float 4-bit layout with cheap, lookup-free dequant could therefore stream a 4.26bpw 27B (13.55GB, fits the 16GB card) far above the ~14.2 t/s IQ2-27B baseline, and would be the MI25's first usable-speed 27B. Against that: no gfx900 validation exists anywhere in the project, the tuning targets RDNA3.5 wave64 paths, and bandwidth-bound decode means no backend magic.

## Measured outcome on this rig (Linux Vulkan build now validated)

The fork builds and runs on Linux via Vulkan, and gfx900 runs these formats with no ROCm involvement at all. The result shape is the rule:

- **MoE / low-active models: large win.** An 8B-A1B MoE at Q6_0_ROCMFPX reached ~87 t/s on the MI25 — the best decode this card has recorded (prior best ~43) — and ~160 t/s on the 7700XT.
- **Dense models: a wash.** A dense 9B ROCMFP4 landed ~36 t/s on the MI25, matching Q4_K_M (~34.6) and losing to Q8_0 (~43.0). Do not expect FP4 layouts to rescue dense decode on Vega.
- **The MI25 inverts the size ordering** (the larger Q6 file beats Q2) while the 7700XT behaves bandwidth-normally — evidence that the card is lookup/latency-bound on these layouts, not bandwidth-bound. Re-confirmed on a 35B-A3B MoE (llama-bench, MI25 solo): HauhauCS IQ2_M at 2.70 bpw decodes 55.18 t/s (pp512 395.06) against the fork's own Q2_0_ROCMFPX at 2.50 bpw 34.22 t/s (pp512 476.96) — the SMALLER fork file is 38% slower to decode while prefill runs 21% faster, so choose by workload: decode-heavy wants standard IQ/Q4 on this card, prefill-dominated batch work can justify the fork's 2-bit tier.
- Still open: a 27B ROCMFP4 preset (13.55GB, fits the 16GB card) against the MI25's ~14.2 t/s IQ2-27B ceiling. On the dense evidence above, predict a wash and measure before promising otherwise.
- Always run the 7700XT as the control so a win is attributable to the layout rather than to a loose measurement.
