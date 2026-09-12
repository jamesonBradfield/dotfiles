# Speculative decoding: choosing and validating a draft model

## The rule

A draft must match the target on **two** axes: tokenizer and distribution. Tokenizer match is necessary and cheap to check; distribution match is what buys acceptance, and a foreign model with the right tokenizer still scores zero.

## Procedure

1. **Tokenizer pre-check** (5 seconds, saves a 3-minute run):

   ```bash
   llama-tokenize -m <draft.gguf> -p "The quick brown fox jumps over the lazy dog 12345!"
   ```

   Compare the token IDs with the target's. Qwen3.5 / 3.6 / 3.8 all carry the same 248,320-token padded vocab, so IDs should be identical across that family.
2. **Measure acceptance, never assume it.** Run the target with an external draft and read the server log:

   ```bash
   llama-server --model <target> -dev Vulkan1 --model-draft <draft.gguf> -devd Vulkan0 -ngl 99 -c 131072 -fa on
   ```

   The log prints `draft acceptance = x (a / generated), mean len = y`; tg comes from the response `timings`. `-devd` puts the draft on the other card, which is the point of cross-device drafting: draft passes stop competing with the verify pass for one card's bandwidth.
3. **Interpret mean len, not t/s alone.** t/s = mean_len / verify_pass_time. A draft only helps if it raises mean len above the embedded-head baseline; a zero-acceptance draft still costs a full pass per token and lands below the plain no-spec rate.

## The ladder, measured (target: 35B-A3B MoE, IQ3_XXS, embedded MTP head)

| Draft | acceptance / mean len | tg |
| --- | --- | --- |
| embedded MTP head (baseline) | 0.83 / 3.5 | ~75 t/s |
| same-family sibling 9B, IQ1_M | ~0.6 / ~2.5 | ~58 t/s |
| self, Q1_0 requantised from the IQ3 file | 0.039 / 1.11 | below baseline |
| foreign 2B distillation, Q8 | 0.000 / 1.00 | below baseline |

## Why each rung failed (generalised)

- **A head distilled from the target's own logits is unbeatable.** It predicts the target's argmax by construction; no separate model does.
- **Requantising an already-quantised file without an imatrix destroys token-level agreement.** IQ3 -> Q1_0 scored 4% self-agreement. A proper imatrix IQ1_M from a high-precision source is a different animal — "1-bit of the model itself" only works when built from BF16/Q8 with an imatrix, which needs the large source file.
- **Dense drafts are self-defeating regardless of accuracy.** The draft must sustain roughly `1000 / verify_pass_ms * target_mean_len` tokens/s to keep the target fed; a dense 6.5-9.5GB draft on RDNA3 is bandwidth-capped below that, so raising the draft's quant lowers the feed rate faster than it lowers acceptance cost. MoE / low-active drafts are the only ones that clear it.
- **Deeper drafting is not free.** `--spec-draft-n-max 6` on a same-card embedded head dropped 75 -> 29.7 t/s: extra draft passes compete with the verify pass for one card's bandwidth. Deeper n-max is only interesting for a cross-card draft.

## Expected log noise (do not misread as corruption)

With an external `--model-draft`, the target's embedded MTP block is dropped from the graph and logs as `unused tensor blk.N.<tensor> ... ignoring`. That is normal; the same run without an external draft shows no such warnings.

## Related trap

Long-context decode is cheap on hybrid (DeltaNet-style) architectures — a 35B held ~75 t/s at 128K ctx and ~58 at its 256K native max with VRAM flat. If a run looks catastrophically slow at large ctx, check backend residency before blaming context: a resident llama-swap instance plus a new server means VRAM spill, which presents as ~4 t/s with no errors.
