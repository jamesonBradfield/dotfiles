---
name: ast-surgical-code-repair
description: Use when running local AST-surgical code-repair agents.
category: software-development
---

# AST-surgical code repair (context-frugal local agents)

Class of task: driving a code-repair agent that edits exact AST byte-ranges instead of rewriting
files, on a local model with a bounded context budget. On this box the instance is the user's own
**Ariadne** (tree-sitter + HFSM). Reach for the cloud CLI skills (claude-code / codex / opencode)
when the job needs broad world knowledge or a huge context; reach for this when the point is to
repair code locally, cheaply, with a small model.

## Why this shape matters on this rig

Context here is wall-clock, not just cost. Measured prefill: MI25 ~171 t/s (gfx900 has no matrix
cores) vs 7700XT ~1624 t/s. A 15-50k-token whole-file turn is therefore minutes of prefill *per
turn*, while a ~500-900-token turn is sub-second. Context frugality is the difference between a
locally-run repair loop that is usable and one that is not.

## Where it lives and how to run it

- Repo: `/mnt/newvolume/Projects/ariadne`. Active work is on branch `hermes-skill-adaptation`
  (ahead of `origin/main`, which is stale) — run `git log --oneline -3` and `git status -sb`
  before trusting what the public README says, because the newest and most useful work (multi-language
  navigation + a Hermes skill + its installer) is undocumented upstream.
- Engine: from the target project's root, `python engine.py --targets <path> --intent "<goal>"`
  (`--tui`, `--initial-state <STATE>`, `--max-turns N`).
- `maps-nav/` is the separate, newer CLI + skill (SKILL.md + references/ + profiles/) for
  multi-language AST navigation — its test fixtures cover GDScript, Python, Rust, Lua and YAML/JSON,
  so it is the piece that covers game/script work. `maps-nav/setup_venv.sh` builds its env;
  `scripts/install_maps_nav_skill.sh` installs the skill. The repair HFSM's own profiles are
  `rust.json` + `python.json` only — treat other languages as a profile-writing task, not as supported.
- Config: `ariadne_config.json` — top-level `default` (model, api_base, params carrying
  `stop: ["[TURN_DONE]"]` and `response_format: {type: json_object}`), `editor`, `mcp` (lsp-mcp via
  npx), and a `states` table where **each state owns its system prompt, user prompt template and
  params** but NOT its own model.
- Setup trap: `requirements.txt`'s final line is UTF-16 mangled (`t\0i\0k\0t\0o\0k\0e\0n\0`), so
  `pip install -r requirements.txt` fails. Fix the file (or install by name) before reading anything
  into an install error.

## State flow

DISPATCH (author a test contract) → EVALUATE (run it) → THINKING (repair plan + LSP reference search)
→ MAPS_NAV (batch discovery of matching symbols) → MAPS_THINK (per-node draft) → MAPS_SURGEON (LSP
ghost check) → ACTUATE (byte-range splice) → POST_MORTEM (self-optimisation on high retry counts).
FILE_EXPLORER/SPAWN sit outside the automated loop.

## Wiring it into the local stack

1. Point `default.api_base` at llama-swap (127.0.0.1:8080) and give the engine its own entry with
   `-dev Vulkan1`, so the MI25 hosts it and the 7700XT stays free for the desktop.
2. Enforce the output contract in the sampler, not by plea: every state prompt says "Do not reason"
   and asks for JSON, so move `response_format` from `json_object` to a **per-state JSON schema /
   GBNF grammar** in llama-server, and disable thinking
   (`chat_template_kwargs {"enable_thinking": false}`). A constrained decoder is what makes a small
   model viable for these states.
3. Per-state model routing is the missing capability: `model`/`api_base` exist only under `default`,
   so one model serves every state today. Per-state overrides let the mechanical states
   (NAV/THINK/SURGEON) run on a 2B while THINKING/DISPATCH stay on a 9B.
4. Keep the real test suite as the oracle (see pitfalls) and let the engine run headless so it can
   be driven by a script or another agent.

## Pitfalls

- **Hand-computed byte offsets are the defect; ranges themselves are fine.** Two designs on this box — the
  user's own thunk v4 and Late — reached for bash + search/diff, recording the reason as the LLM being "forced
  to calculate byte-ranges". Diagnose it precisely or you will throw away the good half: a model maps a *lossy
  rendered view* (line numbers, tabs expanded, CRLF folded, unicode counted in characters but indexed in bytes)
  onto exact addresses, and every edit it makes invalidates the offsets it computed for the next one. The fix is
  to stop accepting addresses from the model: derive them from the parser, and make every edit carry `expected`
  content with the whole batch rejected on mismatch. Take the arithmetic away from the model — do not take the
  ranges away from the tool.
- **The engine's own test contract is model-authored.** DISPATCH writes the test that EVALUATE then
  treats as ground truth, so the loop can grade itself: a bad generated test blesses a wrong splice.
  Gate on the project's existing tests plus the compiler/type-checker, and treat the generated
  contract as a hint only.
- **"Hallucination risk: zero" overclaims.** A node-scoped view prevents context poisoning; it does
  not prevent wrong edits. Claim "drastically lower" and back it with a measurement.
- **Amnesia is a correctness risk for cross-file bugs.** Node-scoped views work well for single-node
  repairs (what the suite covers) and poorly for a fix that needs a caller's assumptions or a
  rippling type change. Exercise one multi-file fixture before trusting it on cross-file work.
- **Token-savings baselines are usually whole-file agents.** Compare against a grep-and-read-targeted
  agent too, or a reviewer dismisses the delta as inflated.
- A 2B model is plausible for formatting/selection states and questionable for planning. The
  interesting split is 2B-mechanical + 9B-thinking, not one model for everything.
- Do not drive this repo without the Ask-First gate: propose the design, get sign-off, and get an
  approved branch name before writing code or touching history.

## Designed, not yet run

A concrete experiment for testing a small tool-calling model as the engine's driver: take a passing
fixture from the repo's own Rust suite, break it deliberately, then repair it with (a) a 9B baseline,
(b) a 2B, (c) 2B-mechanical + 9B-thinking hybrid; measure per-state pass/fail, JSON-validity with the
grammar on vs off, tokens per turn, and wall-clock on the MI25. **Nothing in this paragraph is a
validated result** — it is a design to execute, and the pass/fail criteria belong to the user.

## Related work on this box

The Digital Frontal Lobe watchdog (`digital-frontal-lobe`) is a sibling design: an event-driven state
machine with sensors, bounded retries and a review step. Its escalation ladder is a small FSM, so
lift primitives from here rather than hand-rolling a second one.
