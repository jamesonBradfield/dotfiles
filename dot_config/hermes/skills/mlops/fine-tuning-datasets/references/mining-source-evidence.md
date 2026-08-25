# Mining-source evidence & cron re-mine design (2026-08-17)

Session detail behind the "verify a mining source BEFORE mining it" rule
and the weekly re-mine cron. All queries run against
`C:\Users\mcraf\.config\hermes\state.db` (SQLite, read-only connect:
`sqlite3.connect("file:<path>?mode=ro", uri=True)`).

## Question: do subagent sessions add godot-tool traffic? → No.

`SELECT id, title, tool_call_count, message_count, parent_session_id,
cwd, model FROM sessions WHERE source='subagent' ORDER BY tool_call_count DESC`

- 6 subagent sessions: 38, 24, 8, 2, 1, 1 tool calls.
- Tool traffic across ALL of them: read_file 26, patch 19, terminal 14,
  todo 7, execute_code 7, write_file 1. **Zero godot calls.**
- 3 of 6 pass the 5-call threshold → already mined (the miner iterates
  every session; it has no source filter, it only excludes the current
  session via HERMES_SESSION_ID).
- 3 below threshold have 1-2 calls each — noise, not value.

Conclusion: subagent mining is a dead end for godot balance. Lowering
MIN_CALLS_PER_SESSION adds generic low-value sessions, does NOT fix a
domain imbalance.

## Why godot-mcp traffic is scarce in mined data

`SELECT id, title, tool_call_count, cwd, git_repo_root FROM sessions
WHERE cwd LIKE '%Godot%' OR git_repo_root LIKE '%Godot%'` → 23 sessions,
but only 2 godot-mcp tool calls across all of them. The CSG Room
Creator / godot-wild-96 work predates the godot-mcp-toolkit bridge being
fixed, so those sessions drove Godot via terminal, not MCP. The 37
authored godot examples exist precisely because real godot-mcp
trajectories barely existed yet. Fix = time + re-runs, not harder mining.

## Weekly re-mine cron (remine_dataset.py)

`~/.config/hermes/scripts/remine_dataset.py`, cron job `dataset-remine`
(no_agent=true, schedule `0 18 * * 0`, deliver local — CLI has no
live-delivery channel; notify via a gateway platform if wanted).

Design:
- subprocess-run `mine_state_db.py` + `generate_batch.py` with
  cwd=`C:/AI/unsloth-dataset` and `sys.executable` (never `python` — the
  cron may run under a different interpreter).
- Parse key numbers from stdout with regex: `wrote (\d+) examples`,
  `function_calls: (\d+)`, `godot=(\d+)`, `validation problems: (\d+)`,
  `added: (\d+)`, `total function_calls in file: (\d+)`.
- Baseline sidecar `remine_state.json` (same dir as the script) → print
  deltas vs last run ("was 203, +5").
- Print a compact status every run (a silent run looks broken).

Pitfalls hit while building it (all fixed):
1. **Run each pipeline step exactly once** — first draft ran the steps
   twice (loop + explicit parse), doubling a ~30s mining pass. Structure
   the script around a single `run_step()` call per step, reused for
   output and parsing.
2. **Guard prev lookups**: `prev['godot']` KeyError on the first run
   (empty sidecar). Use `prev.get(...)` everywhere.
3. **First-run growth message was wrong**: with no baseline,
   `prev.get('godot', 0) < godot` fired "traffic grew by 37!" on run #1.
   Growth/no-change hints only when `prev` is non-empty; first run prints
   "(first run — baseline recorded, deltas start next run)".
4. Scripts run under Windows Python — paths in the script must be
   Windows-form (`C:/...`); `/tmp/...` test outputs land in `C:\tmp\`.

## Verification pattern (ad-hoc, not a suite)

The report/parse/delta logic was verified WITHOUT re-running the real
pipeline: a temp script under `%TEMP%` (`hermes-verify-*.py`)
importlib-loads remine_dataset.py, monkeypatches `run_step` to return
canned (exit_code, stdout) pairs, redirects stdout, and asserts on the
report text. Scenarios: first run / growth (37→42) / no change / parse
realism / step failure. 14 assertions across 5 scenarios, all green;
temp script + its temp dirs removed afterwards. Reuse this pattern
whenever a script wraps subprocess pipelines and you only need to verify
its reporting branches.
