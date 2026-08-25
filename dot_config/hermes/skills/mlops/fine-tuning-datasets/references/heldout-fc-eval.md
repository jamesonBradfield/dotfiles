# Held-out function-calling eval vs base (2026-08-19)

Scorer: `C:/AI/unsloth-dataset/eval_fc_heldout.py`
Cache: `C:/AI/unsloth-dataset/held_out.jsonl` (45 sampled rows, seed 42)
CSV per model: `eval-fc-<tag>.csv` (id, category, gt_name, fired, name_match,
args_ok, format_exact, kind, pred_name)

## When to use

Any tool-use fine-tune (LoRA on a local base) needs a "did it actually learn
to call tools" check vs the base. General knowledge benchmarks (MMLU/GSM8K)
measure the wrong axis — the fine-tune changed exactly one thing: tool-call
emission on the FC format. Measure that.

Tier recommendation given to the user (accepted):
1. held-out FC eval (this file) — measures exactly what was trained
2. subagent-lfm.sh workloads (A_search, C_tool_loop; real Hermes sys prompt +
   real tool schemas) — production-realism smoke, ~30-45 min
3. BFCL/NexusFunk — SKIP for a 9B on 1,090 examples; weak absolute scores,
   many hours of serving. Put Tier 1/2 numbers on the model card instead.
Regression sanity (GSM8K subset) only if Tier 1/2 look weird — 0.32% LoRA
makes catastrophic loss unlikely.

## Held-out pool trap (IMPORTANT)

You cannot carve held-out rows from the HF source dataset
(`hf_hermes_fc.json`). All 1893 source examples convert; 1090 have at least
one VALID tool call and ALL of those were consumed by training. The 803
leftovers each have broken double-encoded JSON calls (the ~27% that
`is_valid_call()` drops) — verified 803/803 convert to ZERO function_calls.
Hash-verify instead of assuming:

```python
train = set(conv_hash(json.loads(l)["conversations"]) for l in open("train_hf.jsonl"))
src_hashes = [conv_hash(convert_example(ex)["conversations"]) for ex in src_rows]
# 1090 in train, 803 not, 0 duplicates — and the 803 have no calls left
```

The genuine held-out pool is `real_trajectories.jsonl` (112 mined Hermes
agent sessions, 0-overlap with train_hf.jsonl verified by conversation hash).
It is ALSO the more honest distribution: the user's real usage, out-of-domain
content, in-format. 45 human->tool-call turns survived the eval-ability
filter (>=1 human turn before the first function_call).

## Eval design

For each held-out conversation:
1. Find the FIRST `function_call` message. Everything before it (system +
   human + any assistant ack text) is the prompt; the call itself is the
   prediction target. Real trajectories often have a short assistant ack
   between the human query and the tool call — do NOT require the call to be
   the immediate next message after `human`.
2. Send as chat messages (NOT pre-rendered text) to llama-server
   `/v1/chat/completions`, temperature 0, max_tokens 1024 (a reasoning model
   that opens with `<think>` blocks eats 384 before reaching the call — the
   original 384 cap starved the tool call out; 1024 is safe for both sides of
   an A/B). The server's chat template renders; the model must emit the tool
   call itself.
3. Score:
   - `fired`         — output contains a parseable tool call (any kind)
   - `name_match`    — extracted function name == ground truth name
   - `args_ok`       — name matches AND all schema-required params present
     (schema from the system prompt's <tools> XML via `schema_required()`)
   - `format_exact`  — output is ONLY the tool_call envelope (no prose
     outside it; a `<think>` block is stripped first and does not disqualify)

## Distribution-match trap: the held-out prompts MUST carry a <tools> schema (2026-08-20)

The eval as first built scored **0/45 fired on the fine-tune — and it was
the eval's fault, not the model's.** All 1090 training rows (100%) had the
"<tools> XML schema" system prompt (the hf_hermes_fc format: "You are a
function calling AI model. You are provided with function signatures within
<tools> </tools> XML tags..."). The mined Hermes trajectories carry the RAW
agent system prompt ("You are Mickaël's coding agent... Use your available
tools...") with NO schema — Hermes injects tool definitions at request time,
they are not stored in the conversation. Asked to call a tool it was never
told exists, the model answers like a coder (writes the code, returns prose).
`schema_required()` found nothing, everything scored none.

Fix (`build_tools_xml()` in eval_fc_heldout.py): inject a training-format
schema when the system prompt lacks `<tools>`:
- Deterministic from the GROUND-TRUTH call: target tool schema = GT name +
  one `type: string` property per GT argument key, all required.
- Plus 3 FIXED distractor tools (search_files, read_file, send_message) so
  name_match is a real selection test, not a single-option tautology.
- Same injected XML for both models → A/B stays byte-identical on prompts.
- Append to the existing system message (keeps the trajectory's real context
  like working dir) or insert a fresh FC-preamble system message if none.

Result after injection: still ~0/45 fired on real trajectories. Probe with a
TRAINING-distribution prompt (training system + tools XML + an explicit
tool-able query like "check my front door camera"): the fine-tune fires a
PERFECT `<tool_call><function=...>` envelope immediately. Conclusion — this
is the honest finding, not a bug:
- The fine-tune learned the FORMAT (envelope, params, tags) exactly.
- It did NOT learn the TRIGGER generalization: real agent traffic has
  ambiguous queries ("does Godot compile faster with more threads?") where
  deciding to search-first is a capability a 0.32%-LoRA-on-1090-examples 9B
  does not transfer from synthetic dialogs whose tool call is the obvious
  next step. It answers directly instead.
- Publish both numbers: format fidelity (training-distribution probes, high)
  and real-trajectory trigger rate (low). Be honest that the held-out eval
  measures format+trigger, and the trigger half is the weak half.

## Parser: FOUR output shapes (all seen in the wild)

The Qwen3.5 chat template renders native tool_calls as TAG blocks — NOT the
`{"name":...}` JSON the system prompt describes. The fine-tune emits what the
template rendered during training, so the parser must handle:

1. Tag envelope (trained format):
   `<tool_call>\n<function=terminal>\n<parameter=command>\nls /\n</parameter>\n</function>\n</tool_call>`
2. Think-then-tags: `<think>\n...\n</think>\n<tool_call>...` (strip think)
3. Bare JSON fallback (model ignored the envelope): `{"name":..., "arguments": {...}}`
4. Prose (no tool call at all) — `fired=false`

Regexes: `TOOL_CALL_BLOCK = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.S)`,
`FUNC_TAG = re.compile(r"<function=([^>]+)>")`,
`PARAM_TAG = re.compile(r"<parameter=([^>]+)>\s*(.*?)\s*</parameter>", re.S)`,
`THINK_BLOCK = re.compile(r"<think>\s*.*?\s*</think>", re.S)`.
format_exact via `re.fullmatch(r"\s*<tool_call>.*?</tool_call>\s*", stripped, re.S)`
— NOT string replace (fragile).

## Serve pattern (reused from subagent-lfm.sh)

- Port 9086 (never 9081 — llama-swap NSSM service). killservers() kills
  stray llama-server + port owners first.
- ROCm env: HIP_PATH/ROCM_PATH=`C:/Program Files/AMD/ROCm/7.1` on PATH.
- Launch: `build-rdna3/bin/llama-server.exe -m <gguf> -c 32768 -ngl 99
  --flash-attn on -ctk q8_0 -ctv f16 --port 9086 --host 127.0.0.1 -np 1`.
- Warmup poll: tiny /completion until HTTP 200 (the fork's /health reports
  ok before the model finishes loading — a 503 "Loading model" trap), then a
  64-token chat warmup (JIT + GPU clock ramp).

## Fair A/B rules

- Same quant type both sides (Q4_0_ROCMFP4_FAST for both base and fine-tune),
  same flags, temp 0 — quant is not the variable, weights are.
- Same `--limit` and `--seed` for both tags (default 150 / 42; 45 used here
  because the pool was small).
- Expect the base to still fire tool calls (Qwen3.8 base has native FC) —
  the interesting deltas are name_match / args_ok / format_exact, not fired.

## Verified state (2026-08-19)

- 45/45 rows have parseable ground truth; parser unit-tested on all four
  shapes (tags, think+tags, bare JSON, prose) with correct name/args/exact.
- Base Qwen3.8-9B-Distill has NO GGUF yet — must be converted + quantized
  through the same pipeline as the fine-tune before the A/B can run.

## Zero tool-name overlap: the decisive 0/N diagnostic (2026-08-20)

Before concluding a fine-tune failed, check tool-name overlap:

```python
train_tools = set(call["name"] for ... in train_hf.jsonl function_calls)
held_tools  = set(call["name"] for ... in held_out.jsonl function_calls)
print(sorted(train_tools & held_tools))   # EMPTY here
```

Measured: ~2000 synthetic training tool names (get_camera_live_feed,
set_thermostat_schedule, analyze_*) vs 21 real Hermes tools (terminal,
search_files, patch, skill_manage, ...) — intersection EMPTY. The model
literally never saw a held-out tool name during training: it learned the
FORMAT, and trigger/selection for unseen names is a different capability
that 1,090 synthetic examples don't transfer. This reframes a scary 0/45
as expected scope, not failure — but you still owe the user a number for
"did it learn the format at all", which is the second tier:

## Tier 1b: training-distribution probe (probe2_fc.py) — THE decisive test

`C:/AI/unsloth-dataset/probe2_fc.py` (reusable; samples train_hf.jsonl with
a fresh seed, so both models see byte-identical prompts): system prompt
already carries the <tools> XML (no injection needed), natural-language
user query, GT = first function_call; serves each GGUF on 9086 and scores
with the same parser. Results (45 rows, seed 42, both quants
Q4_0_ROCMFP4_FAST):

```
             fired  name_match  args_ok  format_exact   kind distribution
fine-tune    43/45  43/45       43/45    43/45          43 tags, 2 none
base         39/45  39/45       39/45    39/45          39 json, 6 none
```

- The KIND column is the real differentiator: the fine-tune emits the
  trained `<tool_call><function=...>` envelope (tags); the base emits
  Qwen3.5-native bare JSON (kind=json) — both "fired", only one speaks
  Hermes' format. Report kind, not just the four booleans.
- Fine-tune beats base by ~9 points on the same prompts: format fidelity
  is real and publishable (95.6% vs 86.7%).
- Honest framing for the model card: format fidelity + envelope compliance
  IN distribution (95.6%); trigger generalization to real agent traffic
  0/45 BOTH models — a draw, publish as scope, not failure.

**Probe-design trap (probe_fc.py v1 scored 0/45):** do NOT synthesize the
user query as "Please use the {name} function with these parameters" on
held-out rows — naming the tool directly is itself out-of-distribution
(training queries are natural-language tasks, never tool names) AND the
held-out tool names are unseen. Training rows are the ONLY clean
in-distribution source for the format-fidelity tier. probe_fc.py (v1) is
superseded; use probe2_fc.py.

## Run results (2026-08-20): the A/B DID run, and the design changed

- Fine-tune quant Q4_0_ROCMFP4_FAST scored 0/45 BEFORE the schema-injection
  fix (see Distribution-match trap above) — the eval was broken, not the
  model. After injection it still fires rarely on real trajectories; the
  training-distribution probe fires perfectly. Numbers to publish: format
  fidelity high, real-trajectory trigger rate low — both honest.
- Both quants now exist: fine-tune + base Qwen3.8-9B-Distill text-only
  `Q4_0_ROCMFP4_FAST` (base needed the same text-only config treatment +
  hardlink model.safetensors staging, see post-training-merge-gguf.md).
- `llama-cli.exe -p <prompt> -n 64` one-shot on this build drops into the
  interactive REPL (`> ` prompts, never exits, output pollutes the log with
  progress-bar spam) — use llama-server + the harness's /v1/chat/completions
  path for any one-shot probing instead of llama-cli.
- Base-into-probe manual test tip: the harness hits
  `/v1/chat/completions` (OpenAI shape, returns
  `choices[0].message.content`); a raw probe against `/completion` gets
  HTTP 400 — always use the harness's chat() path, never hand-roll the
  endpoint.

## Tier 2 EXECUTED: real-Hermes-harness A/B (2026-08-20)

Production-realism tier: serve each quant on 9086, hit it with the REAL
Hermes system prompt + REAL tool schemas (from
`C:/Users/mcraf/.config/hermes/sessions/request_dump_*.json` — 28 tools).
Harness: `C:/AI/subagent-qwen38.sh` + `C:/AI/subagent-qwen38-workloads.py`
(fork of subagent-lfm.sh). Workloads:

- A_search: hermes sys + OpenAI `tools` param + "search C:/AI for
  bench-lfm25.sh" task (17K prompt tokens)
- B_ctx4k: A + 4K filler
- C_tool_loop: A fired → inject tool_result → answer
- D_xml_hermes: FC preamble + REAL Hermes tools rendered as `<tools>` XML
  (the TRAINED format) + same task — does the fine-tune speak its own
  envelope with real tool names?
- E_xml_loop: D + injected `<tool_call>`/`<tool_response>` pair → answer

Results (both quants Q4_0_ROCMFP4_FAST, temp 0):

```
workload     finetune                             base
A_search     17,160 ctx, fired ✓ json ✓            same ✓ (byte-identical)
             prefill 1427.7 tps, decode 57.5 tps   prefill 1434.8, decode 55.8
B_ctx4k      fired ✓ json ✓, decode 54.9 tps       fired ✓ json ✓, 55.6 tps
C_tool_loop  prose answer (no 2nd call)            identical
D_xml_hermes search_files JSON (fenced)            pseudo-bash, unparseable
E_xml_loop  correct answer from injected result    identical
```

KEY RESULT: the 0.32% LoRA did NOT break native Qwen3.5 FC — both models
fire valid OpenAI-format tool calls through the REAL Hermes request path
(A/B), at parity speed (FT actually ~3% faster decode on A). The FT
additionally emitted the CORRECT call on D: `{"name":"search_files",
"arguments":{"pattern":"bench-lfm25.sh","path":"C:/AI","target":"files"}}`
— right tool, all 3 args — while base emitted unparseable pseudo-bash
`search_files(pattern=..., path=...)`. FT beats base on BOTH formats it
was tested in; the 0/45 trigger result (Tier 1a) stays the honest scope
limit: format + production-path calling work, trigger generalization on
ambiguous real queries does not.

### Markdown-fence parse trap (false 0s)

On D, the FT wrapped its call in a ```json code fence:
` ```json\n{"name": "search_files", ...}\n``` ` — and parse_output's bare-JSON
fallback (`json.loads(stripped)`) FAILS on fenced text, scoring fired=false.
The fence-stripped re-score (`re.sub(r"```(?:json|bash)?\s*|\s*```", "", raw)`
then parse) flips it to name=search_files, args correct, kind=json-bare.
RULE: when parse_output returns kind=none but the raw output contains a
JSON-ish call, strip code fences and re-score before declaring a miss.

### Harness pitfalls

- bash→python path handoff: the .sh computes CSV/DETAIL and passes them as
  argv to the Python driver — MSYS-form `/c/AI/...` makes Windows Python
  raise FileNotFoundError. Define the CSV/DETAIL vars as `C:/AI/...` in the
  .sh (bash handles Windows-form paths fine; the DRIVER is what rejects
  MSYS form).
- Workload C's tool role: use the Qwen3.5 template's rendered pair
  (assistant `<tool_call>` + `<tool_response>` as separate assistant msgs)
  for the FT — OpenAI `role:"tool"` is the base's native path.
- The D-workload kind is NOT comparable to A/B: A/B's tool_call/json_ok
  come from the OpenAI `tools` param path, D/E from raw content parsing.
  Keep them as separate rows (they already are: D/E have distinct wl tags).

