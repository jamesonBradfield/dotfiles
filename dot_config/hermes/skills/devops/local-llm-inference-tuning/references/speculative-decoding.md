# Measuring speculative decoding (MTP, EAGLE3, ngram) on this rig

MTP/ngram/EAGLE3 gains are per-model and per-card, and the vendor numbers never transfer.
Always measure on the workload you actually run, at its real prompt depth.

## Method that works

1. **Use `llama-server`, never `llama-bench`, for speculation.** The bench has no spec flags; a
   bench "MTP" row measures nothing. (Drafting also needs `--parallel 1`; MTP cannot run with
   `-np > 1` or a multimodal projector.)
2. **Probe through raw `/completion`**, not `/v1/chat/completions`. A chat-templated synthetic
   prompt made a 35B emit end-of-turn immediately: 0 chars out, `eval time = 0.00 ms / 1 tokens`,
   and the draft never engaged. Read rates from the response's own `timings`
   (`prompt_per_second`, `predicted_per_second`) - no log parsing needed.
3. **Force a continuation** so the model cannot stop after one token: end the prompt with the
   opening of the expected output (`Output:\n[{` for JSON extraction). A prompt that is 120x
   repeated filler plus "Return the JSON now." is exactly the shape that degenerates.
4. Read acceptance from the server log, per request:
   `draft-mtp: #calls(b,g,a) = 3 0 0, #gen drafts = 0, #acc drafts = 0, #gen tokens = 0, #acc tokens = 0`.
   **`g = 0` means speculation never proposed a draft** - not a slow drafter, an inactive one.
   acceptance = `#acc tokens / #gen tokens`.
5. Compare against a no-spec run of the *same file, same card, same depth* in the same session.

## MTP specifics (fork and stock)

- Load line proves engagement: `creating MTP draft context against the target model`,
  `adding speculative implementation 'draft-mtp'`, then
  `n_max=3, n_min=0, p_min=0.75, n_embd=2048, backend_sampling=1`.
- **`p_min` (0.75) can suppress drafting entirely on a poor head** - a requantized MTP head can be
  degenerate, in which case `g = 0` forever. The head must be quantized with care like any other
  tensor (no imatrix -> argmax agreement collapses). **But check the probe before believing `g = 0`:**
  the same Genesis ROCMFPX head reported `#calls(b,g,a) = 3 0 0` under a chat-templated probe that
  generated zero tokens, then accepted **85.7%** (mean len 2.20) once the probe actually generated.
- **Quality caveat for deterministic work:** `Qwen MTP strict verification is disabled; greedy
  output may diverge from no-spec decoding (enable --spec-mtp-strict-qwen)`. For extraction where
  JSON must be reproducible, either enable strict mode (accepts less) or verify outputs.
- A GGUF can *declare* MTP and ship no `nextn` tensors (saw it: 681 tensors, 0 nextn). Check with
  the header scan (753 tensors with 4 `nextn.*` = intact).

## ngram speculation (ngram-mod / ngram-map-k)

- Verified against the installed build rather than docs: `llama-server --help` prints
  `--spec-type none,draft-simple,draft-eagle3,draft-mtp,draft-dflash,draft-dspark,ngram-simple,
  ngram-map-k,ngram-map-k4v,ngram-mod,ngram-cache` as a **comma-separated list**, so
  `--spec-type draft-mtp,ngram-mod` is expressible in the binary on this box today. Print the list
  before queueing a spec test — a colon-joined `key:value` syntax does not exist here.
- ngram parameters are discrete flags, never combined: `--spec-ngram-map-k-size-n` (lookup n-gram
  length), `--spec-ngram-map-k-size-m` (draft m-gram length), `--spec-ngram-mod-n-match`,
  `--spec-ngram-mod-n-max`, `--ngram-*-min-hits`.
- **Open question and the cheapest high-upside run on the board:** combining `draft-mtp,ngram-mod` is
  expressible, but whether ngram-mod consumes MTP-DRAFTED tokens (rather than drafting independently
  from the same context) is unmeasured. The `statistics` lines separate the implementations
  (`draft-mtp: #calls(b,g,a)` vs `ngram-mod:`), so one run on repetitive extraction JSON answers it.
  Hypothesis: on repeated JSON structure ngram-mod finds matches the MTP head has no information
  about, lifting mean acceptance where MTP alone collapses past position 1 (measured here: mean len
  2.20, acceptance per position (1.000, 0.200, 0.000)).

## EAGLE3 draft heads

- Usable GGUF carries `general.architecture = eagle3` plus `eagle3.target_layers` (e.g. `[2, 20, 37]`),
  `eagle3.target_hidden_size` (must match the target, 2048 for the Qwen3.6-35B-A3B family) and the
  same `vocab_size` (248320). Wrong hidden size or vocab = unusable, regardless of the README.
- Flags: `-md <draft.gguf> --spec-type draft-eagle3`, and `-devd Vulkan0|Vulkan1` to put the draft on
  the *other* card so drafting stops competing with the verify pass for bandwidth.
- **Feature-support checks: ask the CLI or load it, never `strings` a binary.** `/usr/bin/llama-server`
  is a ~14 KB wrapper ELF (the implementation is in `/usr/lib/libllama-server-impl.so` etc., find it
  with `ldd`), and even on the real library the string you want may live in a sibling lib - the eagle3
  arch name is in `libllama.so.0`, while the turbo KV kernels are in `libggml-vulkan.so.0`. Cheap and
  authoritative instead: read the flag's own allowed-values list (`llama-server --help` prints the
  full `-ctk/-ctv` type list) or just load the artifact.
- Accepting this from upstream is normal: EAGLE3 heads are trained per target architecture, and a
  draft trained on a different domain (e.g. MS COCO captions) still needs measuring on your prompts.

## Measured on this box (Vulkan, MI25 = drm card1 / 15.98 GiB, 7700XT = drm card2 / 11.98 GiB)

- dense 9B MI25: 33.8 -> 36.8 t/s with MTP (+8.8%). Drafting is not a dense win.
- 35B-A3B MoE dual: 56.3 -> 66.3 t/s with MTP (+18%).
- 8B-A1B MoE MI25: 143.7 t/s, 2.1x speculation multiplier (MoE per-step fixed cost amortization).
- Honest bound: verification is a full per-token pass (~290 GB/s effective), so a drafter competes
  with the verify pass. Prefill is untouched by any drafter, and at the extraction shape it is
  nearly ALL of the cost: 6,939 prompt tokens at ~341 t/s = 20.4 s of prefill against 0.3-0.8 s of
  decode for a 20-28-token JSON answer. Score speculation against that phase split, never against
  decode t/s alone — a +10% decode win is ~0.05 s on a 20 s request.
- **Engine verdict at the real extraction depth (6144):** the dual-GPU ROCMFP4_FAST file (`ts 4,14`)
  served ONE stream at ~32 t/s (7700XT shard pp6144 186.36 / tg 32.00, MI25 shard 42.35 / 17.49), while
  two models - one per card - ran two independent 35B-class lanes at 55.04 + 148.27 t/s. For this
  workload, two models beats one big model split across both cards.
- **Which local files can actually speculate:** Unsloth Qwen3.6-35B-A3B-UD-IQ2_XXS (66.7% acc, +10.4%
  over its own no-spec 57.97), Genesis-V7 Q2_0_ROCMFPX (85.7%), plus KAT/Ornith/Qwopus/Tiel. **No head:**
  HauhauCS IQ2_M/Q4_K_M, 2507 IQ2_XXS, Nail, hermes-qwen3.5 - i.e. the two models the extraction rig
  actually runs cannot speculate, so collecting MTP's gain on the MI25 lane means swapping a model
  mid-corpus.

## A slow drafter is an ACCEPTANCE problem until proven otherwise

Order of suspicion, with the measurement that separates each case:

1. **Acceptance first.** `t/s = mean-len / verify-pass-time`. At 16.7% acceptance (mean len 1.50,
   9 drafted tokens per call) the target runs ~6 verify passes per accepted token, so the rate falls
   ~45% regardless of card. Measured EAGLE3 on the MI25 target: 57.97 -> **31.14** t/s same-card and
   **31.32** t/s with the draft on the other card, prefill 421 -> 357-392. *Identical across
   placements* means the draft's LOCATION is second-order - the verify pass on the target's card is
   the cost. Contrast MTP on the same file/card/depth: 63.85-64.30 t/s (+10.4%, acc 66.7%).
2. **KV size cannot explain a weights-sized slowdown.** For the hybrid 35B-A3B family, KV is ~27 MB
   per 1K tokens: ~221 MB @8K, ~442 MB @16K, ~885 MB @32K = 1.8 / 3.5 / 7.1% of a 12.5 GB footprint.
   Quantizing KV (or turbo types) saves 150-300 MB - noise against 11.8 GB of weights, and it does not
   change how many times the target verifies. If a config does not fit, shrink the WEIGHTS first.
   Turbo KV (`TURBO3_0`/`TURBO4_0`) is fork-only: the stock server's allowed list is
   `f32, f16, bf16, q8_0, q4_0, q4_1, iq4_nl, q5_0, q5_1`, so turbo on a stock rig means moving the
   lanes to the fork build.
3. **Close it with a no-draft run of the same file/card/context in the same session.** Fast without
   the draft = the target fits and the loss is speculation overhead, not memory pressure.

## Triaging a draft model someone links you

- Usable in one flag: GGUF with `general.architecture = eagle3` and matching `target_hidden_size` +
  `vocab_size`, or an MTP GGUF carrying 4 `nextn.*` tensors.
- Not usable as-is: **safetensors** (needs a GGUF conversion first) and **OpenVINO/INT4 packs**
  (different runtime; needs dequant + reconvert). Multiple links are often the same model in
  different packagings - a quant repo is a descendant of the original, not a second candidate.
- Training domain predicts acceptance and nothing else does. Measure on your own prompts before
  adopting; a published acceptance number describes the publisher's workload.
