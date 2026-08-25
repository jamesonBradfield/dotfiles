---
name: hermes-kanban-swarms
description: "Configure Hermes kanban swarms on small local models."
---

# Hermes kanban swarms on small local models

When to use: setting up or running multi-worker kanban swarms, especially on
small local models (bonsai-8b) served through llama-swap. Covers the config
recipe (profiles, VRAM caps, toolset constriction) and the swarm invocation.

## Core architecture facts (verified 2026-08)

- Kanban = durable SQLite board (`hermes kanban <verb>`; boards per
  workstream). Workers are spawned per-task as fresh `hermes -p <profile>
  chat -q "<goal>"` processes — that fresh-process-per-task model IS the
  "amnesia" pattern: the card is the only context, nothing carries over.
- Dispatcher-spawned workers get `HERMES_KANBAN_TASK` env, which ADDS the
  kanban_* toolset (kanban_show/complete/block/heartbeat/comment/...) — they
  KEEP their normal tools (file, terminal, search). A surgeon can edit files,
  a verifier can run tests. The gate does not strip tools.
- Per-task model pin: `hermes kanban set-model <task> <model> --provider
  <name>` — the dispatcher spawns that worker with `-m/--provider`, overriding
  the profile default. Takes effect on next dispatch.
- Dispatcher lives in the default gateway by default
  (`kanban.dispatch_in_gateway: true`). ONLY ONE dispatcher per board — do not
  also run `hermes kanban daemon` while the gateway is up (they race claims).
- `hermes kanban swarm --worker PROFILE:TITLE[:SKILL,SKILL] (repeatable)
  --verifier PROFILE --synthesizer PROFILE "<goal>"` builds a workers →
  verifier → synthesizer graph. The :SKILL,SKILL suffix pins skills to a
  worker card (ariadne analogue of "profile pins the prompt").
- `hermes kanban decompose/specify` refine triage cards; `dispatch --max N`
  caps spawns per tick; `auto_decompose` (default on) runs the decomposer LLM
  on triage tasks.

## Config recipe — ALL via `hermes config set` (never hand-edit config.yaml)

Pin every LLM path in the swarm to the small model (a stray path pulls the
big model in):

    hermes config set auxiliary.kanban_decomposer.provider custom:llama-swap
    hermes config set auxiliary.kanban_decomposer.model bonsai-8b
    hermes config set delegation.model bonsai-8b          # in-session subagents
    hermes config set delegation.provider custom:llama-swap

VRAM caps (llama-swap spawns one llama-server per request; the parallel
workers phase is bursty by design):

    hermes config set kanban.max_in_progress_per_profile 2
    hermes config set delegation.max_concurrent_children 2
    # keep delegation.max_spawn_depth 1 (flat) — small models degrade on nesting

Worker profiles (one per role; `--no-skills` keeps prompts minimal):

    hermes profile create <name> --no-alias --no-skills
    hermes -p <name> config set model.provider custom:llama-swap
    hermes -p <name> config set model.base_url http://127.0.0.1:9081/v1
    hermes -p <name> config set model.default bonsai-8b
    hermes -p <name> config set model.context_length 65536
    hermes -p <name> config set providers.llama-swap.name "llama-swap direct"
    hermes -p <name> config set providers.llama-swap.base_url http://127.0.0.1:9081/v1
    hermes -p <name> config set providers.llama-swap.api_key local-key
    hermes -p <name> config set providers.llama-swap.discover_models true
    hermes -p <name> config set providers.llama-swap.request_timeout_seconds 300
    hermes -p <name> config set providers.llama-swap.stale_timeout_seconds 300
    # ariadne-style constriction (JSON list value works in config set):
    hermes -p <name> config set agent.disabled_toolsets '["delegation","web","browser","tts","vision","discord"]'

Verified toolset names (must match toolsets.py or they silently no-op):
delegation, web, terminal, file, browser, search, skills, kanban, memory, tts,
vision, discord.

Install a repo skill into a profile (e.g. maps-nav for navigator/surgeon):

    cp -r C:/Users/mcraf/Projects/ariadne/maps-nav \
      C:/Users/mcraf/.config/hermes/profiles/<name>/skills/maps-nav

## Verification

- `hermes profile list` shows the pinned model per profile.
- Smoke test a profile end-to-end:
  `hermes -p <name> chat -q "Reply with exactly: OK"` — cold-start through
  llama-swap can take ~20 s. The reply lives in
  profiles/<name>/sessions/request_dump_*.json (grep for the expected text).
- `hermes -p <name> config get <key>` to confirm writes.
- Config set accepts dotted keys and JSON arrays; `-p <profile>` targets that
  profile's config.yaml.

## Ariadne pattern (surgical-repair HFSM → swarm roles)

Role-specialized narrow cards, amnesia between steps, JSON-only output
contracts. Card contracts live in the card body — config cannot encode them.
See references/ariadne-card-contracts.md for the full state→role mapping and
contract templates.

## Pitfalls

- Fresh profiles have NO MCP servers configured — that's desired for workers.
  The default profile's heavy MCP set (nvim-lsp, docs-rag, godot-mcp-toolkit)
  bloats prompts; don't clone it into workers.
- `hermes config set` unknown keys are saved with a notice (--force skips it);
  typos land silently — verify with config get.
- Worker spawn requires the profile to exist; missing profile = spawn_failed
  on the task (auto-blocks after `kanban.failure_limit`, default 2).
- Bonsai-8b (llama-swap entry "Bonsai 8B Q1_0 @64k (turbo4 KV)"): Q1_0
  1.16 GB, 64k ctx via turbo4 KV, ~117 tps, no draft, temp 0.5. Its
  context_length is genuinely 65536 — the main model's 65536 happens to match.
- Subagent/toolset questions: kanban spawns `hermes -p` processes; they inherit
  the profile's config, not the dispatcher's. Set per-profile, not on default.
