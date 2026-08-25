---
name: hermes-context-compression
description: Diagnose or tune Hermes context compression and hermes-lcm.
---

# Hermes Context Compression & LCM Engine

How to diagnose, configure, and tune Hermes context compression on this machine, including the hermes-lcm plugin engine. The bundled hermes-agent skill covers general config; this one is the compression/LCM subsystem.

## When to use
- "Do we have compression / LCM set up?" — verify state, don't guess.
- "Should I enable X?" (micro-compaction, lower threshold, full sweep).
- "Why hasn't anything been compacted?" / "Why is the context so big?"
- Choosing compression behavior for API vs local models.

## Diagnose (in this order)
1. `lcm_status` — runtime truth:
   - context_threshold + context_threshold_source (config_yaml vs default)
   - compression_count / threshold_full_sweep status (has it ever fired?)
   - config_sources: which knobs are explicitly set vs default
   - runtime_identity: engine (lcm), plugin version, lcm.db path
2. Read config.yaml: `compression:` block, `context.engine:`, plugins list.
3. For semantics questions, docs_query hermes-docs (docs-rag MCP). Docs say how it works; lcm_status says what's actually active.

## Architecture facts (verified against hermes-lcm 0.21.0-rc1)
- Core `compression:` knobs: enabled (global gate), threshold (fraction of context window), target_ratio, protect_last_n, in_place.
- With `context.engine: lcm`, the LCM plugin owns compaction; lcm_status reports the threshold source as config_yaml:compression.threshold. Keep compression.enabled: true as the gate.
- Core `micro_compact` (micro-compaction) is NOT implemented in hermes-lcm. Grep the plugin dir before recommending it. Under engine:lcm it's a no-op at best, a conflicting second path at worst. Tune LCM knobs instead.

## Micro-compaction — the real trade (core feature, off by default)
- Batch-only (default): one pass at threshold — one long stall, sawtooth context occupancy, prompt-cache prefix intact between passes.
- Micro: small pass every N turns (micro_compact_every_n_turns) — stalls spread out, occupancy low/flat, but: (1) rewrites already-sent history → breaks the provider's prompt-cache prefix every pass; (2) runs the auxiliary.compression model EVERY TURN — a latency tax.
- Protections: user messages never compacted (passes start at the assistant message); head (system prompt + opening) and tail (token-budgeted recent window) stay verbatim.
- It defers batch compaction, doesn't replace it.

## Decision framework
- API model WITH prompt caching (deepseek etc.): cache-break cost is real — only enable micro if long sessions actually approach the threshold.
- Local models: llama-server only reuses KV across turns while the process stays warm. This rig: llama-swap spawns one server per request (fresh HIP init per chat message) → no cross-turn cache → the cache-break argument is moot. BUT the per-turn compression inference call still taxes the single GPU (batch pays once; micro pays every turn). For local: prefer lowering the LCM threshold over micro_compact.
- Big windows: 1M ctx × 0.75 = 750K trigger — compression rarely fires in normal sessions. That's correct behavior, not a bug.

## Tuning levers
- trigger = effective context window × threshold (LCM_CONTEXT_THRESHOLD or compression.threshold).
- Small-ctx local models (32-131K): lower threshold to ~0.5 so long sessions actually compact.
- LCM_THRESHOLD_FULL_SWEEP_ENABLED=true: one synchronous bounded sweep at threshold.
- LCM_FRESH_TAIL_COUNT (default 32): verbatim recent-history window.
- leaf_chunk_tokens (default 20000): LCM leaf chunk size (incremental condensation).
- auxiliary.compression: not configured on this machine → passes would use the main model; point it at a small fast model (e.g. phi-mini-moe) if enabling per-turn summarization.

## Pitfalls
- Trust lcm_status over host-side percentage displays when they disagree.
- Don't recommend micro_compact under engine:lcm without checking plugin support first.
- "compression_count: 0" is often correct (huge window), not a failure.

## References
- references/lcm-micro-compaction-details.md — exact config values, hermes-lcm README key sections, micro-compaction trade table, llama-swap spawn policy.
