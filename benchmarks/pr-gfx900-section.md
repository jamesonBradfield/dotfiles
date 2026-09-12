## gfx900 / Vega 10 (Radeon Instinct MI25) support and tuning

Status: **supported and benchmarked** on the Vulkan path (Mesa RADV, `build-linux-vk`).
The ROCm/HIP path is a dead end for this part — gfx900 was dropped from ROCm ~6.0 and
measured 6-44% slower than Vulkan everywhere on this card before that.

Rig: MI25 (gfx900, 16 GB HBM2, ~410 GB/s) + RX 7700 XT (gfx1101, 12 GB), CachyOS,
RADV, `llama-bench -p 512 -n 128 -r 2..3`, models from this family only. Raw CSVs and
scripts: see `benchmarks/` in the test rig repo (paths listed at the end).

### The rules

1. **Active parameters decide everything; total size decides nothing.**
   On the MI25 the same engine, same session: a 35B-A3B MoE (11.0 GB) runs `34.0 t/s`,
   while a dense 27B (8.6 GB) collapses to `5.3 t/s` — a *smaller* file, 6.4x slower.
   For large models on gfx900, pick MoE (≤3B active) or don't bother. Dense >10 GB
   belongs on the modern card.
2. **Format ranking is card-dependent — do not carry RDNA3 advice to Vega.**
   Phi-4-mini: `ROCMFP4_FAST` is **2.05x** faster than `Q2_0_ROCMFPX` on the MI25 while
   being **19% slower** than it on the 7700XT. The 7700XT is cleanly bandwidth-bound
   (fewer bytes = faster); the MI25 is not.
3. **`Q3_0_ROCMFPX` is a trap on gfx900.** Slower than both its 2-bit and 6-bit
   neighbours, reproduced across two model sizes (8B-A1B: Q2 68.2 / Q3 62.3 / Q6 87.0;
   1.2B: 103.0 / 61.4 / 132.8). Non-monotonic in bit width means access-pattern cost,
   not bandwidth.
4. **Vega hates lookup-heavy integer quants.** Effective decode bandwidth on the MI25
   (file bytes x t/s): `Q8_0` 273-322 GB/s, `ROCMFP4_FAST` 163, IQ2-class 128,
   dense-27B `Q2_0` 45 GB/s. Prefer `ROCMFP4_FAST` and `Q6_0`; treat IQ-class and
   fine-block 2-bit as last resorts.
5. **Format substitution does not salvage dense models.** Same 9B on the MI25:
   `Q4_0` 34.1, `Q8_0` 25.4, `Q5_0` 23.9, `ROCMFP4_FAST` 35.4 t/s. Per-byte dequant
   efficiency and file size cancel out; the dense ceiling is ~34-36 t/s regardless of
   layout, because per-byte ALU work is the binding constraint. The fork engine and the
   stock engine measure identically on stock formats (25.41 vs 25.47 etc.) — no engine
   regression, the fork's edge is the custom formats.
6. **Dual-GPU: never split dense, splitting MoE works.** Dense layer-split measured
   8-11 t/s (worse than the fast card solo — 32.9 t/s for the same 27B file). But an
   18 GB MoE that fits neither card runs across both: KAT-Coder-V2.5-Dev-MTP
   `-sm layer -ts 4,14` = `56.3 t/s`, and bias the split toward the large-memory card
   (4,14 > 5,13 > 7,11 = 56.3/52.0/47.1); pushing more onto the smaller card spills it
   into GTT and costs more than the extra speed buys.
7. **MTP: set `--spec-draft-n-max` explicitly. The default is a footgun.**
   Per-position acceptance on hybrid qwen35moe dies by position 5
   (0.94, 0.56, 0.28, 0.19, 0.09, ...), so the default 16 drafts ~11 tokens that are
   always rejected. Measured (KAT dual-GPU, 4,14): **n-max 16 = 26.2 t/s, no-MTP =
   56.3, n-max 3 = 66.3, n-max 5 = 65.1, n-max 8 = 58.5.** Recommend 3-5. The registry's
   `MTP net loss on hybrid qwen35moe` entry (15.9% acceptance, MTP disabled) looks like
   an artifact of this default and deserves a re-measure.
8. **Speculation is an MoE win, not a dense one.** The mechanism is amortizing per-step
   fixed cost, and dense models don't have that cost to amortize: dense 9B on the MI25
   goes 33.8 -> 36.8 t/s with MTP n-max 3 (+8.8%, acceptance 0.941) and regresses to 33.0
   at n-max 5. A dense verify pass costs proportionally to the tokens it verifies, so the
   dense ceiling stays ~34-37 t/s. Use speculation on MoE (2.1x) and long-context hybrid
   models; don't expect it to rescue dense throughput.

### Negative results (measured here, don't re-run them)

- **Table-free arithmetic Codebook10 decode**: replacing the shared-LDS
  `kvalues_rocmfp4[16]` and the 128-entry UE4M3 scale LUT with inline integer decode +
  `ue4m3_to_fp32_build` is **slower on both architectures**: `ROCMFP4_FAST` -45% on
  gfx900, -15% on gfx1101; dense 9B FP4 -45% / -12.5%. `ROCMFPX`-family rows (unpatched
  code path) served as a null control at 0-4%. This confirms the existing Strix Halo
  finding and extends it to GCN5: a 16-entry LDS lookup beats per-value int->float
  conversion plus sign-select on a part where those ALU ops run at quarter rate.
- **Vulkan submission knobs**: `GGML_VK_DISABLE_ASYNC=1` = no change (0%),
  `GGML_VK_ALLOW_GRAPHICS_QUEUE=1` = -4.4%, both = -4.6% (8B-A1B FP4_FAST, 142.9 t/s
  baseline). Defaults are optimal; the MoE per-step bottleneck is inside the kernels
  (expert gather/routing), and speculation is the lever that actually moves it.

### Bug: artifact declares an MTP head it does not contain

`Qwen3.6-35B-A3B-MTP-Q2_0_ROCMFPX.gguf` (9.84 GiB) fails to load on **both** gfx900 and
gfx1101 (rc=1) with only:

    main: error: failed to load model '...Qwen3.6-35B-A3B-MTP-Q2_0_ROCMFPX.gguf'

Cause: the file carries `qwen35moe.nextn_predict_layers = 1` but contains **zero**
`blk.40.nextn.{eh_proj,enorm,hnorm,shared_head_norm}.weight` tensors (681 tensors total),
while working MTP files in this family (`KAT-Coder-V2.5-Dev-MTP`, `Tiel-Coder-35B-A3B-MTP`)
each carry exactly those four (753 tensors). Same class as the converter bug where the
config declares MTP layers the checkpoint does not contain.

Two asks: republish/re-quantize the artifact, and make the loader say what is wrong
("declares N nextn layers but no blk.*.nextn.* tensors found") instead of the generic
message. Diagnosis scripts: `gguf_inspect.py`, `mtp_meta_check.py`.

### Runtime power limit without a vBIOS flash (gfx900 / MI25)

The standard advice (ArchWiki, and every MI25 thread) is that you must flash a WX9100
vBIOS to get past the card's stock power cap. On Linux this is **not required**: amdgpu's
`pp_table` sysfs node is writable, and for Vega10 the write path is real —
`amdgpu_set_pp_table` → `pp_dpm_set_pp_table` stores the buffer as `hardcode_pp_table`
and calls `amd_powerplay_reset()`, so the hwmgr re-initialises against the patched table.

On a 110 W-capped MI25 (`Vega10 D05133_110W`, P/N 113-D0513500-N00) raising it took three
`u16` fields in the card's own 661-byte PowerPlay table:

    ATOM_Vega10_POWERPLAYTABLE.usPowerTuneTableOffset  @72   = 593
    ATOM_Vega10_PowerTune_Table @593:
        usSocketPowerLimit  @594 = 110  -> 170
        usBatteryPowerLimit @596 = 110  -> 170
        usSmallPowerLimit   @598 = 110  -> 170
    (untouched: usTdcLimit 300, shutdown 91 C, hotspot 105 C, HBM 95 C, VrMem 120 C)

Result: `power1_cap` 110 W -> 170 W immediately, no reboot, no ROM write, revertible by
writing the saved table back. Under load the card went from never exceeding the 991 MHz
SCL state to reaching 1269 MHz, drawing 189 W at 59 °C junction — i.e. the stock cap,
not the silicon, was the limiter. Thermal protections are unchanged, so the card remains
self-limiting regardless of the power field.

Scripts used: `ppt-parse.py` (field parser + sanity scan) and `mi25-ppt-limit.py`
(refuses to patch unless the three fields read exactly 110; backs up first).

### Verified numbers (MI25 unless noted)

| config | t/s |
|---|---|
| LFM2.5-8B-A1B `ROCMFP4_FAST`, MI25 (record) | 143.7 |
| LFM2.5-8B-A1B `Q6_0_ROCMFPX`, MI25 | 87.0 |
| KAT-Coder-V2.5-Dev-MTP 18G, dual-GPU + MTP n-max 3 | 66.3 |
| Qwen3.6-35B-A3B-Genesis-V7 `Q2_0`, MI25 | 34.0 |
| dense 9B `ROCMFP4_FAST`, MI25 | 35.4 |
| Qwen3.6-27B dense `Q2_0`, MI25 | 5.3 (use the 7700XT: 32.9) |

Output on gfx900 was verified coherent in a live server at 144 t/s; token-level output
is **not** bit-identical across devices (matmul accumulation order), which is expected.

### Reproduce

Scripts (this rig): `fpx-matrix.py` (full matrix, resumable CSV), `ab-tablefree.py`,
`salvage-formats.py`, `kat-dual.py`, `kat-mtp-nmax.py`, `vk-knobs.py`,
`dense-mtp.py`, `parity-check.py`, `gguf_inspect.py`, `mtp_meta_check.py`,
`aggregate-pr.py`. CSVs: `fpx-matrix.csv`, `ab-tablefree.csv`, `salvage-formats.csv`,
`kat-dual.csv`, `kat-mtp-nmax.csv`, `vk-knobs.csv`, `dense-mtp.csv`.
