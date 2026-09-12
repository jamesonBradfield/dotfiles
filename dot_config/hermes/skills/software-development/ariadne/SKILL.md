---
name: ariadne
description: Use when working on Ariadne / maps-nav (his code repair).
---

# Ariadne / maps-nav

His OSS project ("the magnum opus"): github.com/jamesonBradfield/ariadne (GPL-3.0). Local clone
`/mnt/newvolume/Projects/ariadne`, working branch `hermes-skill-adaptation` (ahead of public main:
29 files ADDED, none modified — README/ROADMAP/AGENTS untouched by that branch, so public docs
describe only the April HFSM engine).

**Never review his repos from GitHub — read the local clone.** Public remotes lag HEAD by weeks of unpushed
work: thunk's origin is 9 commits behind and its README/docstrings describe a state that no longer exists
("no tests yet" when `test_mcp.py` exists; a Windows shell default the local HEAD has fixed). Before quoting
anything upstream run `git log --oneline origin/master..HEAD`, and expect the default branch to be `master`,
not `main` (`raw.githubusercontent.com/.../main/...` 404s). His clones live under `/mnt/newvolume/Projects/`,
and he keeps a self-hosted gitea remote beside origin.

## The three parts

**The brain (HFSM code-repair engine)** — `engine.py` + `ariadne/{states,components,core,payloads,primitives,tui,lsp}.py`.
Flow: DISPATCH → EVALUATE → [THINKING → MAPS_NAV → MAPS_THINK → MAPS_SURGEON → ACTUATE] → POST_MORTEM.
`ariadne_config.json` holds per-state `system_prompt` / `user_prompt_template` / `params`; every prompt
says "Do not reason." and pairs with a `[TURN_DONE]` stop and `response_format: json_object`; litellm client.
`model`/`api_base` exist ONLY at `default` (no per-state model routing yet). Profiles: rust.json, python.json only.
LSP via `npx lsp-mcp` (jonrad, needs rust-analyzer). 8 Rust integration tests pass.

**The tool (maps-nav)** — deterministic, stateless, LLM-free symbol discovery via ast-grep-py + tree-sitter for
rust/python/yaml/json/lua/**gdscript**. Commands: `discover` (returns byte ranges; the invariant is
`node_string == source[start_byte:end_byte]`), `splice` (dry-run by default, `--apply` to write, syntax-validated
in memory), `commit` (batch manifest where each edit carries `expected` node text — any stale range rejects the
WHOLE commit, bottom-up per file, CRLF preserved). Ships SKILL.md + 5 references (progressive disclosure) +
setup_venv.sh + scripts/install_maps_nav_skill.sh + a 616-line test suite with fixtures in 7 languages.

**The queue (thunk)** — github.com/jamesonBradfield/thunk (GPL-3.0), local clone `/mnt/newvolume/Projects/thunk`.
Renamed FROM `ariadne-headless`, so it is this project's headless half, not a separate idea. Brain/Muscle split:
an external big LLM sees exactly one MCP tool (`Dispatch_Thunk`) and never touches the codebase; `thunkd.py`
polls `.thunk/` for JSON task files and runs cheap local bash workers under a strict amnesic prompt;
`mcp_server.py` is the stdio MCP face. `Create_Thunk` gives hierarchical delegation by suspend/resume — the
parent thread dies, the child runs, and `_resume_ready_suspended()` re-queues the parent with the child's
result injected as the pending tool result. Env: `THUNK_MODEL`, `THUNK_API_BASE` (defaults to :8080 = llama-swap),
`THUNK_SHELL`, `THUNK_BASH_TIMEOUT`, `THUNK_POLL`, `THUNK_DISPATCH_TIMEOUT`. `.thunk/*.json` is a real fixture
corpus (15 runs: 11 success / 4 failed) — read it before theorising about worker reliability.

**V4's verdict on AST splicing is on the record in thunk's history, and it is the strongest internal
counter-argument to maps-nav.** `ARCHITECTURE_V4.md` says the tree-sitter tools (`ariadne.primitives`) were
"too fragile and forced the LLM to calculate byte-ranges", replaced by one `Execute_Bash` worker. Diagnose it
correctly when he raises it: the defect is *hand-computed offsets* (a lossy rendered view mapped onto exact
addresses, plus delta-blindness — each edit invalidates the offsets computed for the next one), NOT ranges.
That is exactly what maps-nav inverts: `discover` returns parser-derived ranges, `commit` rejects the whole
batch unless `expected` matches. The honest position is "V4 was right to take the arithmetic away from the
model; maps-nav makes ranges safe because the address is machine-derived and staleness-verified" — and the
burden of proof is a measured crossover, not a claim.

## Blockers before it runs on this box

- Documented commands use `venv/Scripts/python.exe` (Windows venv layout). On Linux it is `venv/bin/python` —
  every command in SKILL.md and all five references fails as written.
- `install_maps_nav_skill.sh` targets `${HERMES_HOME:-~/.hermes}/skills/research/maps-nav`; the live skill roots
  here are `~/.config/hermes/skills` plus a literal `$HOME`-named duplicate directory. Nothing Hermes loads has it.
- Engine `requirements.txt` ends with a UTF-16-mangled line (`t\0i\0k\0t\0o\0k\0e\0n\0`) → `pip install -r` breaks.
- Engine deps are absent from system python (litellm/textual/tiktoken/ast_grep_py/mcp/rich); pydantic is present.
  maps-nav has its own setup_venv.sh, so prefer that venv over system python.

## Competitive landscape (surveyed 2026-09)

Serena (oraios, ~29k stars, MIT, LSP-based symbol retrieval + symbolic editing, "the IDE for your agent"), ast-editor MCP
(AST edits; published 4-model x 29-task benchmark: AST format 100% on 3/4 models, 18x fewer output tokens), OMP
(hash-anchored edits, refuses stale patches), Aider (tree-sitter repo map, `--map-tokens` defaults to 1k), Plandex
(~14k stars, tree-sitter maps, diff review sandbox), ast-grep/GritQL (deterministic structural rewrite), and **Late
(mlhher/late-cli, pure Go, ~424 stars, active, zero-config against `llama-server` on :8080 = his llama-swap port)** which
occupies the same strategic spot via context DESTRUCTION (ephemeral subagents) + exact-match diffs.

Still open for him: no LLM required at all; GDScript/Lua coverage (LSP-based tools cannot); byte ranges as verifiable
ground truth; a HFSM with tiny prompts aimed at 2-9B local models. Positioning he accepted: lead with deterministic /
no-LLM / byte-exact / staleness-verified / GDScript, and DEMOTE the "98% fewer tokens" table (unfair whole-file
baseline; peers claim 40-60% per session) - cite Wang et al. 2026 instead (about 45% reasoning collapse past 40-50%
context utilisation). Note Late supports Agent Skills + MCP, so shipping maps-nav as a tool *inside* Late is a cheaper
path to its audience than competing for the agent slot. Verified by running it on this box: it works against llama-swap (needs an
explicit `OPENAI_MODEL`; it evicted the ttl-pinned DFL brain) and its architect/coder separation is
harness-enforced — the transcript shows the planner being refused file writes and forced to delegate to one
coder subagent. Its newest release lags main by ~3 months, so build from source if fidelity matters. Trial
procedure and pitfalls: `agent-harness-trial` skill.

## Multi-agent write safety — his borrow-checker idea

He proposed a Rust-style tool-call borrow checker: no expensive shared state, but write rights negotiated per
resource ("llms need to negotiate who will have the scalpel"). This is the stack's third axis — Late owns
attention (context destruction), Ariadne owns control (HFSM), and nobody owned data.

He had already built most of it in thunk and then removed it. The enforcement commit used **git as the
arbiter**: `_get_git_head()` / `_files_changed_since()` queried the repo directly, compared pre/post HEAD
after every worker run, hard-rejected out-of-scope commits against `target_files`, and appended the full
40-char commit hash to the result — his own commit message states the principle, "so correctness never
depends on model output format", with regression tests. The hash-chain commit separately used a commit hash
as a context pointer instead of carrying the diff (a versioned resource handle). The later "strip guardrails"
commit removed all of it: at HEAD tool errors are fed back for retry, scope is advisory, writes are direct
rather than atomic (an NTFS/WSL rename race that does not apply on ext4), and a resumed parent injects the
child's result with NO version check on its now-stale tape.

Diagnose the removal correctly, because it drives the design: Instant Death was blunt — `grep`/`diff`/`test`
exit non-zero on legitimate outcomes — so the fix is the **read/write asymmetry** (read-only non-zero exits
are data; writes are checked), not deletion. Full rule set, prior art (CoAgent, MTPO, STO), the offset-rebasing
problem, hardware-as-resource, and the falsifying three-arm measurement: `references/multi-agent-write-safety.md`,
mirrored to `~/thunk-v5-design.md`.

## Agreed next steps (he picks; Ask-First gates all code and branch names)

1. Make maps-nav actually installable/runnable here (Linux venv paths, installer target, skills-tree decision).
2. Restructure the README around the honest landscape, not the token table.
3. MiniCPM5-2B-on-Ariadne experiment. Hypothesis: a 2B holds the mechanical states (MAPS_NAV/THINK/SURGEON) but
   not DISPATCH/THINKING (test authoring, planning). Requires per-state model routing plus json_schema/GBNF grammar
   enforcement (llama-server) - grammar is what makes a 2B plausible, since tool-call training is not arbitrary-schema
   JSON. Oracle: his own Rust suite on a deliberately broken fixture (he defines the fail state). Metrics: JSON-validity
   rate, tokens/turn, wall-clock on the MI25, turns-to-repair, pass/fail.
4. thunk v5: restore the stripped enforcement with the read/write asymmetry, plus atomic rename-based claiming
   and a lease/lease-reaper, release-on-suspend with a version check on resume, and status/cancel MCP tools so
   a dispatch timeout cannot orphan a still-running worker. See `references/multi-agent-write-safety.md`.
   Candidate differentiator, and cheap to measure on his rig — but it is his call which item gets the block.

## Why frugality is the whole argument on his rig

Context is wall-clock here, not dollars: MI25 prefills ~284 t/s (pp512) vs 1624 on the 7700XT because gfx900 has no
matrix cores. Prompt caching does NOT rescue it - every edit invalidates the prefix, decode still attends over the
whole context (Tiel: 76.7 t/s at 64K to 57.9 at 256K), and llama-swap TTL evicts the server. Constrain what the model
sees per turn; cache the static prefix as well.
