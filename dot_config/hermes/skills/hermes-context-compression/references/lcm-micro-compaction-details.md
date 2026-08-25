# LCM & micro-compaction detail (from 2026-08-09 diagnosis session)

## This machine's config (~/.config/hermes/config.yaml)
```yaml
compression:
  enabled: true
  threshold: 0.75
  target_ratio: 0.2
  protect_last_n: 20
  in_place: true
context:
  engine: lcm
# plugins list includes hermes-lcm
```
- hermes-lcm v0.21.0-rc1 at C:\Users\mcraf\.config\hermes\plugins\hermes-lcm; lcm.db in hermes home.
- No `auxiliary:` section in config.yaml → no auxiliary.compression configured (micro passes would default to the main model).
- lcm_status on a fresh session: context_threshold 0.75, source config_yaml:compression.threshold; fresh_tail_count 32 and leaf_chunk_tokens 20000 (both defaults); proactive_recall disabled; threshold_full_sweep disabled; deepseek-v4-flash context window 1,000,000 tokens → trigger at 750K.

## hermes-lcm README key sections (quoted, v0.21.0-rc1)
- Threshold ownership: "When `context.engine: lcm` is active, `LCM_CONTEXT_THRESHOLD` is the compaction threshold LCM uses. Hermes core `compression.threshold` belongs to the built-in compressor. Hermes core `compression.enabled` is still the global gate that allows compaction, so leave it enabled when using LCM. If startup/status output shows a host-side compression percentage that disagrees with LCM, trust live LCM status."
- Tuning math: `compaction trigger = effective context window * LCM_CONTEXT_THRESHOLD`; env default LCM_CONTEXT_THRESHOLD=0.35; LCM_THRESHOLD_FULL_SWEEP_ENABLED=false (opt-in synchronous bounded sweep at threshold); LCM_FRESH_TAIL_COUNT default 32.
- Ignored/stateless sessions (LCM_IGNORE_SESSION_PATTERNS / LCM_STATELESS_SESSION_PATTERNS): LCM does not ingest them; if they cross the threshold, LCM delegates to Hermes' native ContextCompressor, falling back to a deterministic head/tail trim — never writing the bypassed session to lcm.db.
- The hermes-lcm plugin ships its own skills/ dir; grep the plugin for feature support (e.g. `micro`) before recommending core features under engine:lcm.

## Micro-compaction doc (hermes-docs micro-compaction.md)
- Trade table:
  | | Batch-only (default) | Micro-compaction on |
  |---|---:|---:|
  | Compression stalls | One long stall at the threshold | Spread across turns |
  | Context occupancy | Sawtooths up to the threshold | Stays low and flat |
  | Cache prefix | Intact between compactions | Broken every turn |
- "A micro-compaction pass rewrites already-sent history, which invalidates the prefix from the rewrite point onward."
- Each pass sends the running summary plus one exchange (a few thousand tokens) but runs EVERY TURN; latency dominates the choice of compression model. Uses auxiliary.compression model.
- Exchanges start at the assistant message → user messages are never summarized (verbatim for the whole session).
- Head (system prompt + opening messages) and tail (token-budgeted recent window) stay verbatim; micro-compaction only works in the middle.
- Interoperates with batch compaction (defers it, same summary-marker format); no reclaim-size gate yet — only the frequency dial micro_compact_every_n_turns (1 = every turn, most aggressive).

## llama-swap spawn policy (why local = no cross-turn prompt cache)
- config.yaml header: "${PORT} is auto-assigned by llama-swap. One llama-server per request."
- Observed behavior on this rig: every chat message triggers a fresh HIP init on the GPU → the llama-server process (and its slot KV cache) does not survive between turns → no prompt-prefix reuse → genuinely no prompt caching for local models.
- Consequence for micro-compaction: the cache-break argument is moot locally; the real remaining cost is the per-turn compression inference call on a single GPU (models load ~60-70s; one model at a time via llama-swap). Batch-only pays the summarization cost once at the threshold.
- Caveat: if a llama-server instance ever stays warm between turns (llama-swap idle timeout), llama-server automatically reuses the KV prefix within the slot — that would be free local "prompt caching" that micro-compaction would break. Verify with task manager/GPU activity before assuming no cache.
