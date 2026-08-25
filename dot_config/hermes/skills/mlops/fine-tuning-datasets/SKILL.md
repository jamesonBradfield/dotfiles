---
name: fine-tuning-datasets
description: Build Unsloth fine-tuning datasets for agentic tool-use (tools only, no notes).
---

# Fine-tuning datasets (Unsloth)

Build JSONL training datasets to fine-tune small local models (Unsloth / LoRA / QLoRA).
The user's project (C:/AI/unsloth-dataset, Aug 2026): train a FUNCTIONAL CODING AGENT
that drives their toolset. Target base `gemma-4-e4b-it-qat`, but the dataset is
model-agnostic.

## When to use

- "build a dataset for unsloth", "train a model on my tools", "fine-tune a local model to do X"
- Extending or regenerating the dataset project at `C:/AI/unsloth-dataset`

## CRITICAL user decision: tools ONLY, no notes

The user explicitly rejected notes/knowledge content for this fine-tune:
"remove ALL NOTES, ONLY TOOLS! these notes are useless in the end goal of a
functional coding agent!" (Aug 2026). The corpus went school-notes-out -> substantive-
notes-only -> ALL notes removed. Do NOT re-add notes-QA tasks, knowledge grounding,
RAG-style context, or study/school content. The dataset is 100% agentic tool-use.

## Key principle: the dataset is model-agnostic

The dataset is just JSONL of conversations. The chat template (e.g. Gemma's native
function-calling syntax) is applied at TRAIN time by Unsloth from the base model's
tokenizer — NOT baked into the data. Build once, train on any base.

## Format (ShareGPT JSONL — Unsloth-native input)

One conversation per line:

```json
{"conversations": [
  {"from": "system",  "value": "<system prompt>"},
  {"from": "human",   "value": "<user request>"},
  {"from": "gpt",     "value": "<plan or intermediate text>"},
  {"from": "function_call", "value": "{\"name\": \"...\", \"arguments\": {...}}"},
  {"from": "observation",   "value": "<tool result, string or JSON>"},
  {"from": "gpt",     "value": "<final answer>"}
]}
```

- `function_call.value` = JSON string `{"name", "arguments"}`.
- `observation.value` = the tool's result (raw string or JSON).
- Every `function_call` is followed by an `observation`; conversations end with `gpt`.
- No-arg tools (game_stop, docs_stats, browser_snapshot, editor_save_scene)
  legitimately take `{}` — arguments must be a dict, NOT necessarily non-empty.

## User's environment (durable facts)

- **toolset**: Hermes native tools + MCP servers (godot-mcp-toolkit, docs-rag,
  nvim-lsp, mcp-diagnostics). Extract real schemas, don't invent them.
- **zk notes exist on disk but are EXCLUDED from training** (`C:/Users/mcraf/notes`).
- **project**: `C:/AI/unsloth-dataset` — `SPEC.md`, `tools_manifest.json`,
  `common.py` (S/H/G/C/O helpers + SYS), `data_godot.py` / `data_tools.py` /
  `data_meta.py` (authored example lists), `generate_batch.py` (assembler +
  validator), `train.jsonl` (output).

## Pipeline

1. `tools_manifest.json` — real tool schemas (`name`, `group`, `description`,
   `parameters[]`). EXTEND it as examples use more tools; it is the validator's
   ground truth (validator flags "unknown tool" for anything missing from it).
2. `common.py` — helpers: `S/H/G/C/O` build message dicts; `C(name, args)`
   JSON-serializes arguments; `O(value)` passes strings through, JSON-serializes dicts.
3. `data_*.py` — hand-authored conversation lists, one file per tool group
   (godot / terminal+file+docs / browser+memory+delegate).
4. `generate_batch.py` — merge all data lists, validate, write `train.jsonl`.
   Re-run after any data edit: `python generate_batch.py`.

## Real-trajectory mining (added 2026-08-17)

`mine_sessions.py` extracts REAL tool-call trajectories from
`C:\Users\mcraf\.config\hermes\sessions\request_dump_*.json` (API request
snapshots): groups dumps by session, takes the fullest, splits at user
messages into episodes, pairs tool_calls <-> results positionally, drops
Hermes-internal injected messages (`[Note:`, `[IMPORTANT:`,
`[This response was interrupted`). Output: `real_trajectories.jsonl`,
auto-merged by `generate_batch.py` when present.

Richer source — WIRED (2026-08-17): `mine_state_db.py` mines
`C:\Users\mcraf\.config\hermes\state.db` (SQLite). state.db stores one row per
message PER API REQUEST (cumulative re-send), so the miner: splits each
session's rows at id gaps into runs, takes the LAST run's final snapshot
(marker = last occurrence of the run's first user row), splits at user
messages into episodes, pairs tool results with tool_calls via
`tool_call_id`, and drops LCM-injected rows (`[Session Arc Summary`,
`[Recent Summary`, `[Your active task list was preserved`). Run both miners:
`python mine_sessions.py && python mine_state_db.py` — they merge into
`real_trajectories.jsonl` (deduped). State of the dataset after mining:
~112 real trajectories, ~203 examples total, ~935 function calls, 72 tools
in the manifest (16 added from mined sessions: clarify, skill_manage,
tool_call/tool_describe/tool_search, lcm_* family, docs_answer,
discover_tools — MCP tools are recorded prefixed `mcp__<server>__` in
state.db; strip the prefix before manifest matching).

Discipline tagging: `generate_batch.py` tags every example with a single
dominant `discipline` field (godot / docs/research / memory/lcm / browser /
skills / editor/lsp / tool-introspection / meta / core-tools). The taxonomy
lives in `DISCIPLINE_RULES` + `classify()` in generate_batch.py — most
distinctive first (manifest group match, then name set, then name
prefix); fallback is `other`. Filter with the helper script
`filter_dataset.py` (no args = distribution; `python filter_dataset.py
godot` = count; `godot -o train_godot.jsonl` = write filtered file;
`godot,skills` = multi-label).

## Verify a mining source BEFORE mining it

One SQL query answers "is this source worth mining?" — the traffic either
exists in state.db or it doesn't. Evidence (2026-08-17): asked whether
subagent sessions would fix the godot-tool imbalance. `sessions.source`
= 'subagent' (6 sessions) held ZERO godot calls, and the 3 passing the
5-call threshold were ALREADY in real_trajectories.jsonl (the miner has no
source filter — it mines every session, so nothing is excluded except the
current session). Godot-cwd sessions (23) contained only 2 godot-mcp calls
total: godot MCP traffic is scarce because the toolkit was only recently
wired — it accumulates with TIME (keep using the toolkit in real sessions,
re-run the miner), not by mining harder or lowering the threshold.
Schema facts: `sessions.source` ∈ {cli, discord, acp, subagent};
`parent_session_id` marks delegated subagent children; `cwd` /
`git_repo_root` identify project-domain sessions. Full numbers:
references/mining-source-evidence.md.

## Maintenance cadence (weekly re-mine cron)

`~/.config/hermes/scripts/remine_dataset.py` is a no_agent cron script
(job `dataset-remine`, schedule `0 18 * * 0`, output local-only — view via
cronjob list) that runs mine_state_db.py + generate_batch.py and prints a
status report with deltas vs the previous run (JSON sidecar
`remine_state.json`). Design + pitfalls + verification pattern:
references/mining-source-evidence.md.

## Validation rules (in generate_batch.py)

- Every line parses as JSON with a non-empty `conversations` list.
- First message is `system` or `human`; last message is `gpt`.
- `function_call` is always followed by `observation`.
- `function_call.value.name` must exist in `tools_manifest.json`.
- Arguments must be a dict (may be `{}` for no-arg tools).

## Running the fine-tune (Windows / ROCm)

`train_gemma4.py` executes the dataset: QLoRA 4-bit on the 7700 XT (12.9 GB VRAM), r=16 on
all linear layers, seq 8192, bf16, gradient checkpointing. Artifacts live on F: (base
F:/models/safe-tensors/gemma-4-E4B-it-qat, LoRA + merged out
F:/models/lora/gemma4-e4b-qat-tooluse[-merged], HF_HOME=F:/hf-cache) — C: needs only a few GB
for scratch. Launch recipe, the venv-shim/env-split anatomy, log-buffering quirks, the
the TdrDelay fix for load-phase TDR storms, plus health-check probes (GPU Engine
counter; the normal "1 thread CPU / quiet fans" profile) and the measure-all-
resources bottleneck triage (GPU duty vs CPU vs per-drive disk): references/windows-rocm-train-run.md.

## HF function-calling dataset (2026-08-17): hermes-function-calling-v1

When more/cleaner FC data is needed, the chosen external source is
`NousResearch/hermes-function-calling-v1` (Apache-2.0, the Hermes-2-Pro FC
dataset, 446 likes). Configs: func_calling (1893 multi-turn) +
glaive_func_calling (5209) + json-mode configs. Used: func_calling alone.

- **Format is NOT the project's S/H/G/C/O split.** Assistant calls live as
  `<tool_call>{json}</tool_call>` blocks inside `gpt` values; results as
  `<tool_response>` blocks inside `tool` values (Gemma-native FC syntax).
- `convert_hf_hermes.py` converts to train_hf.jsonl: parses the blocks,
  INTERLEAVES parallel calls (call1,obs1,call2,obs2 — the source packs N
  calls in ONE assistant turn; the trainer renders each function_call as its
  own assistant turn, so un-interleaved multi-calls break call->obs ordering),
  tags `discipline` = source `category` (60 industry categories).
- Source quirks: ~42% of examples END in a function_call (truncated
  conversations — fine for training, they teach call emission); obs count
  < call count (unmatched calls emitted trailing).
- **DATA QUALITY (bit us 2026-08-17): ~27% of the source's function_call
  values are BROKEN double-encoded JSON** — outer JSON string whose inner
  user text has unescaped quotes (json.loads throws, killing the trainer at
  formatting time). `is_valid_call()` in convert_hf_hermes.py drops broken
  calls WITH their paired responses (never emit orphan tool turns), and
  examples left with zero calls are dropped entirely: 1893 -> 1090 kept.
  Validate every converted file with the same json.loads+name check before
  launching (the trainer crashes at dataset build, ~4 min into load — past
  the TDR window, so it looks like a GPU problem but is data).
- `train_hf.py` = fork of train_gemma4.py: DATA=train_hf.jsonl,
  OUT=F:/models/lora/gemma4-e4b-hf-fc, num_train_epochs=2 ≈ 274 steps
  (1090 examples kept of 1893). MEASURED rate ~250-270 s/it — NOT the hoped
  4-8 h; step cost is overhead-bound (next bullet), hence train_hf_fast.py.
  The 203-example mined run was the wrong config: 6 epochs ≈ 13.5 h at
  328 s/it.
- Base model's own <|tool_call|>/<|tool_response|> template renders the
  converted rows via the SAME sharegpt_to_text path — no template surgery.
- **Step cost is O(N^2) MATH attention, NOT fixed overhead (corrected 2026-08-18)**:
  on ROCm, torch gates its fused flash/mem-efficient SDPA behind
  TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1 (read once at torch C++ load); gate shut =
  MATH fallback materializes the full N x N score matrix, twice for training. That is why
  epoch 1 (front-loaded long examples) ran 268s/it and epoch 2 (short mix) collapsed to
  ~90s/it — quadratic in length, not a fixed per-step tax. FINAL MEASURED OUTCOME (run completed
  2026-08-18): 274/274 in 13h57m = 183 s/it average — the 90-100 s/it readings were a mid-epoch-2
  transient; late epoch 2 re-slowed (long examples at the dataset tail), which CONFIRMS the
  quadratic-length model over any fixed-tax model. Up to ~22x / 67x memory per unsloth
  PR #8821 (measured on this exact torch build). Local check: the unsloth_studio torch wheel
  ships aotriton_v2.dll + aotriton.images/amd-gfx11xx (covers gfx1102) — kernels exist, gate
  is the only wall. `train_hf_fast.py` = batch 2 + grad-accum 4 + seq 4096 + the flag; bench
  steps 2-3 before committing. Full research, AMD official-support matrix, Strix Halo verdict,
  and diagnostic probes: references/rocm-windows-attention-gate.md. No save_strategy anywhere:
  killing a run loses ALL progress — checkpoints would make config experiments free.
- **WSL2 = the PRIMARY AMD training path (user decision 2026-08-18)**: user skipped the
  native AOTriton flag bench ("I can't have another 5-24 hour fine tune of a 4b model") and
  went straight to WSL2; native Windows ROCm ("No ML training support") is now the fallback,
  NOT the default — do not re-propose flag-bench-first sequencing. EXECUTED + VERIFIED
  2026-08-18: Ubuntu-24.04 on F:\WSL (vhdx), root user, .wslconfig memory=28GB (raised from 20GB — but see bench subsection: the VM
 cap does NOT fix the DXG alloc wall), /dev/dxg,
  SDK headers were already on the host so NO UAC prompt; installer exit 0 (~19 min) →
  torch 2.9.1+rocm7.2.1 (official Radeon-on-WSL combo — NOT 2.11/rocm7.13), cuda_avail True,
  device "AMD Radeon RX 7700 XT", rocminfo reports gfx1101 (Navi 32), unsloth 2026.8.18
  imports from /root/.unsloth/studio/unsloth_studio, AOTRITON+DXG flags in /root/.bashrc
 (BUT `wsl -u root -- bash -lc` never sources .bashrc — non-interactive login shell — AND
 `export VAR=1` inside the wsl.exe argument string is ALSO dropped (verified UNSET via a
 file-write probe; mechanism = MSYS/wsl.exe arg gauntlet) — the ONLY channel that works is
 os.environ.setdefault in the python script BEFORE `import torch`, or wrap the inner
 command in a script file under /mnt/c and invoke that. Flag missing = causal SDPA falls
 to MATH and OOMs at step 1; also pass device_map="cuda:0" under DXG or accelerate's auto
 map offloads to CPU).
  Execution runbook + pitfalls (wsl --install hangs at the OOBE username prompt
  → kill the client and use `wsl -d <name> -u root`; wsl.exe stdout is UTF-16 → pipe through
  `tr -d '\0'`; install.sh is safe non-interactively as root — prompts read /dev/tty with
  "n" fallbacks; log INSIDE WSL to avoid UTF-16/MSYS mangling; HF_HOME=/mnt/f/hf-cache
  shares the native cache so no re-download; MSYS curl -o /c/... fails → use C:/...;
  BENCH COPIES: sed-translate Windows paths to /mnt/... forms, cap with max_steps=8, and
  ALWAYS redirect OUT to a scratch dir — a capped run still executes the final
  save_pretrained and would overwrite the real LoRA):
  references/rocm-wsl2-rocdxg.md. Plan file C:/AI/unsloth-dataset/WSL2_SETUP.md (driver
  32.0.31035.1003 qualifies for ROCDXG).

### WSL2 bench: gate opens, memory does not (2026-08-18, verdict pending)

- **AOTriton gate CONFIRMED OPEN in the WSL torch build** (2.9.1+rocm7.2.1): a causal SDPA
  probe with the flag set pre-import prints "Using AOTriton backend for Efficient Attention
  forward..." (aten/.../hip/attention.hip:1452) and peaks at 128 MB (B=2 H=16 N=4096 d=64)
  / 240 MB (B=1 d=256) vs ~1 GiB+ math score matrices. The gate is NOT the WSL speed
  limiter. The flag also survives the full torch→datasets→unsloth import chain (probe:
  scripts/sdp_attention_probe.py).
- **WSL sees ~11.80 GiB VRAM vs native ~12.0 GiB** — plus INVISIBLE DXG/driver overhead
  (~0.6-0.9 GiB unaccounted: torch's allocated+free < reported total, and a 370 MiB request
  failed with 725 MiB "free+reserved" visible — the HIP driver pool is exhausted FIRST).
  The "~4 GiB per token anomaly" is RESOLVED (2026-08-18 probes): bnb 4-bit on ROCm stores
  weights UNPACKED as uint8 (~1 byte/param, NOT 0.5). Measured MODEL_BYTES=10.03 GB for the
  8.6B gemma4 = 8.6 GB uint8 + 1.34 GB fp16 embeddings (quantization_config confirms
  nf4/double_quant — quantization is real, the storage is just not packed). **Fit verdict
  (all measured): with towers kept, NOTHING fits — batch 2 x 4096, batch 1 x 4096/2048/1024
  all OOM'd** (model 10.03 + ~0.75 transient > 11.80 wall; seq-independent — model floor
  dominates, GC force-enable doesn't help). **The real lever: drop the vision/audio towers
  after load** (`del model.vision_tower/audio_tower/embed_audio/embed_vision` on the
  unwrapped model + gc.collect() + torch.cuda.empty_cache()) — text-only training never
  touches them (proven by the text-only GGUF); measured 10.14 → 9.18 GiB (-0.96 GiB). With
 towers dropped, seq 4096 still OOM'd (10.19 GiB) and seq 2048 OOM'd identically
 (10.28 GiB, 512 MiB req failing with 1.03 GiB "available" = 711 free + 319 reserved).
 **REFUTED fix: .wslconfig memory 20->28GB changed NOTHING — byte-identical OOM numbers
 (711.73/319.36/10.28) across a full VM restart. The DXG wall is NOT a VM-RAM cap; the
 plan's "memory=20GB covers the librocdxg VRAM-cap issue" note does NOT apply to this
 failure.** REFUTED cause: attention gate — a discriminating probe shows AOTriton engages
 for BOTH calling conventions at the training shape: attn_mask 92 MB, is_causal 68 MB
 peaks with the "Using AOTriton backend" warning, so the training-path 512 MiB alloc is
 NOT a math score matrix. **Failure signature: deterministic once ~10.2-10.8 GiB is
 committed — ANY request >= ~370-512 MiB fails even with ~1 GiB torch-visible free, with
 expandable_segments active (PYTORCH_ALLOC_CONF verified: the deprecation warning
 vanished) → consistent with a librocdxg/DXG heap cap (ROCm/ROCm#6022 family), not
 **REFUTED lever (run 12): use_cache=False forced on ALL THREE gemma4 config layers
  (model.config, config.text_config, language_model.config — KV-shared cache was NOT the
  block) + memory_summary-on-OOM wrapper: identical 512 MiB OOM at 10.28 GiB (570.78 free).
  Census on OOM: 10530 MiB allocated / 140 reserved segments / 84 GiB tot-alloc vs 74 GiB
  tot-freed in the first step (heavy bnb dequant churn) — no single named block; the wall
  behaves like a DXG heap cap past ~10.5-11 GiB committed regardless of request shape.
  Run 13 (seq 1024, towers dropped) VERDICT: **forward + backward COMPLETED at 10.17 GiB**
  — died at the very END of the step in the LOSS: unsloth_zoo/fused_losses/cross_entropy_loss.py:124
  `compute_fused_ce_loss` → `cross_entropy(logits.view(-1, vocab_size).float().contiguous())`.
  **RED HERRING — the 512 MiB block is NOT the loss (run 13's traceback was misleading;
  refuted by run 14)**: replacing the loss with unsloth.kernels' TRITON fused CE (near-zero
  buffer; patch verified applied — log prints "KERNEL_LOSS_PATCHED") STILL OOM'd
  byte-identically — 512.00 MiB request @ 10.28 GiB allocated, 711.74 free / 319.36
  reserved-unallocated, the SAME numbers as runs 10-12. Interpretation: with
  expandable_segments the ~512 MiB request is the caching allocator GROWING the heap (new
  segment), and the DXG driver refuses past ~10.5-11 GiB committed regardless of what the
  buffer is FOR. Run 13's loss upcast was merely the allocation that happened to push past
  the cap; remove it and the wall just fails on the next ~512 MiB request. **Conclusion:
  WSL/ROCDXG has a hard heap cap (~11.2 GiB driver / ~10.5-11 GiB torch-committed) and the
  E4B 4-bit config (9.18 GiB towers-dropped + ~1.1-1.4 GiB transient) does NOT fit — the
  loss fix is a real memory-light knob for future low-VRAM runs but was NOT the binding
  constraint here.** The re-patch itself is still valid technique: unsloth ships TWO
  competing loss patches; the zoo one (unchunked, memory-heavy) runs last and wins by
  default. `from unsloth.kernels.cross_entropy_loss import patch_loss_functions;
  patch_loss_functions(torch_compile=False)` after model load re-patches transformers'
  LOSS_MAPPING (resolves per-call by class-name regex) to Fast_CrossEntropyLoss, which
  streams fp32 logsumexp per 4096-vocab block — near-zero buffer, no .float() materialization.
  Mechanism + env vars (UNSLOTH_CE_LOSS_TARGET_GB / N_CHUNKS only affect the llama/mistral
  chunked path, NOT transformers-native gemma4): references/unsloth-fused-loss-patch.md.
  **REFUTED lever (runs 15-17): padding-free never engaged and wouldn't have fit anyway.\\n  unsloth's collator pads batches to max_seq_length; `padding_free=True` on UnslothTrainer was\\n  tried with probes — the config attr stayed UNSET (`PADDING_FREE cfg: UNSET` — the trainer\\n  kwarg does NOT set model.config.padding_free for gemma4; auto-enable targets other configs)\\n  and the run still OOM'd byte-identically at 10.28 GiB + 512 MiB request. The natural-token\\n  probe also crashed (formatting_func returned None for sample 0 — guard probes with\\n  try/except, the trainer itself renders via the dataset path). Run 17 (kernel loss + seq 1024)\\n  also died at the same wall. **FINAL VERDICT (2026-08-18, 17 runs): WSL2/ROCDXG CANNOT train\\n  this model on the RX 7700 XT — hard heap cap ~11.2 GiB driver / ~10.5-11 GiB torch-committed\\n  vs E4B-4bit needing ~10.7-11.3. The DXG overhead (~0.8-1 GiB less usable than native) is\\n  exactly the margin the model needs. Native Windows is the ONLY path; its speed lever is the\\n  AOTriton flag + train_hf_fast.py config (batch 2 / grad-accum 4 / seq 4096), NOT WSL.**\\n  Process Lasso ruled out as a cause (see below). Do not re-attempt WSL training for this model\\n  class on this card without a smaller model or a real VRAM reduction.\\n  **REFUTED advice (2026-08-19): `export HSA_OVERRIDE_GFX_VERSION=11.0.0` does NOT unlock\\n  WSL2 training.** This is common article/forum advice ("gfx1101 gets filtered out by default,\\n  spoof to gfx1100"). Measured rebuttal: (1) WSL already enumerates the card fine —\\n  torch.cuda.is_available()=True, device "AMD Radeon RX 7700 XT", rocminfo gfx1101 — no\\n  override needed for detection; HSA_OVERRIDE changes the target ISA, it does NOT add memory.\\n  (2) The binding constraint was NEVER arch filtering — it is the librocdxg/DXG heap cap\\n  (~11.2 GiB driver / ~10.5-11 GiB torch-committed), and the override adds zero bytes to it.\\n  (3) Qwen3.8-9B (9.6B) is ~11% bigger than E4B: 4-bit unpacked model alone ~11.2-11.4 GB >\\n  the ceiling before one forward pass. (4) The article's mechanics don't even apply here:\\n  our WSL is root+bash (no ~/.zshrc), and `wsl -u root -- bash -lc` never sources .bashrc\\n  (verified via /tmp/envtest.txt). And the "20-hour native runs" premise is wrong: E4B took\\n  13h57m native; Qwen3.8 projects ~11-18h with the FLA+math config. Any future "just set\\n  HSA_OVERRIDE and WSL will train" advice is refuted by 17 OOM runs — the wall is memory.\\n
- **Suspected host-tool interference (Process Lasso etc.) — forensics, 2026-08-18**:
  user asked whether Process Lasso could have caused the OOMs. Answer was NO, via a
  repeatable check: (1) PL rules live in the registry — `reg query HKLM\SOFTWARE\Bitsum`
  shows only a `Counters` key (process names python.exe/wsl.exe/vmmemWSL with REG_BINARY
  values = MONITORING data, not rules); zero rule/override entries anywhere → no
  affinity/priority rules on the stack. (2) Mechanism check: a host process tool has NO
  GPU-memory control whatsoever — a HIP OOM is inside the WSL VM (driver accounting:
  "total capacity 11.80 GiB... free"), unreachable from Windows process land. (3) WSL2
  python runs INSIDE the utility VM; the host only sees `vmmemWSL.exe` — PL cannot even
  enumerate the actual python process, let alone throttle it. (4) Byte-identical OOM
  numbers across VM restarts = deterministic allocator wall, not environmental
  throttling (throttling would vary the failure point). Generalize: before blaming a
  host-side tool for a GPU/VM workload failure, verify it has a MECHANISM to reach the
  failing subsystem, check its rule store (registry/ini) rather than its process
  presence, and use failure-determinism across restarts to separate environment from
  hardware/allocator limits.
 probe: "unsloth" gradient checkpointing SILENTLY no-ops
  under DXG (GRAD_CKPT_ENABLED=False; force model.gradient_checkpointing_enable()) — but GC
  alone doesn't fix the OOM (model floor dominates). **Probe what actually loaded BEFORE
  theorizing about OOMs** (7 wasted runs): print quantization_config, MODEL_BYTES =
  sum(p.numel()*p.element_size()), layer-0 q_proj weight dtype (uint8 = 4-bit,
  float16 = NOT quantized), max_memory_allocated after load. Gotcha: model.config is a
  PretrainedConfig — .get() raises AttributeError, use getattr. Speed verdict STILL OPEN
  (no training step completed before the OOMs). Run-by-run table + probes:
  references/rocm-wsl2-bench-oom.md.
- torch 2.9.1 deprecates PYTORCH_CUDA_ALLOC_CONF → use PYTORCH_ALLOC_CONF (script-side
  setdefault still reaches torch — the deprecation warning is the proof it landed).

## Post-training: merge + GGUF (2026-08-18)

Training finished 274/274 and the LoRA saved, then the script EXITED 1 at the final
`merge_and_unload()` — an exit-code-1 completion notification may be a POST-TRAINING merge
crash, not a lost run: `save_pretrained` (adapter) runs BEFORE the merge in train_hf.py, so
the adapter is always safe; check the log tail.

- **peft bnb merge is broken for GGUF anyway**: `merge_and_unload()` on a 4-bit model hit
  `AttributeError: 'Parameter' object has no attribute 'quant_state'` (peft bnb.py:404).
  `for_inference()` is NOT the cause (source-verified: it only sets eval/checkpointing
  flags). Deeper: peft's bnb merge RE-QUANTIZES merged weights back to 4-bit Params4bit —
  it can never emit plain BF16 for GGUF conversion, and the round-trip is lossy.
- **Working merge = manual per-module dequant**: `merge_hf.py` — dequantize_4bit(base) ->
  fp32, + `get_delta_weight(adapter)` -> fp32, -> bf16, stream to CPU, save safetensors with
  ORIGINAL HF key names. Per-module streaming keeps the VRAM peak tiny — essential for an
  ~12 GB bf16 model on 12.9 GB. **KEY-SPACE TRAP (corrupts the file silently)**: peft's
  `named_modules()` paths carry the `base_model.model.` prefix but `state_dict()` keys do
  NOT — strip the prefix in the merge loop too, and ASSERT the output key set == the base
  file's safetensors keys (minus dropped towers) or the GGUF converter dies on
  `Can not map tensor`. **Pass-through weights: read them DIRECTLY from the base bf16
  safetensors file** (`safe_open` -> `get_tensor` -> bf16) instead of the peft model's
  state_dict — original precision (no lossy 4-bit->fp32->bf16 on untrained layers), no
  bnb metadata leak (input_max/input_min/absmax/quant_map/quant_state.* all stay out by
  construction), and no lm_head-tie question (base simply lacks lm_head.weight, so the
  merged file does too and the converter materializes output.weight from tied
  embed_tokens). The base file's key list is also the ground truth for the assertion.
  `load_adapter(dir, "hf-fc")` — the adapter name is a REQUIRED
  positional arg in peft 0.18.1 (bare `load_adapter(dir)` raises TypeError); pass any
  distinct name, NEVER "default" (get_peft_model pre-creates a random default adapter, so
  "pick the adapter != default" finds nothing). Use that name in get_delta_weight().
  Benign during load: "Skipping ... no quant_state found" on a few k/v projections =
  unsloth VLM skip-list quirk (#4208); those modules stay 16-bit and the merge's
  plain-weight branch handles them.
- **gemma4 KV-shared layers — skip target keys absent from the base file**: gemma4's
  `num_kv_shared_layers: 18` means the checkpoint stores k_proj/v_proj ONLY for layers
  0-23 (last 18 layers have NO k/v tensors). Sharing is cache-level: HF
  modeling_gemma4.py:1199 reads `past_key_values.shared_layers[kv_shared_layer_index]` —
  shared layers never call their own projections, so their LoRA deltas are zero-gradient
  dead weight. The merge loop must SKIP any target key not in the base key set (36 keys
  here) or the key-set verifier fails with 36 extras. Their absence is NOT lost training.
- **`target_modules=["all_linear_layers"]` FAILS on multimodal models** (gemma-4-E4B):
  RuntimeError "No layers to finetune" — must pass the explicit projection list
  (q/k/v/o/gate/up/down_proj), byte-identical to what the training script used.
- **gemma4 GGUF: only the local llama-turboquant-thetom fork converts it** (upstream
  llama.cpp master included has NO gemma4 converter). Fork's conversion/gemma.py registers
  Gemma4Model / Gemma4UnifiedModel / Gemma4AssistantModel; runtime arches gemma4 +
  gemma4-assistant (it also serves gemma4-v2). Text-only = TWO changes: (1) patch
  config.json `architectures` to ["Gemma4UnifiedForConditionalGeneration"] (top level +
  text_config; text_config is auto-promoted to root hparams), AND (2) the safetensors file
  must contain ONLY text tensors — the converter's filter passes unknown names through and
  map_tensor_name RAISES on unmapped tensors, so leftover audio/vision tower tensors kill
  it. Merge reruns re-copy config.json from BASE, overwriting the patch — patch AFTER the
  Converter outtypes are f32/f16/bf16/q8_0/tq1_0/tq2_0 ONLY — K-quants go through
  build-hip/bin/llama-quantize.exe (the rotorquant build has no quantize tool).
- **llama-quantize on Windows = launch via cmd/.bat, never MSYS bash**: the HIP-linked
  exe (build-rdna3 AND the thetom build-hip 9KB wrapper+impl split) fails under git-bash
  with `error while loading shared libraries: ?` (delay-loaded HIP runtime DLL name the
  MSYS loader can't resolve — pipe-masked exit codes 0/127 make it look like success;
  check `$?` WITHOUT a pipe). A .bat run via `MSYS2_ARG_CONV_EXCL='*' cmd /c '...bat'`
  shows the real error: first `0xC0000135 STATUS_DLL_NOT_FOUND` — fixed by
  `set PATH=C:\Program Files\AMD\ROCm\7.1\bin;%PATH%` in the bat. Then `invalid ftype
  'out.gguf'` if you used short `-a`: this fork only knows the LONG `--allow-requantize`
  and `-a` is parsed as the ftype positional, eating the output path. And q8_0 -> K-quant
  requantize is DISABLED by default (`requantizing from type q8_0 is disabled`) —
  `--allow-requantize` required. Working recipe is embedded in gguf_hf.sh [3/4]
  (writes run_quant.bat, invokes via cmd). VERIFIED END-TO-END 2026-08-18: merged 665
  tensors / 7.46B params -> q8_0 7.93GB -> Q4_K_M 5.03GB (5.64 BPW), served on the
  rotorquant build and answered with `<|tool_call>call:get_weather{"city": "Paris"}
  <tool_call|>` — the FC fine-tune works. llama-swap entry `gemma4-hf-fc` added to
  config.yaml (no hot reload: `POST /reload` = 404; needs `net stop/start llama-swap`
  as admin to activate).
- **QWEN3.5/QWEN3.8 NATIVE ROCm FINE-TUNE PLAYBOOK (2026-08-19, empero-ai/Qwen3.8-9B):**
  - `qwen3_5` is in unsloth's FORCE_FLOAT32 list (GDN layers NaN grad norms on fp16) — train bf16 only, `fp16=False` in args.
  - Tokenizer has NO `<|tool_call|>`/`<|tool_response|>` (unlike gemma4) — `tokenizer.add_special_tokens({"additional_special_tokens": [...]})` + `model.resize_token_embeddings()` BEFORE get_peft_model; anchor-init new rows from EOS embedding (unsloth LoRAs embed_tokens, so the new rows DO train via the LoRA delta). Gemma4 needed none of this.
  - Tower drop path: `Qwen3_5ForConditionalGeneration.model` (Qwen3_5Model container) = `{visual: Qwen3_5VisionModel, language_model: Qwen3_5TextModel}` → `model.model.visual = None` + gc + empty_cache. All visual call sites gated on image/video inputs — safe for text-only. REQUIRED on the 7700 XT: 9.6B text ≈ 10.2 GB resident (4-bit unpacked 1 B/param + bf16 embed/lm_head at 248,320 vocab), towers would push past the 11.98 GiB wall.
  - Config carries an MTP head (`mtp_num_hidden_layers`/`mtp_use_dedicated_embeddings`) — merge preserves it → GGUF conversion carries it → speculative decode on serve (rocmfpx converter has `_Qwen35MtpMixin`).
  - **ATTENTION IS THE SPEED TRAP (measured 2026-08-19): Qwen3.5 head_dim 256 has NO prebuilt kernel anywhere in this stack.** AOTriton ships only `bf16@16_128` gfx11xx images (verified: torch/lib/aotriton.images/amd-gfx11xx); TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1 does NOT help (no 256 kernel to unlock) — SDPA falls to torch's Triton-JIT flash, recompiling per sequence shape (~192 compiles by step 2; step 1 = 35+ min). FIX: force the math backend in-script right after `import torch` — `torch.backends.cuda.enable_flash_sdp(False); torch.backends.cuda.enable_mem_efficient_sdp(False); torch.backends.cuda.enable_math_sdp(True)`. Math O(N^2) score matrix @seq 4096 = 16 heads x 4096^2 x 2B = 537 MB — fits the 11.98 GiB wall. This torch build also LACKS torch.distributed (`torch._C._distributed_c10d` missing): never import transformers Auto* classes in probe scripts (torchao→distributed chain crashes even with torch imported first); the training script never touches that path.
  - **24 of 32 layers are `linear_attention` (gated-deltanet)** — keep unsloth's vendored FLA Triton kernels ENABLED (default): they compile silently and run fast. Do NOT set UNSLOTH_DISABLE_HOPPER_FLA_BWD — it forces the slow sequential pure-torch deltanet (measured 8:25/step vs 4:56 with FLA). The grid_desc log spam is Triton-JIT SDPA, NOT FLA.
  - Measured step 1 (all configs, same deterministic loss 0.6483): AOTriton flag alone = 35+ min (never completed); FLA off (pure-torch) = 8:25; **FLA + forced math = 4:56 (best)**. Steps stay slow while new sequence lengths compile (epoch 1), then fall toward the floor as shapes repeat (E4B curve: 338s → 92s).
  - `packing=True` is IGNORED for processor-based models (`packing=True ignored (processor-based model)` — Qwen3VLProcessor): steps stay 274; don't plan around packing for qwen3_5.
  - from_pretrained returns a **Qwen3VLProcessor**, not a tokenizer — `len()` raises. Unwrap `tokenizer.tokenizer` for add_special_tokens / resize / convert_ids_to_tokens; the processor still handles apply_chat_template and UnslothTrainer processing_class.
  - Chat template: tool_call `arguments` must be a **dict** — the template iterates `tool_call.arguments|items`; passing a JSON string crashes `TypeError: Can only get item pairs from a mapping.` (json.dumps'ing args in the converter = this crash).
  - Studio `Scripts/python.exe` is a **uv launcher shim** that re-execs the real Python312 (`C:/Users/mcraf/AppData/Local/Programs/Python/Python312/python.exe`) — process trees are bash → shim → Python312; GPU-counter pid filters must target the real (grand)child PID.
  - **'F:/models/hf/Qwen3.8-9B-Distill' IS empero-ai/Qwen3.8-9B** — the creator just renamed it (verified: identical sha256 90d46f17...); `F:/models/safe-tensors/qwen3.8-9B` was a redundant re-download of the same file.
  - Proven envelope: batch 1 × grad-accum 8, MAX_SEQ 4096 (dataset p90 2406), r=16 all linear, lr 2e-4, 2 epochs = 274 steps, FLA + forced-math; step 1 4:56, steady-state target 120-250 s/it → ~11-18 h for 2 epochs (epoch 2 faster — all shapes cached). `save_strategy="steps" save_steps=50 save_total_limit=3` (insurance — the E4B run had zero checkpoints).
  - Script: `C:/AI/unsloth-dataset/qwen38_train.py` (argv 1 = smoke step count; 0 = full run). Smoke run table, kernel-discovery evidence, launch/monitor commands: references/qwen3_5-rocm-attention.md.
  - **FULL-RUN MEASUREMENTS (2026-08-19, validates the envelope):** 297 s/it at step 29 (still compile phase) → 189 s/it at step 101 — follows the E4B curve shape (compile-heavy start, fall toward the floor as shapes repeat). tqdm's ETA extrapolates the CURRENT rate and is a liar during epoch 1 (showed 27h at step 1, 20h at step 29); don't quote it — quote the step-time trend and the 120-250 s/it playbook band. Loss 0.6483 at step 1 is the deterministic config-check (matches smoke).
  - **POST-TRAINING TARGET (user decision 2026-08-19): quantize to ROCmFPX AND publish to HuggingFace — BOTH the BF16 merge (universally usable) and the ROCmFPX quants (Q4_0_ROCMFP4_FAST, optionally Q6_0_ROCMFPX quality ref).** Pipeline: adapt the merge script → convert_hf_to_gguf.py --outtype bf16 → llama-quantize → smoke/bench → `hf upload`. Qwen3.8 is Qwen3.5-arch, so the fork's `_Qwen35MtpMixin` + MTP head carry-through applies (speculative decode on serve). The merge must preserve the resized FC embeddings (<|tool_call|> tokens) and drop the visual tower. HF auth IS configured (2026-08-19): token saved to F:/hf-cache/token + ~/.cache/huggingface/token, verified via HfApi().whoami() = user **JamieBradfield** (fineGrained "hermes" token, repo.write); details in the huggingface-hub skill's credentials section. **Repo name DECIDED (2026-08-19): `qwen3.8-9b-hermes-function-calling-v1`** (not the earlier `-tooluse` suggestion).
  - **MERGE SCRIPT FOR RESIZED-EMBEDDING FINE-TUNES (2026-08-19, merge_qwen38.py):** when training added tokens via `tokenizer.add_special_tokens` + `resize_token_embeddings` with embeddings FROZEN (default embedding_learning_rate, so the LoRA adapter stores NO embedding tensors — verified: adapter_model.safetensors = 256 LoRA A/B tensors only), the merged BF16 checkpoint must REPLICATE the resize on the live model: call the same add_tool_tokens (EOS-anchor the new rows) after from_pretrained and BEFORE get_peft_model, then emit embed_tokens/lm_head from the LIVE model (not pass-through from the base file — base is original vocab). Exclude them from the pass-through loop (RESIZED_KEYS set) and patch the copied config.json: qwen3_5 nests vocab under `text_config` — set `text_config.vocab_size` to the resized row count or the GGUF converter/loaders see a shape mismatch. **The authoritative resized count is the TRAINING LOG's \"embeddings resized to N\" line — never trust tokenizer_config.json added_tokens_decoder counts (they produced a bogus \"248326\" figure; the real number for this run was 248079: base tokenizer.json model.vocab = 248044 + special tokens materialized at from_pretrained = 248077, +2 tool tokens = 248079, EOS anchor id 248046). Both train and merge logs must agree on N.** qwen3_5 key space is `model.language_model.*` (not `model.*`) and the vision tower prefix is `model.visual.*` (NOT model.vision_tower.* — the gemma4 prefixes do not transfer). The trainer itself attempts a lossy bnb `merge_and_unload()` at the end (crashes with quant_state AttributeError — expected, harmless): the top-level adapter is saved at `model.save_pretrained(OUT)` BEFORE that line, so post-training the top-level dir IS the valid ADAPTER path even when the log ends with a merge traceback.
 - **RAM, NOT just VRAM: a 9B merge accumulates ~18 GB BF16 in the out_sd dict while the 19.3 GB base file is mmap'd — native crash (0xC0000005 access violation in safetensors/torch, `PyMem_GetAllocator` in the stack) on 32 GB RAM. The gemma4 4B merge never hit it; half the footprint.** Fix (merge_qwen38.py): stream output to SHARDED safetensors via a ShardWriter — accumulate ~1.5 GB in a buffer, flush to `model-XXXXX-of-00000.safetensors`, rename to the true total at finish, write `model.safetensors.index.json` (weight_map per key). Peak RAM drops to ~5 GB. Implementation traps: (1) weight_map is only populated at FLUSH time — pass-through membership checks must use a live `keys` set updated in add(), or buffered keys get re-added; (2) run the key-set verification against `sw.keys` BEFORE finish(), not `sw.weight_map`; (3) verify the key set still equals the base file's text-only keys (minus towers) — the shard rename must not change names. **128 LoRA targets IS correct for qwen3_5 hybrid arch** — 8 full-attention layers × 4 projections (q/k/v/o) + 32 layers × 3 MLP (gate/up/down) = 128, NOT 224 (32×7); \"128 merged, 0 without delta\" = complete coverage, don't re-run hunting for more.
  - **POST-MERGE GGUF CONVERSION (2026-08-20, merge_qwen38.py -> convert_hf_to_gguf.py):** (1) REWRITE the merged config.json to text-only BEFORE converting — the merged dir inherits the base's multimodal `Qwen3_5ForConditionalGeneration` config with `vision_config` + `image_token_id`/`video_token_id`/`vision_start_token_id`/`vision_end_token_id`, but the vision tensors are GONE (tower dropped) and the mmproj path chokes on the mismatch. New config: `architectures: ["Qwen3_5ForCausalLM"]` (converter registers both classes to the same Qwen3_5TextModel), `model_type: qwen3_5`, promote the whole `text_config` dict, drop all vision keys. (2) **PROMOTE `mtp_num_hidden_layers` to the TOP LEVEL of config.json** — the merge copies the base config where it nests inside text_config, but the converter's `_Qwen35MtpMixin` reads `self.hparams.get("mtp_num_hidden_layers")` (top-level only) → nested value = block_count never extended = all 15 MTP tensors silently dropped from the GGUF (known gotcha, fork AI_CHANGES.md; bit the 35B qwen35moe class earlier, would bite every qwen3_5-family merge). Verify the merged dir actually has the 15 `mtp.*` tensors (mtp.fc.weight, mtp.layers.0.*, mtp.norm.weight, mtp.pre_fc_norm_embedding.weight, mtp.pre_fc_norm_hidden.weight). (3) Converter ACCEPTS the sharded safetensors output directly (reads model.safetensors.index.json weight_map) — no need to consolidate 12 shards into one file first. Conversion of 18.4 GB writes at ~39 MB/s on F: (~7.5 min). (4) **ShardWriter index.json BUG (fixed 2026-08-20): `total_size` must sum over `set(weight_map.values())` — the naive `sum(getsize(v) for v in weight_map.values())` iterates PER KEY (442 entries) not per FILE (12), reporting 639 GB for an 18.39 GB model. Same fix in the final n_params log line.**
  - **MERGED-MODEL SANITY CHECK (2026-08-20, before firing the converter):** three spot-checks prove the merge before 20+ min of conversion: (1) LoRA delta applied — max abs diff > 0 between base and merged on a target module (layers.0.mlp.down_proj.weight measured 0.0547); (2) pass-through integrity — `torch.equal(base, merged)` on an untrained module (input_layernorm.weight) must be True; (3) embed resize — `torch.equal(e[248077], e[248046])` and `e[248078] == e[248046]` (tool rows anchored from EOS). **TRAP: `safetensors.torch.load_file()` on the 19 GB base file SEGFAULTS (RAM — same 32 GB wall as the merge crash); use `safetensors.safe_open(...)` + `f.get_tensor(key)` per-tensor instead, and look up each key's shard from the index.json weight_map.**
  - **HELD-OUT FC EVAL vs BASE (2026-08-19):** for tool-use fine-tunes, eval = replay each held-out conversation up to its FIRST real tool call, temp-0 generate, score fired / name_match / args_ok / format_exact. **Held-out pool trap: the HF source dataset CANNOT supply held-out rows** — all 1090 examples with valid tool calls were consumed by training; the 803 leftovers all have broken double-encoded JSON that converts to ZERO function_calls (verified: 803/803 have 0 calls after conversion). The genuine held-out pool is real_trajectories.jsonl (112 mined Hermes sessions, 0-overlap with train verified by conversation-hash). Parser must handle FOUR output shapes — see references/heldout-fc-eval.md. Scorer: C:/AI/unsloth-dataset/eval_fc_heldout.py (serves each GGUF on port 9086, writes eval-fc-<tag>.csv; run once per model with same --limit/--seed for a fair A/B). **DISTRIBUTION-MATCH TRAP (bit us 2026-08-20, 0/45 fired): mined Hermes trajectories carry the RAW agent system prompt with NO <tools> XML schema, but 100% of training rows had one — the model was never told a tool exists and answers like a coder. Inject a training-format schema (built from the GT call + 3 fixed distractor tools, byte-identical across both models) before scoring. Even so, real-trajectory trigger rate stays low: the fine-tune learned the FORMAT (fires perfectly on training-distribution probes) but not the TRIGGER generalization to ambiguous real queries — publish BOTH numbers honestly. max_tokens 384 starves the tool call out of reasoning models that open with <think> — use 1024.** **TWO-TIER EVAL + ZERO-OVERLAP DIAGNOSTIC (2026-08-20):** a 0/N held-out score is USUALLY a distribution gap, not a dead fine-tune. Check `set(train tool names) ∩ set(held-out tool names)` first — it was EMPTY here (~2000 synthetic vs 21 real Hermes tools), so the model never saw a held-out tool name at all (format learned, trigger/selection never trained). The decisive tier is a TRAINING-DISTRIBUTION probe — `probe2_fc.py` (samples train_hf.jsonl rows: system already carries <tools> XML, natural-language query, GT = first call; serves each GGUF on 9086, same parser). Measured 45 rows / seed 42: fine-tune 43/45 = 95.6% on all four metrics, all kind='tags' (trained envelope); base 39/45 = 86.7%, kind='json' (Qwen3.5-native bare JSON — the base doesn't know the Hermes envelope). The parse KIND column is the real differentiator — both fire, only the fine-tune speaks the format. Publish BOTH: format fidelity in distribution + 0/45 trigger generalization for BOTH models (a draw = scope, not failure). Probe trap: do NOT synthesize "Please use the {name} function..." queries on held-out rows — naming the tool directly is itself OOD AND the names are unseen (probe_fc.py v1 scored 0/45 for exactly this); training rows are the only clean in-distribution source. Full detail: references/heldout-fc-eval.md. **TIER 2 EXECUTED (2026-08-20): real-Hermes-harness A/B via subagent-qwen38.sh/workloads.py — BOTH models fire valid OpenAI-format calls through the real Hermes sys prompt + 28 real tools at parity (~55-57 tps decode); the FT also emits the correct call on the trained-format workload D (search_files + 3 args) while the base emits unparseable pseudo-bash. The 0.32% LoRA did NOT break native FC. Parse trap: strip ```json code fences before parse_output or a correct fenced call scores fired=false (kind=none). Harness design, results table, pitfalls: references/heldout-fc-eval.md.
 - **V2 REAL-TOOLS DATASET (2026-08-20, the trigger-generalization fix):** v1's
   0/45 trigger failure root cause = ZERO tool-name overlap (~2000 synthetic vs
   21 real Hermes tools) + 100% synthetic training rows. Fix = build train_v2.jsonl
   from REAL traffic: `build_v2.py` (mined real_trajectories.jsonl + hand-authored
   train.jsonl) + `gapfill_v2.py` (synthetic rows for core tools with <2 real
   calls: browser_*, computer_use, cronjob, delegate_task, text_to_speech,
   vision_analyze, skills_list, session_search, lcm_*). Output: 979 rows, 44 real
   tools, all names validated against tools_current.json (109 schemas extracted
   fresh from session request dumps). KEY BUILD DECISIONS: (1) per-example
   `<tools>` XML must be TRIMMED schemas (name + description + param types +
   required only) capped at MAX_TOOLS=6 — full OpenAI schemas (~1KB each) blow
   past MAX_SEQ 4096 at 10+ tools (measured 10K+ tokens); (2) split conversations
   into CALL-UNITS (bounded context window + ONE function_call as label) so the
   chat template's "No user query found in messages" render error never fires
   (template REQUIRES a human turn before any tool_calls message) — preserve the
   most recent human even outside the window; (3) cap huge payloads: OBS_CAP=400
   (terminal output), CALL_CAP=600 (write_file content was 26KB in real rows!),
   MAX_CHARS=13500 hard drop (~3750 tok) so the trainer never truncates the label
   tail at 4096; (4) rename legacy mined tool names to current mcp__* prefixed
   forms (docs_query->mcp__docs_rag__docs_query etc.) or the validator drops the
   row. Real rows are dominated by terminal (2584 calls) — that IS the real
   distribution, do not rebalance. Rendered loss trajectory (8-step smoke):
   2.146 -> 1.366, grad_norm 1.69 -> 0.27, ~275 s/it (same band as v1). Full
   Run: 246 steps — MEASURED 2026-08-22: 41h total at 570-880 s/it (tail
   slowest), NOT the ~17-18h estimate; the earlier "epoch 2 faster — all
   shapes cached" playbook did NOT transfer to real-data runs (see next).
   Train script fork: qwen38_train_v2.py (same proven envelope, DATA=
   train_v2.jsonl, OUT=F:/models/lora/qwen3.8-9b-hf-fc-v2).
   - **ETA PROJECTION LESSON (2026-08-22, two missed calls):** per-step cost is
     driven by SEQUENCE LENGTH, not Triton compile. The grid_desc spew is normal
     on this stack (v1 logged 19,320 lines and still ran 255 s/it); the compile
     tax is a one-time per-shape cost. v2 rows are ~2x v1's length (p90 ~3.4k
     tok, real trajectories + full JSON schemas) → 570-880 s/it vs v1's 255.
     The 'epoch 2 repeats rows = cached shapes = fast' assumption FAILED here:
     the rate ROSE through epoch 2 (long rows back-loaded in the shuffle + RAM
     pressure to 3.4 GB free at the tail). Projection method: never quote tqdm
     ETA or a fast mid-run burst — measure the INSTANT rate over the last 10-15
     steps at several points, budget 2x-2.5x v1's per-step time for real-data
     runs, and expect the epoch-2 tail to be the SLOWEST segment, not the
     fastest.
   - **STATIC SNAPSHOT (user Q 2026-08-22):** training reads train_v2.jsonl
     ONCE at launch — sessions after the mine are NOT in the run (here: mined
     8/20 14:20, launched 15:28 → ~24h+ of newer traffic, including the
     sessions about the model itself, excluded). For v2.1: re-run
     mine_state_db.py + build_v2.py + gapfill_v2.py right before training; the
     weekly remine cron refreshes real_trajectories.jsonl only, it does NOT
     rebuild train_v2.jsonl.
   - **VERIFIED FORMAT CHAIN (2026-08-21 audit):** dataset rows are ShareGPT
    {system,human,gpt,function_call,observation}; trainer maps function_call →
    native tool_calls messages + observation → tool role, then applies the
    model's OWN chat template. The template (embedded in GGUF metadata as
    tokenizer.chat_template) renders tool_calls as the Hermes XML envelope
    `<tool_call><function=NAME><parameter=K>V</parameter></function></tool_call>`
    (think-tag prefix, `<|im_end|>` suffix, "reply in the following format with
    NO suffix" FC preamble, `<tools>` JSON schemas). llama.cpp uses this SAME
    embedded template → training format == harness format (v1's dormant-skill
    problem fixed). Audit tool: scripts/audit_v2.py (skill-local copy; run as
    `python audit_v2.py [path]` — verifies roles, FC JSON validity, target-call/
    schema consistency, dups, lengths; the <tools> extractor takes the LONGEST
    block match because the FC preamble contains a literal "<tools> </tools>"
    mention that would otherwise match empty). Known minor
    warts (none worth a rerun): 417 context-call/schema mismatches (0 on
    target calls; MAX_TOOLS=6 artifact), 46 gap-fill rows end on observation
    not function_call (call+result-then-stop vs call-then-stop), 56 duplicate
    conversation pairs (5.7%, authored↔mined overlap) — fix in v2.1: dedupe +
    end gap-fill at the call.
  - **LENGTH BUG (2026-08-22): 58 rows (5.9%, all REAL mined rows) render
    > 4096 tokens (p95 4152, max 4936) — trainer silently right-truncates at
    MAX_SEQ, cutting the target call mid-argument (tail ends inside
    <parameter=...>, no closing tags; no log warning). Build-time token
    estimate ("p90 = 2406", chars/3.5) was WRONG: real ratio ~2.7 chars/token
    on JSON-heavy content + template overhead → p90 3831. The near-cap tail
    rows are also the 850 s/it steps (attention cost). FIX for next build:
    token-aware bounding — render each row via chat template, keep ≤ ~3800
    tokens (drop or context-trim), make real-tokenizer length audit a build
    gate. Gap-fill rows are short (1.6-2.8k) — NOT the offenders.
  - **PITFALL (2026-08-22): MSYS long `sleep` under hidden/non-console bash
    dies with 0xC000026B dofork errors ("Resource temporarily unavailable")
    — the overnight-wait pattern must use `powershell Start-Sleep -Seconds N`
    (spawns via CreateProcess, no MSYS fork). Also: when killing processes by
    CommandLine filter, the filter text must NOT appear in your own probe
    command (self-match kills your own shell); build the pattern at runtime
    ('ovn_pipe'+'line').
  - **PITFALL (2026-08-20, cost 2h): the smoke run's process NEVER EXITS.**
     qwen38_train_v2.py inherited v1's post-training `merge_and_unload` (lines
     255-260): after "merged saved" the python pair (unsloth-studio shim +
     Python312 child) hangs in teardown holding ~10GB RAM indefinitely. If you
     then launch the full run, the machine drops to ~3GB free and the full run
     stalls inside Triton kernel compile (log fills with repeating
     `grid_desc_*_container_{...}` lines; step counter frozen) — measured
     666 s/it vs 275 s/it alone. FIX: after a smoke run confirms the adapter
     save, KILL the smoke pair immediately
     (`powershell Stop-Process -Id <both pids> -Force` — the trainer-merged dir
     is deliberately unused anyway); the full run then resumes at ~55-120 s/it.
     Detect lingering pair via `Get-CimInstance Win32_Process` filtering
     CommandLine for qwen38_train (write the query to a .ps1 — MSYS mangles
     `$_` inline). RAM check: `Win32_OperatingSystem.FreePhysicalMemory`.
- **HF PUBLISH CHECKLIST (2026-08-20, user correction: "we didn't share the py
  files on the repos"):** a model repo is NOT complete with weights + README.
  Upload ALL producing scripts — train script, dataset converter, merge script,
  eval/probe harnesses — into `scripts/` on the MODEL repo, and make the README's
  Reproducibility section a table linking each script to the number it produced
  (a README that merely NAMES scripts which are not on the repo is the failure
  mode). Procedure: (1) stage README + scripts/ in a clean dir — ship scripts as
  a SET because they import each other (eval_fc_heldout imports
  convert_hf_hermes; probe2 loads eval_fc_heldout); (2) SECRET-SCAN every staged
  file for the HF token before upload (`grep -c "hf_yuw" README.md scripts/*`
  must be all-zero) — the huggingface-hub skill carries the token and must never
  ride along; (3) `hf upload <repo> <stage-dir>` — dir contents map to repo
  root, so README.md + scripts/ land in ONE commit; (4) verify via API siblings
  listing (`/api/models/<repo>` + grep scripts/) after the commit. The GGUF repo
  needs no py (its README documents the convert/quantize commands; those tools
  belong to the llama-rocmfpx fork). Keep each repo a pure repro kit for ITS
  version — v2 scripts go on the v2 repo when it publishes, not the v1 repo.
- **SUCCESSIVE FINE-TUNES: always train from BASE, never stack on the previous
  adapter (2026-08-20, v2):** v2 trains on F:/models/hf/Qwen3.8-9B-Distill (the
  original base), NOT v1's adapter — v1's LoRA encodes fictional tool-name
  associations; stacking would inherit them and muddy attribution. Fresh-from-base
  keeps base→v2 comparable. When the user asks "are we fine-tuning the old one or
  restarting from the base?" the answer is always base — and the smoke/full-run
  step-1 loss match (2.146 both runs) doubles as the config-verified check.
- **SERVING RESOLUTION (2026-08-18): gemma4-hf-fc now serves as ROCMFP4_FAST.** The
  thetom/rotorquant serving path was abandoned: (a) its launcher bat appended `--cache-disk`
  flags the build rejects -> `error: invalid argument: --cache-disk`, exit 0, llama-swap 502
  "upstream command exited prematurely but successfully" — remove unsupported cache flags from
  shared launcher bats; (b) the rotorquant build then failed FLASH_ATTN_EXT at 64K ctx and
  segfaulted (139) with flash off — build-level broken for this model. Pivot per user:
  requant the merged BF16 to Q4_0_ROCMFP4_FAST via llama-rocmfpx (4.02 GB) and serve on
  build-rdna3 with `-ctk q4_0_rocmfp4_fast -ctv q4_0_rocmfp4_fast` — MEASURED 32.7 tps decode /
  131.3 prefill @ 64K ctx (vs 8.79 tps on rotorquant+Q4_K_M; the old 8-9 tps gemma4 verdict
  is STALE post 36-commit sync + hip-drop-ffast-math). Fork-incompatibility facts: rocmfpx
  quant types (101/107) are REJECTED by the thetom loader ("invalid ggml type 101"); thetom's
  turbo3/turbo4 KV names do NOT exist in the rocmfpx fork (its KV speed play = q4_0_rocmfp4_fast);
  llama-gemma4-dist dir is GONE (its config entry was removed). Conversion traps: merged dirs
  carry Gemma4UnifiedForConditionalGeneration + text_config-nested hparams -> overlay dir with
  architectures[0]=Gemma4ForConditionalGeneration + text_config promoted to root + hardlink
  model.safetensors; upstream Gemma4Model.set_vocab needs NO tokenizer chkhsh mapping (writes
  model=gemma4 + USER_DEFINED FC tokens). Full pipeline + numbers: rocmfpx-requant skill.
  llama-swap restart (admin) still pending at session close.
  USER_DEFINED so llama.cpp's chat parser reads them — built for FC fine-tunes. Pipeline
  staged as C:/AI/unsloth-dataset/gguf_hf.sh. Full detail:
  references/post-training-merge-gguf.md.

When editing the script, verify the docstring against the code: the header claims max_steps 60
but no max_steps is set — num_train_epochs=6 ≈ 156 steps.

## Pitfalls

- **Do NOT re-introduce notes/knowledge tasks** — user rejected them explicitly
  (see CRITICAL decision above).
- **Hand-writing JSONL invites escaping bugs** (newlines/tabs inside script content,
  missing close-parens). Build examples as Python dicts via the common.py helpers
  and let `json.dumps` write each line — never hand-concatenate JSON strings.
- **No-arg tools**: the validator must accept `{}` (game_stop, docs_stats,
  browser_snapshot, editor_save_scene). Requiring non-empty args produces false errors.
- **Extend the manifest as you author**: examples quickly use tools beyond the
  initial manifest (node_manage, signal_manage, browser_press, read_lints, cronjob...).
  When the validator flags "unknown tool", ADD the tool to the manifest — it is
  usually a real tool the manifest just didn't cover yet.
- **MSYS path trap applies here too**: scripts run under Windows Python, so every
  path handed to them must be Windows-form (`C:/...`), not `/c/...`.
- **Before blaming a host-side tool for a GPU/VM failure, prove it has a mechanism**:
  Process Lasso and similar can only set CPU priority/affinity on host-visible
  processes — they cannot influence HIP/VRAM allocation, and WSL2 workloads run
  inside the utility VM (host sees only vmmemWSL.exe). Check the tool's rule store
  (reg query HKLM/HKCU\Software\Bitsum — a `Counters` key means monitoring, not
  rules) and lean on failure-determinism: byte-identical OOM numbers across restarts
  are an allocator wall, not environmental throttling.
- **Stale background notifications after context compression**: completion
  notifications for OLD bench runs arrive late and interleave with the active run's —
  the notification's command line is NOT proof of which run just finished. Always
  grep the ACTIVE run's log file (the launch's own `.log` path) for
  STEPS/OOM/BENCH_EXIT rather than acting on the notification identity.
- **Verify the PREVIOUS run's process tree EXITED before launching the next one
  (2026-08-20, v2):** a finished smoke run left its process pair alive — the unsloth
  studio `Scripts/python.exe` shim (CPU=0s, just a uv launcher) + its real Python312
  child (12,000+s CPU) — hung in teardown after printing "merged saved", holding
  ~10+ GB RAM. Result: 3.1 GB free of 32 GB and the full run STALLED at step 10/246
  with 240+ repeating Triton `grid_desc_*` kernel-descriptor lines in the log
  (compile thrash under memory pressure; step counter frozen while tqdm ETA showed
  53h). DIAGNOSIS: `Get-CimInstance Win32_Process -Filter "Name='python.exe'"` and
  filter CommandLine on the script name — expect ONE parent/child PAIR per launch
  (same start time: shim + Python312); a pair still alive AFTER its log says done =
  hung teardown. Check free RAM (`Win32_OperatingSystem.FreePhysicalMemory`) and the
  ACTIVE log's step counter — frozen counter + descriptor spew = stuck, not slow.
  FIX: kill the finished pair (Stop-Process -Force); nothing is lost — the adapter is
  saved BEFORE the post-training merge, and the trainer-merged dir is the lossy path
  never used downstream. Side lesson: smoke vs full loss trajectories legitimately
  DIFFER at the same epoch (warmup length scales with total steps: the 8-step smoke
  peaks lr at step 2; the 246-step run is still warming at step 10) — same config,
  NOT a bug. Only the step-1 loss must match across runs (2.146 for both here).
- **Long training runs must launch DETACHED from the Hermes session — session-scoped
  background processes get REAPED silently when their session closes.** A
  `terminal(background=true)` process is a child of the launching session; when that
  session ends/kills/compacts, the whole tree dies with it — no traceback, no exit log,
  the process just vanishes. MEASURED 2026-08-19: the qwen38 full run
  (proc_a5673b5e290f) died at step 1/274 exactly this way — log stopped mid-write at
  11:40:20 (right after step 1's 6:04), zero errors, trainer python gone from the
  process list, machine never rebooted (gitea/llama-swap services still up). The earlier
  orphan-curl saga was the same mechanism from the other side ("Hermes registry is empty
  (sessions long 'killed')"). FIX: write a launcher .bat (`cd /d C:\AI\unsloth-dataset`,
  `set PYTHONUNBUFFERED=1`, `python.exe qwen38_train.py 0 > qwen38_train_full.log 2>&1`)
  and spawn it with `powershell Start-Process -FilePath <bat> -WindowStyle Hidden` — a
  Windows-detached process has NO session parentage and survives session close. Verify
  ~90 s later: PID present (`Get-CimInstance Win32_Process | ? CommandLine -match
  'qwen38_train'`) + log advancing ("Loading weights: N/760"). ~/.triton/cache (~25 MB)
  survives the kill, so the restart skips most of the compile storm. Preserve the killed
  run's log (`mv *.log *.kill1.log`) before relaunching — it is the autopsy evidence.
  Checkpoints (save_steps=50) are what make a reap survivable; the E4B run had zero and
  a kill burned everything.
- **User may ask to game during a training run** ("can I play a game while we do
  this?"): answer with MEASURED numbers, not theory — the trainer holds 74-103% GPU
  compute duty and ~10.2-11.5 GB of the 12.9 GB VRAM, leaving ~1.5-2.5 GB headroom.
  Light 2D/CPU-bound games are safe; VRAM-heavy modern titles risk a driver TDR
  (TdrDelay=15 exists because this ROCm stack storms) killing the run mid-step.
  Checkpoints bound the loss (~1.5-2 h each); the Steam Deck on the second NIC is the
  zero-risk option (independent GPU). Streaming video (Stremio etc.) is ALSO safe —
  decode runs on the GPU's dedicated VCN engine, separate from the compute cores
  ROCm uses, and training has zero network dependence; only the ~1 GB VRAM headroom
  matters (choppy playback = VRAM pressure, pause the stream). VPN/torrent traffic
  cannot slow training; it only competes on the shared link (see mullvad-vpn skill).
- **App-level "driver timeout" toasts during training are usually cosmetic —
  verify, don't touch the run (2026-08-20, seen twice in one run):** the RX
  7700 XT drives the monitor AND the ROCm compute; at ~100% duty the display
  pipeline starves and apps (browser, Stremio, monitor tools) pop "driver
  timeout" toasts while the training context is untouched. DIAGNOSIS: query
  the System log for real resets — Event 4101 (TDR), Event 14 (display
  reset), Kernel-Power 41, and amd* providers over the last ~3 h (write the
  query to a .ps1 and run via -File; MSYS mangles `$_` inline). All absent +
  training log error-free + loss descending + step counter advancing =
  cosmetic; leave the run alone. Only a REAL TDR (4101 present) resets the
  compute context and can crash training. Prophylactic against genuine TDR
  storms: raise TdrDelay/TdrDdiDelay (HKLM\SYSTEM\CurrentControlSet\Control\
  GraphicsDrivers) — needs a reboot, so apply BETWEEN runs, never mid-run.
- **Authoring scale**: user wants ~100-200 hand-authored examples (they rejected
  template-based generation for diversity). One data file per tool group keeps
  each write manageable.
