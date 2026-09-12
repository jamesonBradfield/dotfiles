# Screening a model artifact before download (this rig)

Use when the user forwards an HF repo/file and asks "can we run this" / "is this an exception".
Decide from the card + file metadata alone; only measure after the artifact passes this filter.

## Gate 1 — will it load at all? (format)

| Artifact | Verdict here |
| --- | --- |
| GGUF, standard ggml types | loadable; continue to Gate 2 |
| GGUF with fork types (ROCMFP4/ROCMFPX 100/101/115, and similar) | NO on stock llama.cpp — "invalid ggml type"; needs that fork's build |
| GGUF, NVFP4 / FP4 tensor types | NO — Blackwell CUDA kernels; no FP4 path on gfx900 or RDNA3 |
| MLX (SafeTensors) | NO — Apple stack, not GGUF |
| W8A16 / W4A16 / compressed-tensors / Marlin | NO — vLLM serving formats, not GGUF |
| GGUFs labeled with a vendor's own quant naming | check the file's tensor types before believing the name (a "Q8_0" label can be a fork type) |

## Gate 2 — where does it fit? (size)

Usable VRAM ≈ 15.4 GiB (MI25) / 10.2 GiB (7700 XT with desktop) + ~1.5 GiB for KV+buffers.
- **≤ ~14 GiB ⇒ MI25 solo.** This is the target: one card, one pipeline, no layer split.
- 14-27 GiB ⇒ dual-GPU layer split, which is a bad place for dense models on this rig
  (measured 8-11 t/s, unstable) but acceptable for MoE with MTP.
- > 27 GiB ⇒ offload, not a config worth pursuing.

## Gate 3 — what does it buy? (format *per card*)

- Dense on the MI25: prefer simple, ALU-cheap types (Q8_0 / Q4_0-class). Exotic low-bit (IQ-series)
  and per-tensor mixed recipes pay a large dequant tax on gfx900 — and roughly the opposite is true on
  the 7700 XT (its fast paths fragment on mixed types). Format ranking is card-dependent; do not
transfer a verdict between cards.
- Hybrid qwen35-family (DeltaNet) models: prefer recipes that hold the state path (`ssm_alpha`,
  `ssm_beta`, mixers) at high precision over generic dynamic quants that treat it as an afterthought.
- **An MTP/nextn head in the file is worth ~30-40%** (MoE) — treat its absence as a real cost when
  comparing two otherwise equal candidates, and verify the head actually exists
  (metadata declaring nextn layers with no nextn tensors = fails to load).

## Gate 4 — do the card's numbers transfer?

- CUDA / Blackwell / Strix-Halo (gfx1151) throughput figures do NOT transfer: kernels, memory system
  and (for MoE) fixed-step costs differ. Read them as a relative-quality signal only.
- Self-reported claims from competing quant labs contradict each other (each grades its own homework).
  Do not adjudicate them on vibes: pick the candidate that passes Gates 1-3, download ONE file, and
  measure it against the incumbent on the same workload (see SKILL.md procedure).
- Card-recommended runtime settings are a tell about fit: a card telling you to force N layers of MoE
  weights onto the CPU is telling you it expects partial offload, i.e. it does not fit VRAM cleanly.
- Skip abliterated variants for structured/agentic work: nothing to dodge, some instruction-following
  tax, and they are usually re-uploads with untested quant recipes.

## Reporting shape

One short verdict per gate (load / fit / buy / claims), then the single decisive question: download
and measure, or skip. The user decides — do not download on your own initiative.
