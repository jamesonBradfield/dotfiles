# Is local fine-tuning viable on this box?

Use when asked "can we LoRA/QLoRA model X here, even if slowly?" Answer from the memory arithmetic first, then propose the shape that fits.

## Hardware envelope

| resource | value | consequence |
|---|---|---|
| 7700 XT | 12GB VRAM (display card, ~2GB taken) | the ONLY trainable accelerator |
| MI25 | 16GB HBM2 | **useless for training** — torch/ROCm never supported gfx900; Vulkan/llama.cpp inference only |
| RAM | 31GB total, ~25GB available | the real ceiling for CPU-offloaded training |
| zram swap | ~31GB compressed | helps residency, hurts step time |
| CPU | 32 threads | fallback compute only |

## The arithmetic

- 4-bit NF4 QLoRA base weights ≈ **0.55 bytes/param**: 7-9B ≈ 4-5GB (fits the card outright), 27B ≈ 15GB (no), 35B ≈ 19-20GB (no — and it exceeds the 25GB-of-RAM budget once activations land).
- Adapters/optimizer are small in LoRA (rank 16-64 on attention: tens-to-hundreds of MB); it is the BASE that must live somewhere fast.
- Anything that does not fit 12GB must stream layers over PCIe every step → expect 10-50x slower than a card that fits the model; do not quote a number, run a 20-step smoke test and extrapolate s/step.
- **Full SFT is out of reach** for 27B+: optimizer states land around 100GB+.
- Training needs the **bf16 source checkpoint** (~2 bytes/param, i.e. ~70GB for a 35B) — a GGUF cannot be trained; budget the download to the big drive.

## Tooling on AMD (current state)

- **Unsloth supports AMD training**: RDNA3-and-newer Radeon (+ CDNA datacenter), 4-bit QLoRA via bitsandbytes, auto-installs the ROCm PyTorch wheel + bitsandbytes + Triton kernels; Linux for multi-GPU. `uv pip install unsloth[amd]` after the ROCm install. Consult their current AMD docs for the supported-hardware table rather than trusting an older 'unsloth is CUDA-only' belief.
- **ROCm bitsandbytes** builds for QLoRA on ROCm GPUs (ROCm fork with `make hip`); a plain `pip install bitsandbytes` is NOT the ROCm build.
- This box already has ROCm 7.2.4 with gfx1101 support, so the environment step is small; verify with `rocminfo` before promising anything.

## What actually blocks it (beyond VRAM)

1. **Training data.** Extraction/typing specialization needs hundreds-to-thousands of labeled examples; bootstrapping them from the model you are trying to beat is the real work.
2. **MoE LoRA targeting**: attention + router adapt cleanly, experts are packed tensors and heavier to adapt — decide which one plausibly carries the failure mode before training.
3. **Prompt-shaped vs weight-shaped failures**: a formatting/type-labeling drift caused by a chat template or prompt is fixable for free (template swap, prompt edit). Diagnose that FIRST; only train what survives it.
4. **The display card is the training card** — expect desktop jank, and free VRAM before starting.

## Recommended order

1. Fix it with the template/prompt (free, minutes).
2. If weight-level specialization is genuinely needed, **distill into a model that FITS** (≤9B: trains at real speed in hours, then serves fast on the MI25) using the big model's good outputs as targets.
3. Only if the big model must be trained: rent a datacenter GPU for a few hours — cheaper in wall-clock and power than days of local offload.
