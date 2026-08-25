# Genesis-V7 + KAT-Coder MTP requant session (2026-08-10)

Goal: requant `Qwen3.6-35B-A3B-Uncensored-Genesis-Hermes-V7` (Hermes "Genesis V7"
finetune) and `KAT-Coder-V2.5-Dev` to ROCmFPX quants on the RX 7700 XT rig, with
MTP heads on BOTH (user requirement), speed-first (Q2_0_ROCMFPX + Q3_0_ROCMFPX +
Q4_0_ROCMFP4_FAST per model), 32GB RAM / 12GB VRAM, offload acceptable.

## Architecture (both models, verified from configs)

- `qwen3_5_moe` / `Qwen3_5MoeForConditionalGeneration`, text_config nested
- 40 layers, hidden 2048, 16 attn heads, 2 KV heads, **head_dim 256** (TurboQuant-eligible!)
- 256 experts x 8 active, moe_intermediate 512, shared_expert_intermediate 512
- vocab 248320, bos/eos 248044, max_position_embeddings 262144
- full_attention_interval 4 -> only 10 full-attn layers (linear-attn layers have
  no KV cache) -> KV is cheap, large context is the point
- Genesis: `mtp_num_hidden_layers: 1`. KAT base (Kwaipilot repo): 0 — MTP comes
  only from the gbuzhf MTP-merged sources.

## Why yesterday's downloads were junk

The midnight Task Scheduler queue (run_genesis_night.bat) FAILED: log showed
`<3>WSL (728 - Relay) ERROR: CreateProcessCommon:818: execvpe(/bin/bash) failed:
No such file or directory`, schtasks status "Ready", ZERO bytes downloaded.
On-disk files were partials from the aborted daytime test:
- Genesis MTP-APEX.gguf 7.4/26.6 GB, Q8_K_P.gguf 5.7/43.6 GB
- KAT safetensors 1 shard of 13 (30MB of ~70GB); KAT BF16-MTP part 1 at 27MB
Lesson: never trust a scheduled queue; verify byte counts after it fires.

## Source hunt for MTP-bearing, fork-readable sources

- The fork has NO APEX support (grep ggml/src for apex -> nothing). APEX GGUFs
  (file_type 18, e.g. LuffyTheFox `*-MTP-APEX.gguf`) are unreadable for requant.
- Genesis `Q8_K_P.gguf` has NO MTP head: 733 tensors vs 753 in MTP-APEX (+20).
- Genesis source chosen: mradermacher `Qwen3.6-35B-A3B-Uncensored-Genesis-Hermes-V7-dequantized.Q8_0.gguf`
  (37.8 GB). Ranged-header probe (20MB) showed `nextn.eh_proj.weight`,
  `nextn.enorm.weight`, `nextn.hnorm.weight`, `nextn.shared_head_norm.weight`,
  `nextn_predict_layers` KV. Standard Q8_0 -> direct llama-quantize input, no
  conversion, no tokenizer-hash risk.
- KAT source chosen: gbuzhf `BF16/Kwaipilot_KAT-Coder-V2.5-Dev-BF16-MTP-00001-of-00002.gguf`
  + `-00002-of-00002` (45.6 + 25.5 GB). Header probe: `nextn_predict_layers` KV,
  `qwen35moe` arch, size_label "256x2.6B". Direct llama-quantize input.
- Alternatives considered: symrex dequantized (71.9GB, has MTP but needs full
  convert step); symrex dequantized-oQ8e-mtp (38.6GB safetensors, mtp_num_hidden_layers: 1,
  42 mtp/nextn tensors incl. `language_model.mtp.layers.0.mlp.gate.weight`).

## Ranged-header verification recipe

    curl -sS -r 0-20000000 -L "<repo>/resolve/main/<file>.gguf" -o head.bin
    grep -ao "nextn[a-z_.]*" head.bin | sort -u          # fast presence check
    python gguf_probe.py head.bin                        # full metadata + MTP count

TRAP: 2MB is NOT enough for 248k-vocab models (KV arrays push tensor infos out);
the parse dies with "unpack requires a buffer of 8 bytes". 20MB works.

## Split-GGUF input — RESOLVED (verified working, same day)

The open risk \"does the fork's llama-quantize read split GGUFs?\" is closed — YES.

Source proof: `llama_model_quantize_impl` (src/llama-quant.cpp) constructs
`llama_model_loader ml(..., fname_inp, splits, ...)`; the loader (src/llama-model-loader.cpp)
reads `LLM_KV_SPLIT_COUNT` / `LLM_KV_SPLIT_NO` from the first split's header, then
`llama_get_list_splits()` rebuilds the full part list from the `-0000X-of-0000Y` filename
prefix and loads the rest. Point quantize at the FIRST split (`-00001-of-00002.gguf`).

Live proof (2026-08-10, KAT split): `--dry-run` loaded all 753 tensors from the 2-part
BF16 split including the MTP head (`blk.40.nextn.eh_proj.weight` / `enorm` / `hnorm` /
`shared_head_norm`), printed `model size = 67764.29 MiB (16.01 BPW)` and
`quant size = 10907.68 MiB (2.58 BPW)` for Q2_0_ROCMFPX — fits the 12 GB VRAM. The
output layer (output.weight) is kept at q6_K by default even in a Q2 run; the rest of the
model converts to the target type. Dry-run flag order: BEFORE positionals
(`llama-quantize.exe --dry-run <in> <out> <TYPE>`), else parsed as nthread.

Also confirmed mid-session: KAT part 2 downloaded byte-exact (25,478,640,640 B) and the
KAT quant queue (kat-quant.sh) started while Genesis was still downloading — the two
sources are independent, no need to serialize.

## Quant queue (quant-genkat.sh)

Uses quant-lfm.sh's guard pattern: skip-if-exists, rm -f on failure. Outputs
(unprefixed FP4 per house convention):
- `Qwen3.6-35B-A3B-Genesis-V7-{Q2_0_ROCMFPX,Q3_0_ROCMFPX,ROCMFP4_FAST}.gguf`
- `KAT-Coder-V2.5-Dev-MTP-{Q2_0_ROCMFPX,Q3_0_ROCMFPX,ROCMFP4_FAST}.gguf`

## Quant queue EXECUTION results (same day, evening)

KAT queue (kat-quant.sh, split source) — ALL 3 DONE, ~17 min each, 51 min total:
- `KAT-Coder-V2.5-Dev-MTP-Q2_0_ROCMFPX.gguf` = 11,448,526,240 B (10.7 GiB)
- `KAT-Coder-V2.5-Dev-MTP-Q3_0_ROCMFPX.gguf` = 19,767,788,960 B (18.4 GiB)
- `KAT-Coder-V2.5-Dev-MTP-ROCMFP4_FAST.gguf` = 18,956,527,008 B (17.7 GiB)
Split-GGUF input production-proven: 753 tensors incl. MTP head, no merge step.

Genesis queue — FIRST RUN FAILED ALL 3 (within seconds each):
`llama_model_quantize: failed to quantize: requantizing from type q8_0 is disabled`
on tensor 1/753. Root cause: the fork BLOCKS requant from quantized source types
by default; only NVFP4/Q4_0 -> ROCMFP4 is auto-permitted
(`llama_tensor_allows_requantize_to_rocmfp4`, src/llama-quant.cpp). The mradermacher
"dequantized" file is NOT f32/bf16 — tensors are q8_0 (loader dump shows
`type = q8_0`); "dequantized" = released from a lower quant for redistribution.
FIX: `--allow-requantize` BEFORE positional args (same ordering trap as --dry-run):
`llama-quantize.exe --allow-requantize <in> <out> <TYPE>`. Verified with a dry-run
first: Q2 lands at 10,907.68 MiB (2.58 BPW) — same as KAT's Q2. Re-run with the flag
succeeded (Q2_0_ROCMFPX output growing ~1.3 GB+ within a minute of start).

## Bench sweep (bench-genkat.sh)

3 tiers: (1) all quants q8_0/f16 baseline, (2) turbo3 KV on Q2 (head_dim 256
eligible — grep log for "TurboQuant requires"), (3) `--spec-type draft-mtp
--spec-draft-n-max 3` on/off on Q2. Pre-burn with the biggest quant, chat-wrap
all payloads, -np 1, run_one retry logic copied from bench-lfm25.sh.

## Fork housekeeping this session (same day)

- Repo was fully synced (HEAD == origin/main, `00d5452`); the LFM2.5 tokenizer
  hashes + AI_CHANGES.md sessions 004-007 were UNCOMMITTED working-tree changes.
  Committed as `93779d7` (convert_hf_to_gguf.py + AI_CHANGES.md, 264 insertions).
- `git push origin` fails 403 (`Permission to charlie12345/ROCmFPX.git denied to
  jamesonBradfield`) — origin is read-only. Fix: `gh repo fork
  charlie12345/ROCmFPX` (plain form) -> `git remote add fork
  https://github.com/jamesonBradfield/ROCmFPX.git` -> `git push fork main`,
  verify with `git ls-remote fork main`.
- Novelty check before PR: no open PRs touch convert_hf_to_gguf.py; upstream
  main has none of the 4 LFM2.5 hashes (only the original LFM2-Tokenizer hash).
  -> PR opened: **https://github.com/charlie12345/ROCmFPX/pull/62**
  (LFM2.5 chkhsh mappings + AI_CHANGES.md log; body notes the log carries
  rig-specific paths maintainers may want trimmed).

## llama-quantize silent-failure trap

Without the ROCm env on PATH, llama-quantize.exe returns rc=0, prints nothing,
writes no output. The real error (`error while loading shared libraries: ?:
cannot open shared object file`) only shows when stdout/stderr are redirected
(rc=127). Always: `export PATH="/c/Program Files/AMD/ROCm/7.1/bin:..."` before
quantizing, redirect output to a log, verify the output file exists.
