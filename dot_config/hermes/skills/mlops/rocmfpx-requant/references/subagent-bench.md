# Subagent-workload benchmarking + local delegation (2026-08-07)

Context: after the raw-speed sweep, the user asked to benchmark local LFM2.5 quants as
`delegate_task` subagent models to cut API cost. The raw tps sweep is NOT the right shape
for that — subagents run under the real Hermes system prompt + tool schemas, emit
JSON tool-calls, and loop (call -> result -> answer).

## Harness (in C:/AI/, adapted from lead-measure.py)

- `subagent-lfm.sh` — bash driver: for each (model, gguf): hardened killservers, spawn
  llama-server on 9086 (`-c 8192 -ngl 99 --flash-attn on -ctk q8_0 -ctv f16 -np 1`), health
  wait, 64-token warmup (JIT + clock ramp), run python workloads, kill. CSV -> subagent-bench.csv.
- `subagent-lfm-workloads.py` — streaming driver. KEY trick: build the payload from the
  REAL Hermes system prompt + REAL tool schemas by scanning `C:\Users\mcraf\.config\hermes\sessions\request_dump_*.json`
  (same as lead-measure.py). Post to `/v1/chat/completions` with `tools=` + `stream:true`;
  capture `timings` from stream chunks, first-token latency, tool_call delta, wall time.

Workloads (one CSV row each):
- A_search: hermes sys + tools, task "search C:/AI for bench-lfm25.sh and report" -> tool_call fired? valid JSON?
- B_ctx4k: same + ~260x filler sentence (~4K tokens) -> decode tps at realistic ctx
- C_tool_loop: 2-turn — inject a tool_result for the A tool_call, ask for the final answer
  (no tools in turn 2 — tests follow-through)

Metrics: prompt_n, prefill_tps, decode_tps (timings.predicted_per_second), pred_n, wall_ms,
first_tok_ms, tool_call (0/1), json_ok (0/1 — heuristic: any balanced {...} that json.loads).

## Wiring delegation to the local backend

- Hermes config keys: `delegation.provider` / `delegation.model` (config.yaml, set via
  `hermes config set`, never hand-edit). Empty provider/model = children inherit the
  parent's model (API). Keys verified via `hermes config get delegation`.
- The local provider ALREADY exists in config.yaml: `providers.llama-swap` ->
  `http://127.0.0.1:9081/v1` (api_key local-key, discover_models: true), and
  `model.default` points at `custom:llama-swap` (a deepseek session is a per-session
  override). So the delegation change is just:
  `hermes config set delegation.provider custom:llama-swap`
  `hermes config set delegation.model <llama-swap-model-id>`
- llama-swap is an NSSM service named `llama-swap` (StartType Automatic). `net start
  llama-swap` FAILS with "System error 5" from a non-elevated shell — the user must run
  it from an admin prompt. Service listens on 9081; the bench's 9086 is independent.

## llama-swap config additions

- Config: `~/.config/llama-swap/config.yaml`, entries use
  `C:/AI/llama-rocmfpx/build-rdna3/bin/llama-swap-launcher.bat --port ${PORT} ...` (the
  launcher sets HIP_PATH/ROCM_PATH + ROCBLAS_TENSILE_LIBPATH). Validate edits with
  `python -c "import yaml; yaml.safe_load(open(r'C:\Users\mcraf\.config\llama-swap\config.yaml'))"`.
- KV finding: the pre-existing `lfm2.5-8b-a1b` entry used `-ctk f16 -ctv f16` (old
  unprefixed FP4 file, 186 tps @64k). The speed-hunt bench showed asymmetric
  `-ctk q8_0 -ctv f16` is ~10% faster (8B FP4F: 203.7 tps) — use q8_0/f16 in new entries.
  head_dim 64 => NO turbo3 for LFM2.5.
- Subagent-tier ids added 2026-08-07: `lfm2.5-fabliq-fp4f`, `lfm2.5-opus-fp4f`,
  `lfm2.5-8b-fp4f` (all Q4_0_ROCMFP4_FAST, q8_0/f16, 65536 ctx).

## Cost framing (as of the session)

Local = ~$0 marginal (power only) at ~150-280 tps decode; API subagents cost per token.
Expectation to validate: local 8B-class handles mechanical leaf tasks (file ops,
structured extraction, short tool chains); keep the API for complex-reasoning
orchestrators. The bench's job is to find the line.
