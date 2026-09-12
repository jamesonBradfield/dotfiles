# Research brief — local inference rig (for Gemini Deep Research)

Everything below is measured on this box unless marked otherwise. Treat vendor/blog claims as
UNVERIFIED until they come with a number we can reproduce here; if a claim cannot be localised to
this setup, say so explicitly rather than averaging it into an answer.

## The rig (constraints — do not propose alternatives)

- 2 AMD GPUs, Vulkan (RADV), llama.cpp only. No CUDA, no cloud inference, no new hardware.
  - gfx1101 / RX 7700XT — 11.98 GiB, has dot-product int8 (dp4a). "V0" / card2.
  - gfx900 / Radeon Instinct MI25 (Vega10) — 15.98 GiB, **no dp4a**, no matrix cores. "V1" / card1.
- 32 GB RAM, spinning/SATA NTFS volumes for bulk models + one NVMe partition for hot models.
- Engines: stock llama.cpp b10705 (commit 3f5abc5) and a fork ("llama-rocmfpx", build f10e653) that
  adds ROCMFPX/ROCMFP4 **weight** formats and TurboQuant KV types (GGML_TYPE_TURBO3_0=105 3.5 bpw,
  TURBO4_0=106 4.5 bpw). The stock build's `-ctk/-ctv` accepts only
  f32/f16/bf16/q8_0/q4_0/q4_1/iq4_nl/q5_0/q5_1.
- Primary workload: LightRAG entity/relation extraction from technical documents (nvim help corpus),
  ~6.4K-token prompts, JSON output, temperature 0.

## Model inventory (154 GGUFs; the families that matter)

Qwen3.6-35B-A3B family (35B total / 3B active MoE, `qwen35moe`, 40 blocks, 733-753 tensors,
Gated-DeltaNet hybrid with `full_attention_interval = 4`, head_count_kv 2, key/value_length 256):

| file | size | format | MTP head |
|---|---|---|---|
| Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-IQ2_M | 11.6 GB | IQ2_M | no |
| Qwen3.6-35B-A3B-UD-IQ2_XXS (Unsloth) | 11.8 GB | IQ2_XXS | yes (4 nextn) |
| Qwen3.6-35B-A3B-Genesis-V7-Q2_0_ROCMFPX | 11.4 GB | ROCMFPX Q2_0 | yes |
| Qwen3.6-35B-A3B-Genesis-V7-Q2_K | 13.2 GB | Q2_K | yes |
| Qwen3.6-35B-A3B-Genesis-V7-Q3_0_ROCMFPX | 19.7 GB | ROCMFPX Q3_0 | yes |
| Qwen3.6-35B-A3B-Genesis-V7-ROCMFP4_FAST | 18.9 GB | ROCMFP4 4.25 bpw | yes |
| KAT-Coder-V2.5-Dev-MTP-{Q2_K, Q3_0_ROCMFPX, ROCMFP4_FAST} | 13.2 / 19.7 / 18.9 GB | 3 formats | yes |
| Ornith-1.5-35B-A3B-{Q2_K, ROCMFP4_FAST} | 13.2 / 18.9 GB | | yes |
| Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS | 14.1 GB | IQ3_XXS | yes |
| Qwopus3.6-35B-A3B-Coder-MTP-Q2_K | 13.2 GB | Q2_K | yes |
| Qwen3.6-35B-A3B-MTP-Q2_0_ROCMFPX | 10.5 GB | ROCMFPX Q2_0 | **declares nextn, ships 0 — broken** |
| hermes-qwen3.5-35b-a3b-Q2_0_ROCMFPX | 11.1 GB | ROCMFPX Q2_0 | no |

Also on disk: Qwen3-30B-A3B-Instruct-2507 UD-IQ2_XXS (9.63 GB, dense-KV MoE, 148 t/s on the 7700XT);
LFM2.5 family (230M→8B-A1B, all in ROCMFP4/ROCMFPX tiers); Dirk-Qwen3.8-9B MTP line (Q4_K_M→Q8_0, MTP
head); Qwen3.6-27B / Qwopus-27B; gemma4 12B/e4b; gpt-oss-20b; granite-4.1-8b; Bonsai-27B-Q1_0.

## What we have measured (same box, same day)

```
HauhauCS IQ2_M      MI25     pp6144 377.07   tg128 55.04     <- current extractor, lane runs at 101% of this live
HauhauCS IQ2_M      7700XT   pp6144 290.25   tg128 83.16
2507 IQ2_XXS        7700XT   pp6144 421.47   tg128 148.27    <- fastest; live lane only 108 (73%) with 1.56 GiB GTT
Genesis Q2_0_ROCMFPX MI25    pp6144 459.23   tg128 34.02
Genesis Q2_0_ROCMFPX 7700XT  pp6144 341.67   tg128 97.59     <- same file, 2.87x faster on the other card
Genesis ROCMFP4_FAST dual -ts 4,14           tg128 32.00/17.49 (spills)
Unsloth IQ2_XXS     MI25     -               tg128 57.97     +MTP n=3: 64.30 (+10.4%, acceptance 66.7%, len 3.0)
Genesis Q2_0 + MTP  MI25     -               acceptance 85.7%, mean len 2.20
EAGLE3 caption draft (0.7B) MI25             tg128 31.1 vs 58 baseline (acceptance 16.7%, len 1.50)
  ... identical whether the draft sat on the target card or the other card.
LFM2.5-8B-A1B: ROCMFP4_FAST 143.73/232.90 · Q6_0_ROCMFPX 87.01/160.25 · Q3_0 62.26/190.53 · Q2_0 68.21/233.64
Dual-card FP4 (19 GB) is 32 t/s single-stream vs the current pair's 55 + 148 in parallel.
```

More local facts: all six of our older knob sweeps (vk-knobs, lever-tests, ot-placement, tier3-spec,
mclk, ab-tablefree) were run at pp512/tg128 with no residency column — we now treat their conclusions
as depth-contaminated. Host: 32 GB with two 12 GB models resident → 2.3-3.9 GB swap in use and ~20
major faults/s. `llama-bench` in both builds has no `--version`.

## Questions for research

1. **Qwen3.6-35B-A3B hybrid KV accounting.** With `full_attention_interval = 4`, how many of the 40
   blocks actually keep a growing KV cache, and what is the correct KV-bytes-per-token formula for
   this hybrid (Gated DeltaNet + periodic full attention)? Does llama.cpp's KV sizing/offload account
   for the linear-attention state, or does it over-reserve? *Our local datapoint: we derived 20.5 KB
   per token from metadata (10 attention blocks × 2 kv heads × 256 dim × K+V × f16) but measured
   ~27 MB per 1K tokens (~27 KB/token) empirically.*

2. **ROCMFPX / ROCMFP4 weight formats.** Is this format family documented publicly or upstream in
   llama.cpp, and is its decode path intentionally RDNA3-first (table-based LUT decode, no dp4a
   fallback)? *Local: same file runs 34.02 t/s on gfx900 and 97.59 t/s on gfx1101; on an 8B-A1B MoE
   the Q2_0 tier actually beats the 4.25 bpw tier on the fast card (233.64 vs 232.90).*

3. **TurboQuant KV.** Who maintains TURBO3_0/TURBO4_0 (105/106), is it upstream or fork-only, and
   what quality/throughput data exists for 3.5-4.5 bpw KV? Why does upstream expose nothing below
   q4_0 for K? *Local: our fork binary contains the types; the stock b10705 binary does not.*

4. **Vega10 (gfx900) in 2026.** Is Vega10 still a supported/optimised target for RADV + llama.cpp
   Vulkan, and is "no dp4a" the accepted explanation for its steep loss on non-standard quant
   layouts while it wins on Q8 dense (35.4 vs 25.4 t/s for FP4 vs Q8_0 dense on the same card)?

5. **Vulkan GTT spill.** Does llama.cpp's Vulkan backend silently allocate in shared host memory (GTT)
   when VRAM is exhausted at load time? Is there a documented way to make it fail loudly instead of
   running at reduced speed? *Local: a lane ran 27% below its benched rate carrying 1.56 GiB of GTT,
   with no warning in any log; freeing VRAM did not migrate the allocation back.*

6. **EAGLE3 cross-domain acceptance.** What acceptance rates are published for EAGLE3 draft heads,
   and are they trained per task/domain? Is a captioning-trained head failing to ~17% on JSON
   extraction expected? What is the standard remedy (task-specific draft distillation?) and what
   acceptance does it achieve in practice?

7. **MTP in llama.cpp for this family.** What do `--spec-mtp-strict-qwen` and the "strict verification
   is disabled; greedy output may diverge" warning actually mean for determinism, what is the
   recommended `--spec-draft-n-max`, and what acceptance is normal for Qwen3.5/3.6 MoE MTP heads at
   n-max 2/3/4?

8. **n-gram drafting on structured output.** For llama.cpp's ngram-simple / ngram-map-k / ngram-cache
   speculation: what acceptance and end-to-end speedups are reported for highly repetitive JSON or
   code output, and what flags are recommended? *Local: our extraction output is entity/relation JSON
   with heavy key repetition; MTP gives +10.4% at 66.7% acceptance for comparison.*

9. **2-bit MoE quality for extraction, not perplexity.** Published comparisons of IQ2_XXS / Q2_K /
   Q2_0 / 4.25 bpw for a 35B-A3B MoE on structured extraction or long-context tasks: does an imatrix
   matter more for MoE than dense, and where does 2-bit visibly break?

10. **Unsloth Dynamic (UD) quants.** What exactly does the "UD" calibration do, and is it tuned for
    chat/instruction following or also for structured tool/JSON output? *Local: we compare a UD-IQ2_XXS
    against a locally-made IQ2_M of the same base and want to know which difference is the recipe.*

11. **LightRAG extraction failure modes.** For LightRAG with a small quantised local model: what causes
    `LLM output format error; found 4/5 fields on RELATION`, the `token-limit truncation during initial
    entity extraction` warning, and entity/relation spam degeneration on repetitive technical text? Is
    constrained decoding (GBNF / json_schema) supported or recommended for its extraction prompt, and
    how do `max_gleaning` / chunk_token_size interact with those failures?

12. **MTP GGUF packaging.** Is there a known packaging bug class where a GGUF declares `nextn` layers
    but ships zero `nextn` tensors (we have one such file: 681 tensors, complete metadata, no head)?
    Is there a validator, and which publishers produce reliably MTP-complete GGUFs?

13. **The community fine-tunes on disk** — HauhauCS-Aggressive, Genesis-V7, KAT-Coder-V2.5-Dev,
    Ornith-1.5, Qwopus3.6, Tiel-Coder, Heretic-NeoMax, Dirk-Qwen3.8: are these public models with
    published cards, and is there any independent data on their extraction/RAG or long-context quality?
    *Local: only HauhauCS has been A/B'd for extraction quality (202 nodes / 213 edges on a fixed doc);
    everything else is unmeasured for quality.*

## What we do not want

Cloud inference, multi-GPU vendor stacks, model retraining/fine-tuning recipes (we do not train here),
or hardware purchase advice. If an answer depends on CUDA, tensor cores, or ≥24 GB per card, mark it
not-applicable to this rig.

## How to answer, please

For each numbered question: the claim, the primary source (paper/doc/issue/commit), the conditions it
was measured under, and — where our local number disagrees — say so and explain the discrepancy rather
than reconciling it away. Numbers over narrative; "unknown" is a better answer than a plausible story.
