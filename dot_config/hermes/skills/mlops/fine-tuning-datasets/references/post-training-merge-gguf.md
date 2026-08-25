# Post-training merge + GGUF export (gemma-4-E4B fine-tune, 2026-08-18)

Context: QLoRA run on gemma-4-E4B-it-qat (multimodal: text tower 42x2560 + small
vision/audio towers; ~5.9B params total, ~11.7 GB bf16). Training completed; the
post-training merge crashed. This file is the merge technique + the gemma4 GGUF
conversion recipe found while fixing it.

## What actually happened

1. Training finished: 274/274 in 13h57m (183 s/it average). LoRA + tokenizer +
   checkpoint-274 saved to F:/models/lora/gemma4-e4b-hf-fc BEFORE the merge step.
2. `model.merge_and_unload()` then crashed:
   `AttributeError: 'Parameter' object has no attribute 'quant_state'` at
   peft/tuners/lora/bnb.py:404 (`dequantize_bnb_weight(weight, state=weight.quant_state)`).
3. Exit code 1 from the wrapper bash = the merge failure, NOT lost training.

## Root cause analysis (source-verified)

- Hypothesis "for_inference dequantizes weights" is WRONG: unsloth's
  `FastBaseModel.for_inference` (unsloth/models/llama.py:3812) only sets eval,
  disables gradient checkpointing, restores use_cache. Never touches weight dtypes.
- peft's bnb merge (peft/tuners/lora/bnb.py:375-412) per target module:
  `output = dequantize_bnb_weight(weight, state=weight.quant_state)` then
  `self.get_base_layer().weight = bnb.nn.Params4bit(w_data.to("cpu"), **kwargs).to(...)`
  — it RE-QUANTIZES the merged weight back to 4-bit. Consequences:
  a) crashes when a LoRA target's base weight is a plain Parameter (not Params4bit);
  b) even when it works, the "merged" model is 4-bit, useless for GGUF conversion,
     and the 4-bit round-trip adds quantization error on top of the LoRA delta.
- Fix: bypass peft's merge entirely. Per-module: dequant the 4-bit weight once to
  fp32, add the LoRA delta in fp32, cast to bf16, move to CPU, accumulate a plain
  state dict. Non-target weights (embeddings, lm_head, norms, towers) pass through
  as bf16.

## The working merge (C:/AI/unsloth-dataset/merge_hf.py)

Key pieces:
- Load exactly like training: `FastLanguageModel.from_pretrained(BASE, max_seq_length=8192,
  load_in_4bit=True)` — do NOT call for_inference before merging.
- `get_peft_model` MUST mirror the training call byte-for-byte: r=16, lora_alpha=16,
  lora_dropout=0, bias="none", target_modules=["q_proj","k_proj","v_proj","o_proj",
  "gate_proj","up_proj","down_proj"], use_gradient_checkpointing="unsloth",
  random_state=42, use_rslora=False, loftq_config=None.
  PITFALL: `target_modules=["all_linear_layers"]` raises RuntimeError
  "Unsloth: No layers to finetune" on this multimodal model (unsloth's vision.py
  get_peft_model path fails to resolve the keyword) — cost a full ~4 min model reload.
- `model.load_adapter(ADAPTER, "hf-fc")` — the adapter NAME is a REQUIRED positional
  argument in peft 0.18.1 (peft_model.py:1290: `load_adapter(model_id, adapter_name, ...)`);
  bare `load_adapter(ADAPTER)` raises `TypeError: ... missing 1 required positional argument:
  'adapter_name'`. Pass any distinct name ("hf-fc" used here) — NEVER "default":
  get_peft_model pre-creates a random "default" adapter, so selecting "the one != default"
  from active_adapters finds nothing. Use the chosen name in get_delta_weight() in the loop.
- Benign load warnings: "Skipping model.language_model.layers.{36..41}.self_attn.k_proj/
  v_proj: no quant_state found" — unsloth's VLM dynamic-quantization skip-list patch
  (unsloth/models/_utils.py:4541-4549, issue #4208: "model.language_model.layers.*" vs
  "language_model.model.layers.*" prefix mismatch) leaves those modules in 16-bit. Not an
  error — the merge's plain-weight branch (`w.detach()`) handles them.
- Per-module merge loop over `model.named_modules()`: modules with lora_A/lora_B are
  targets. `base_w = bnb.functional.dequantize_4bit(w.data, quant_state=w.quant_state)`
  for Params4bit, else `w.detach()`. `delta = module.get_delta_weight(ADAPTER_NAME)`.
  `out_sd[name[len("base_model.model."):] + ".weight"] = (base_w.float() + delta.float()).to(torch.bfloat16).cpu()`.
  Modules where get_delta_weight raises (tower projections the adapter doesn't cover)
  are skipped — the loaded adapter only covers text projections.
- **KEY-SPACE MISMATCH (bit us — the #1 corruption bug)**: `named_modules()` paths carry
  the peft `base_model.model.` prefix (`base_model.model.model.language_model.layers.0.mlp.down_proj`)
  while `state_dict()` keys do NOT (`model.language_model.layers.0.mlp.down_proj.weight`).
  Writing loop keys verbatim and stripping only in pass-through produced a file with
  BOTH forms: 2556 keys vs the base file's 2076 (294 prefixed target dupes + 186 bnb
  metadata tensors). First conversion died on `ValueError: Can not map tensor
  'base_model.model.model.language_model.layers.0.mlp.down_proj.weight'`. Strip the
  prefix in the LOOP too, and assert before saving:
  `expected = {k for k in base_keys if not k.startswith(TOWER_PREFIXES)}`; abort with a
  diff listing on any missing/extra. Base key census (evidence): 2076 = 850
  model.language_model.* + 751 model.audio_tower.* + 658 model.vision_tower.* +
  lm_head.weight + model.embed_audio + model.embed_vision.
- **bnb metadata leak**: state_dict() also emits Params4bit metadata tensors
  (`input_max`, `input_min`, `quant_state`) — filter them out of pass-through or they
  land in the merged file as junk tensors the converter cannot map. CAUGHT BY THE
  ASSERT (run 4): suffixes are broader than the obvious three — also `absmax`,
  `nested_absmax`, `nested_quant_map`, `quant_map`, `quant_state.bitsandbytes__nf4`
  (e.g. `per_layer_input_gate.weight.absmax`). Rather than enumerating suffixes,
  the final design reads pass-through weights from the BASE FILE (next bullet) and
  no metadata can leak at all.
- **Pass-through redesign (final, supersedes state_dict iteration)**: read non-target
  weights DIRECTLY from the base bf16 safetensors file
  (`safetensors.safe_open(BASE/model.safetensors)` -> `f.get_tensor(k).to(torch.bfloat16)`),
  iterating `f.keys()`, skipping tower prefixes and keys already in out_sd (targets).
  Wins: (a) original precision — a 4-bit->fp32->bf16 round-trip on UNTRAINED layers
  (per_layer_input_gate, gates, norms) would add quantization error that peft's
  Params4bit dequant cannot recover; (b) no bnb metadata in the file by construction;
  (c) the base key list doubles as the assertion ground truth; (d) resolves the
  lm_head-tie question for free — the base file has NO lm_head.weight (tied to
  embed_tokens), so the merged file doesn't either, and the GGUF converter materializes
  output.weight from the tied embedding. Assertion that caught everything:
  `expected = {k for k in base_keys if not k.startswith(TOWER_PREFIXES)}`; abort with a
  diff listing on missing/extra. Failure evidence: run 4 = 36 extras (lm_head.weight +
  per_layer_input_gate/input_projection metadata); run 5 = 36 extras, all
  `layers.{24..41}.self_attn.k_proj/v_proj.weight` (KV-shared, next section).
- **gemma4 KV-shared layers (the last key-space discovery)**: base checkpoint stores
  k_proj/v_proj ONLY for layers 0-23 (48 text tensors; `num_kv_shared_layers: 18`).
  Sharing is at the CACHE level, not weights: modeling_gemma4.py:1148-1160 computes
  `kv_shared_layer_index` = last non-shared layer of the same type; forward at :1199
  does `key_states, value_states = past_key_values.shared_layers[self.kv_shared_layer_index]`
  — shared layers NEVER call their own k_proj/v_proj (store_full_length_kv=False).
  Consequently the HF checkpoint omits those 36 tensors entirely, and LoRA deltas on
  them were zero-gradient during training (projection never invoked; lora_B stayed
  zero-init). FIX: the merge loop skips any target key not in the base key set
  (`if key not in BASE_KEY_SET: shared_skipped += 1; continue`) — 36 dropped, the
  assertion then passes 0/0. The GGUF runtime handles sharing the same way
  (gemma4.cpp reads the anchor's k/v for shared layers), so the file is complete.
  Skip is correct — do NOT synthesize base+delta copies for the missing layers.
- **Drop the towers from the FILE, not just the config**: the converter's
  `filter_tensors` passes unknown names THROUGH and `map_tensor_name` RAISES
  (`ValueError: Can not map tensor`) on anything unmapped (conversion/base.py:606-611,
  called from prepare_tensors:881) — leaving audio/vision tower tensors in
  model.safetensors kills the conversion. For a text-only GGUF, the merge must skip
  `model.audio_tower.*`, `model.vision_tower.*`, `model.embed_audio`,
  `model.embed_vision` tensors (the base bf16 checkpoint still holds the towers, so no
  information is lost).
- Pass-through (FINAL DESIGN — see "Pass-through redesign" above): iterate the BASE
  file's safetensors keys, copy non-tower tensors straight through as bf16. Do NOT
  iterate the peft model's state_dict — that path needed lora/base_layer/metadata
  filters and lost precision on untrained Params4bit layers.
- Save: `safetensors.torch.save_file(out_sd, OUT/model.safetensors)` + copy
  config.json/generation_config.json/processor_config.json + tokenizer.save_pretrained.
- VRAM: per-module streaming keeps peak at ~4-bit model size + one module's fp32
  buffers — critical for ~12 GB bf16 output on 12.9 GB VRAM.
- Status note (corrected to the REAL run log): six merge runs by session end —
  crash 1 = `target_modules=["all_linear_layers"]` keyword (RuntimeError), crash 2 =
  `load_adapter` missing adapter_name (TypeError), run 3 = SUCCEEDED but corrupt
  dual-key-space file (2556 keys vs base 2076: 294 prefixed target dupes + 186 bnb
  metadata), run 4 = verifier abort: lm_head.weight + per_layer gate/projection
  metadata extras, run 5 = verifier abort: 36 KV-shared k/v extras, run 6 (in flight
  at session end) = KV-shared skip + base-file pass-through, expected ~2040 tensors
  (~15.2 GB bf16 text-only). Timing: ~310 s total per run — the "slow" loading phase
  (1.25-6 it/s) is HDD random reads of 2076 tensors, then the merge itself is
  seconds. Lesson: the key-set verifier is the whole game — every crash after run 3
  was a verifier catch, and each was a distinct real phenomenon, not a flake.

## gemma4 GGUF conversion — the ONLY local converter is the turboquant fork

Surveyed: upstream llama.cpp master convert_hf_to_gguf.py (no gemma4), local
llama-rocmfpx / llama-cpp-turboquant converters (no gemma4). The
C:/AI/llama-turboquant-thetom fork (rotorquant HIP build — serves gemma4-v2 today)
is the exception:

- conversion/gemma.py: `Gemma4Model(Gemma3Model)` (arch GEMMA4), registered via
  `@ModelBase.register`: "Gemma4UnifiedForConditionalGeneration" ->
  Gemma4UnifiedModel (text-only), "Gemma4ForConditionalGeneration" ->
  Gemma4VisionAudioModel (multimodal mmproj), "Gemma4AssistantForCausalLM" /
  "Gemma4UnifiedAssistantForCausalLM" -> Gemma4AssistantModel (MTP head,
  arch GEMMA4_ASSISTANT).
- Runtime: src/llama-arch.cpp has LLM_ARCH_GEMMA4 ("gemma4") +
  LLM_ARCH_GEMMA4_ASSISTANT ("gemma4-assistant"); src/models/gemma4.cpp +
  gemma4-assistant.cpp implement them. The base MTP GGUF on F: is
  arch=gemma4-assistant (read from the GGUF header).
- Text-only recipe (staged as C:/AI/unsloth-dataset/gguf_hf.sh):
  1. Patch merged config.json: `architectures = ["Gemma4UnifiedForConditionalGeneration"]`
     at top level AND inside text_config (get_model_architecture prefers
     text_config.architectures[0] for ModelType.TEXT; conversion/base.py:1111-1113
     promotes text_config to root hparams, so all gemma4 hparams resolve).
     SEQUENCING: any merge rerun re-copies config.json from BASE and overwrites this
     patch — patch AFTER the final merge run.
  2. `python convert_hf_to_gguf.py <merged> --outfile ...q8_0.gguf --outtype q8_0`
     (converter outtypes: f32/f16/bf16/q8_0/tq1_0/tq2_0 — NO K-quants). The dir's
     model.safetensors must be TEXT-ONLY already (see tower-drop note above) or the
     converter dies on the first unmapped tower tensor.
  3. `build-hip/bin/llama-quantize.exe q8_0.gguf out.gguf Q4_K_M`
     (build-hip-rotorquant has NO llama-quantize.exe; any build's quantize tool
     writes valid GGUFs — quant is arch-independent).
- The converter's Gemma4Model.set_vocab marks <|tool_call|>, <|tool_response|>,
  <|channel|> etc. as USER_DEFINED token types so llama.cpp's chat parser renders
  them — this is the FC-friendly path for this fine-tune.
- Also handles MoE (num_experts/top_k_experts in text_config), KV-shared layers,
  per-layer embeddings, SWA/global head dims, gemma4 rope.
- VERIFY (not yet executed at session end): load the Q4_K_M on the rotorquant
  build's llama-server (--model <gguf> --ctx-size 2048 --n-gpu-layers 99), prompt
  with a tool-call request, check <|tool_call|> tokens render. Then add a
  llama-swap entry mirroring the gemma4-v2 block (rotorquant launcher).

## Tools of the trade

- GGUF header arch check (python, Windows-form paths!):
  read magic b'GGUF', u32 version, u64 n_tensors, u64 n_kv, then scan kv pairs
  (key string: u64 len + bytes; value type u32; skip per type) until
  key == "general.architecture".
- MSYS path trap: Windows python rejects /f/... paths (os error 3) — always pass
  F:/... form to converter/script file args.
