# LFM2.5 family requant — session detail (2026-08-07, Session 006 in fork AI_CHANGES.md)

Targets: LFM2.5-1.2B-Instruct, LFM2.5-2.6B, LFM2.5-8B-A1B, LFM2.5-8B-A1B-Opus-Distil
(reaperdoesntknow), Fabliq-8B-Agent-FromBase (LLM-OS-Models). All arch `lfm2` (dense)
or `lfm2_moe` (A1B: 8.42B total / ~1B active).

## Tokenizer chkhsh table (all map to pre "lfm2")

| chkhsh | Model(s) | Note |
|--------|----------|------|
| `169bf0296a13c4d9b7672313f749eb36501d931022de052aad6e36f2bf34dd51` | LFM2-Tokenizer (original) | long-upstream |
| `1695bc99c38f06ed8a7ab6d3e066ff571f9c5f8759e6eeba60afd0f221e2e858` | 1.2B-Instruct (current rev) | not in upstream |
| `9e454714343b69b99b71795c1d27a68c2a1d15dab111f4d353109f966af29da7` | 8B-A1B (upstream-recorded) | **stale**: no longer matches the current repo tokenizer.json |
| `5d5192db33764da7bf8147f23ca2c0f4e74fb549a2ecb9dc39eff533a5a267cc` | 8B-A1B / 2.6B / Fabliq current | tokenizer.json byte-identical (17905598 bytes) across all three |
| `87ab4b1536216e11d7a9b700bf6f8266d2742f26f436e8b557385f39cc891750` | Opus-Distil | tokenizer.json +275 bytes vs base |

Lesson: upstream's recorded hash can go STALE when LiquidAI re-uploads tokenizer.json.
Always hash the actual file you downloaded; one hash per model revision, not per family.
Ground truth for pre name: LiquidAI's own GGUFs declare `tokenizer.ggml.pre = lfm2`,
`tokenizer.ggml.model = gpt2` (read from the existing LFM2.5-8B-A1B-ROCMFP4_FAST.gguf).

## Architecture facts

- head_dim is ABSENT from config.json (all: hidden 2048, num_kv 8, num_attention_heads 32).
  CORRECTED (later same-day session): ALL LFM2.5 are head_dim 64 — 1.2B via the turbo error,
  8B-A1B via 32 heads / 2048 hidden AND its Q2_0 run log showing the same "got 64 (layer 2)"
  failure. The earlier "8B = 128, turbo3 works" claim was WRONG — the ~185 t/s back then was
  measured on the silent q8_0/f16 fallback. 2.6B is the same arch family -> expect 64; verify
  via GGUF head_count or a turbo3 init attempt before trusting any turbo3 result.
- NO MTP heads anywhere (no mtp/nextn tensors in 2302-tensor safetensors; no config keys).
  Nothing to paste from f16 — quants are complete-model. (Qwen3.5-9B-MTP is the one WITH a head.)
- 8B-A1B is a single shard `model.safetensors`; 2.6B is 2 shards (model-00001 ~5.1G +
  model-00002 62M) with index.

## Quant sizes (1.2B, from BF16 2.34G)

Q2_0_ROCMFPX 437M | Q3_0_ROCMFPX 634M | Q4_0_ROCMFP4_FAST 625M | Q4_0_ROCMFP4_FAST_COHERENT 663M | Q6_0_ROCMFPX 965M

## Quant sizes (2.6B, from BF16 5.40G — ALL 5 DONE, Session 006 continued)

Q2_0_ROCMFPX 1.1G | Q3_0_ROCMFPX 1.6G | Q4_0_ROCMFP4_FAST 1.4G | Q4_0_ROCMFP4_FAST_COHERENT 1.5G | Q6_0_ROCMFPX 2.1G

## Downloads (all THREE completed via throttled curl, byte-exact)

All landed at exactly **16,936,006,912 B** (8B-A1B, Opus-Distil, Fabliq — same family file size).
The curl error-18 resume loop handled repeated mid-transfer drops ("end of response with N bytes
missing") and still completed; verify byte count before converting, never trust the loop's `OK` alone.
BF16 conversions for 8B-A1B, Opus-Distil, AND Fabliq all completed rc=0 at **16.95G** each —
the 16.9G safetensors is the full weight set; "A1B" is active params per token, not total size.

## Smoke numbers (RX 7700 XT, 12GB)

- 1.2B Q4_0_ROCMFP4_FAST: 32.9 tps with n_parallel auto(=4); 126.1 tps at `-np 1`
  (256-tok run, prefill 498.9 t/s). Small models are latency/kernel-launch bound.
- Tokenizer parity check: /tokenize (add_special=true) == HF tokenizers lib, 211/211 ids.

## AUTHORITATIVE full-family bench — Run 5 (post-reboot, chat-wrapped prompt, 2026-08-07)

bench-lfm25.sh with pre-burn + warmup + sole-port-ownership + chat-wrapped 256-tok
payloads. ALL 25 rows valid (pred_tok 256). These supersede every earlier number
(including the warm-sweep table below: the 1.2B rows there were raw-prompt EOS garbage,
and 8B values were single-shot warm measurements).

| model | Q2_0 | Q3_0 | FP4_FAST | FP4_COHERENT | Q6_0 |
|-------|------|------|----------|--------------|------|
| 1.2B-Instruct | 281.2 | 196.6 | 275.0 | 269.1 | 206.8 |
| 2.6B | 167.8 | 101.5 | 156.5 | 147.2 | 109.0 |
| 8B-A1B | 209.2 | 145.4 | 201.9 | 191.0 | 146.6 |
| Opus-Distil | 208.8 | 144.7 | 203.7 | 191.1 | 147.7 |
| Fabliq | 209.6 | 144.4 | 202.9 | 190.7 | 147.9 |

All tps @ 256 tok, q8_0/f16 KV, -np 1. Prefill t/s: 1.2B ~1650-2750, 2.6B ~830-1425,
8B-class ~475-1120 (Q2/FP4F > Q3/Q6).

Reading the table:
- **The three 8B-class MoE models are speed-identical** (same 8.42B/1B-active arch):
  Q2 209, FP4F 203, FP4C 191, Q3/Q6 145-148. Model choice for delegation is a QUALITY
  decision, not a speed one.
- **Q2 wins raw speed by only ~3% over FP4_FAST** (209 vs 203); FP4F beats FP4C by ~6%.
  Both Q2 and FP4F are viable subagent defaults.
- **The old 298.6 tps single-shot warm number for 8B FP4F did NOT reproduce** under the
  full harness — the same unprefixed file measures 201.9 tps in run 5. Single-shot warm
  runs can overstate (no pre-burn clock state, no inter-combo contention); full-harness
  numbers are authoritative.
- Chat-wrapping the prompt also FIXED the run-4 anomaly where 8B/Opus/Fabliq Q6 stopped
  at 30 tokens — all 256 here.

## Pre-run-5 sweep (SUPERSEDED — kept for the failure narrative)

| model | Q2_0 | Q3_0 | FP4_FAST | FP4_COHERENT | Q6_0 |
|-------|------|------|----------|--------------|------|
| 1.2B  | 281.5 | 293.8 | 280.0 | 291.5 | 269.1 |
| 8B-A1B | 246.8 (COLD — needs warm re-run) | — | 298.6 (warm, old unprefixed file) | — | — |

- **Cold HIP kernel JIT is real and large**: 8B FP4_FAST measured 81.4 tps on the first
  process ever, 298.6 tps on the immediately-following process (same file/flags). First-run
  numbers are always suspect; warmup before measuring.
- One contaminated run (8B Q2 48.9 tps) happened while llama-quantize was hammering the CPU —
  bench only with the quant queue idle.
- MoE active-expert sparsity explains 8B numbers well above any file-size bandwidth floor.
- Old `LFM2.5-8B-A1B-ROCMFP4_FAST.gguf` lacks the `Q4_0_` prefix (quant-lfm.sh convention).
  quant-lfm.sh's 8B section DELIBERATELY keeps it (only Q3/FP4C/Q6 re-quantized from the new
  BF16), so this old 4.51G file remains the 8B FP4_FAST on disk.
- **ALL FP4 files for 2.6B/8B/Opus/Fabliq are unprefixed** (`-ROCMFP4_FAST.gguf`, verified
  by `ls /f/models/rocmfp4/` 2026-08-07). Any new script or llama-swap `--model` line must
  use the try-prefixed-then-unprefixed fallback (`${mf/Q4_0_/}`) — hardcoding either form
  silently skips models (see SKILL.md subagent-bench section).

## Final state — all 25 quants landed (5 models x 5 types, zero failures)

Queue ran 2.6B q5 -> 8B Q3/FP4C/Q6 -> Opus q5 -> Fabliq q5; the race was avoided because the
Opus/Fabliq BF16s (16.95G each) completed while the 8B quants were still converting. Sizes:

| model (BF16 src) | Q2_0 | Q3_0 | FP4_FAST | FP4_COHERENT | Q6_0 |
|------------------|------|------|----------|--------------|------|
| 1.2B (2.34G) | 437M | 634M | 625M | 663M | 965M |
| 2.6B (5.40G) | 940M | 1.4G | 1.4G | 1.5G | 2.1G |
| 8B-A1B (16.95G) | 2.79G | 4.60G | 4.51G (OLD file, kept) | 4.59G | 6.97G |
| Opus-Distil (16.95G) | 2.79G | 4.60G | 4.51G | 4.59G | 6.97G |
| Fabliq (16.95G) | 2.79G | 4.60G | 4.51G | 4.59G | 6.97G |

Final full-family bench (bench-lfm25.sh, warmup-included) launched after the queue cleared;
results = the AUTHORITATIVE Run 5 table above (25/25 valid rows).

## Download saga (Xet CAS errors)

- `hf download` died repeatedly with "Xet CAS Client Error" (transient CDN issue).
- Failure WIPES the partial local-dir files: Opus 4.4G -> 18M, 2.6B 1.1G -> 80M, Fabliq
  wiped twice. Retry loop rescued 2.6B on attempt 1 of the restart.
- `--local-dir` still stages on C: (~/.cache/huggingface grew 5.9G; C: hit 97% -> cleared,
  16G -> 21G free). Parallel downloads of the SAME repo contend on the HF cache lock.
- Fix used: throttled curl (`curl -sS -L -C - --limit-rate 8M --retry 5 --retry-all-errors
  https://huggingface.co/<repo>/resolve/main/<file> -o <dir>/<file>`, outer retry loop) —
  resumable, no cache, no rate-limit problem. User picks the rate (8M default).
- Windows curl.exe cannot write MSYS `/tmp/...` paths — use `C:/AI/...` or relative names.

## Converter change

`get_vocab_base_pre()` got 4 new `if chkhsh == ...: res = "lfm2"` entries (the four
non-original hashes above) in both `convert_hf_to_gguf.py` and `convert_hf_to_gguf_update.py`.
Probe/hash method: `tokenizers.Tokenizer.from_file(tok).encode(chktxt).ids` -> sha256(str(ids));
verified identical to `transformers AutoTokenizer.encode` (add_special_tokens=True) for 1.2B.

## Small-family batch — 230M / 350M / 1.2B-Thinking (2026-08-11)

User asked to quantize the three remaining small LFM2.5 repos (1.2B-Instruct was already
done). All three tokenizer.json hash to `169bf0296a13…` (original LFM2-Tokenizer, already
mapped) — **no converter change needed**. Downloads via `download_repo.sh` (throttled curl,
3 workers x 10M, filter for model.safetensors + tokenizer files); all three
model.safetensors sha256-verified vs X-Linked-ETag BEFORE converting (230M
`f630da86…`, 350M `1c9c77a4…`, 1.2B-Thinking `112fba7d…`) — the KAT lesson applied.

Conversion is nearly instant at these sizes (350M BF16: ~3s, 711,487,488 B). The 15-quant
queue (5 tiers x 3 models) finished in ~1 minute total (vs ~17 min per 35B quant).

Sizes (from BF16, in F:/models/rocmfp4/):

| model (BF16 src) | Q2_0 | Q3_0 | FP4_FAST | FP4_COHERENT | Q6_0 |
|------------------|------|------|----------|--------------|------|
| 230M | 108M | 125M | 125M | 144M | 190M |
| 350M | 147M | 194M | 191M | 210M | 294M |
| 1.2B-Thinking (2.34G) | 437M | 634M | 625M | 663M | 965M |

Smoke (chat-wrapped `<|im_start|>` prompts, port 9087, ROCMFP4_FAST tier, `smoke-lfm25-new.sh`):
- 230M: tokenizer MATCH (307/307 ids), 190.8 tps, correct "The capital of France is Paris." (8 tok, EOS'd naturally)
- 350M: tokenizer MATCH, 187.5 tps, same correct answer
- 1.2B-Thinking: tokenizer MATCH, 256.7 tps, emits a proper `<think>` reasoning block then the answer — **the Thinking chat template (preserve_thinking / keep_past_thinking jinja) is captured in the GGUF** (`tokenizer.chat_template` KV present; verified with a correct KV parser — gguf_peek.py hides it, see SKILL.md parser pitfalls). The model hits the n_predict cap while still reasoning (96 tok) — expected for a thinking model, not a bug.
- All three are tiny/overhead-bound, not VRAM-bound: 187-257 tps regardless of size; the 230M/350M 8-token runs are unamortized overhead floors (per SKILL.md, <40-token runs understate tps), so treat the Thinking's 96-token 256.7 tps as the most representative number.
- 1.2B-Thinking differs from 1.2B-Instruct only in the template: same arch, same tokenizer hash family, same quant sizes.
- Harness scripts created: `C:/AI/convert-lfm25-new.sh` (convert 3 -> fire quant queue, sequenced to avoid mid-write quants), `C:/AI/smoke-lfm25-new.sh` (3-model smoke: tokenizer parity via /tokenize + chat-wrapped completion, one server per model).

## `--reasoning off` does NOT suppress think blocks on 1.2B-Thinking (2026-08-11)

Tested directly: `llama-server ... --reasoning off` on LFM2.5-1.2B-Thinking-ROCMFP4_FAST.gguf.
Log shows `init: chat template, thinking = 0` (flag accepted) yet the model STILL emitted
`<think> Okay, let's see...` on a trivial prompt — 258.4 tps, all 64 tokens spent in the
reasoning block, empty final content. The variant is fine-tuned to reason first; the flag
only disables template-level thinking. Consequence: excluded from the Discord-VC model
discussion (every voice reply pays a full think preamble before speech); the instruct
sibling (`lfm2.5-1.2b-instruct`) is the VC pick — direct answers, ~190 tps, 596 MB.

## llama-swap wiring (4 small-family entries, 2026-08-11)

Added `lfm2.5-230m`, `lfm2.5-350m`, `lfm2.5-1.2b-instruct`, `lfm2.5-1.2b-thinking` to
`~/.config/llama-swap/config.yaml` (house pattern: launcher bat, `-ctk q8_0 -ctv f16`
for head_dim 64, `--ctx-size 65536 -ngl 99 --flash-attn on -np 1`). Verified:
yaml.safe_load OK (23 models), service restart (user did it — non-elevated `net stop/start`
fails error 5), `GET :9081/v1/models` shows all 4 REGISTERED (only working list endpoint;
`/models` and `/api/models` are empty), live `/v1/chat/completions` probes: 230M/350M/Instruct
returned "OK", Thinking returned empty content (reasoning_content populated — expected, see
above). Total config is now 23 models; 1.2B-Instruct note: its quant filename carries the
old `Q4_0_` prefix (`LFM2.5-1.2B-Instruct-Q4_0_ROCMFP4_FAST.gguf`) while the three new
quants are unprefixed — the config `--model` lines must each use the exact on-disk name.
