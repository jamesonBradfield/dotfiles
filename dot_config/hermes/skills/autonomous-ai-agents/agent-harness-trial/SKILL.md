---
name: agent-harness-trial
description: Use when trialing an external agent CLI on local models.
category: autonomous-ai-agents
---

# Trialing an external agent harness against local inference

Class of task: install a third-party coding-agent CLI (Late, opencode, Codex, Claude Code, thunk…) and answer
"is this a keeper on my box, with my models?" — the question he asks about every new find. The deliverable is
evidence from a real run: a passing test, a diff, a transcript. Never a feature-matrix summary.

## Procedure

1. **Install from the release asset and verify the digest.** Do not `curl … | bash`. Read the release JSON
   (`/repos/<owner>/<repo>/releases/latest` → `assets[].browser_download_url` + `.digest`), download the
   platform asset, compare sha256 against the published digest, install to `~/.local/bin`. Then compare the
   release date against the repo's `pushed_at`: a harness can be committed to daily and still serve a
   months-old binary through brew/AUR/install.sh — if the release lags, build from a clone instead.
2. **Read the installer before running it.** It states the install path, whether root is needed, and whether
   anything else is fetched.
3. **Find the config contract before launching:** base-URL / model / API-key env vars (README, `docs/`), and
   the flag list from `--help`. The flag list also exposes the safety posture — an explicit "I have backups and
   will not file issues" bypass flag is worth reporting to him verbatim.
4. **Sandbox against a verifiable failure.** Create a throwaway dir with a tiny project and a deliberately
   failing test that prints PASS/FAIL; the task you hand the harness is "make it pass". Never trial an
   autonomous agent in a real repo — these default to shell execution enabled.
5. **Point it at llama-swap and name the model explicitly.**
   `OPENAI_BASE_URL=http://127.0.0.1:8080/v1 OPENAI_MODEL=<exact-id> OPENAI_API_KEY=none`; served ids come from
   `/v1/models`. Loading a model spawns a fresh `llama-server` and **evicts whatever is resident**, including
   ttl-pinned entries (his DFL brain) — expect the reload cost and re-warm if latency matters to him right then.
6. **Verify the artifact yourself.** `journalctl --user -u llama-swap` shows the model load; `ps -C llama-server`
   shows which port was spawned; then run the test and diff the file in the sandbox. The harness's own summary
   is a claim, not a result.
7. **Read its transcript.** Sessions persist as JSON (Late: `~/.local/share/late/sessions/*.json`) and that is
   where the architecture becomes visible: which tools it called, whether it delegated, what the harness
   refused to let it do. Cheaper and more honest than reading the TUI.
8. **Clean up:** kill the TUI and let ttl reclaim the model.

## Pitfalls

- **A TUI needs a PTY.** Launch with `terminal(pty=True, background=True)` or it hangs producing nothing.
- **Go/Bubble Tea TUIs submit on CR, not LF.** `process_manage action="submit"` appends `\n`, so the app renders
  your text into its input widget and never dispatches it — the status stays `idle` and the model server sees no
  traffic at all. Recognise that symptom, then send raw bytes: `action="write"`, `data="<prompt>\r"`.
- **"Zero-config" means single-server.** A harness advertising zero-config for `llama-server` on :8080 assumes
  one model; against llama-swap you must set the model id or it 404s.
- **Check for thinking tokens.** A local model with thinking left on burns the agent's turns on
  `reasoning_content` (and can return empty content with `finish_reason: "length"`); the fix may be
  `chat_template_kwargs {"enable_thinking": false}` on the served entry, not anything in the harness.
- **Docs and code disagree.** A docstring can claim "default: system shell" over a hardcoded Windows path.
  Read the source before reporting a bug, and say which revision you read.
- **Repo state lies.** Confirm with the local clone (`git log --oneline origin/master..HEAD`) before concluding a
  harness lacks a feature — unpushed work is the norm on his repos.
- **No persisted token accounting** in most harnesses (Late stores none), so a "minimal token usage" claim cannot
  be checked from artifacts; instrument `llama-server`/llama-swap requests if that number is the point.

## Trialled so far

**Late (mlhher/late-cli)** — pure Go, single static binary, installed at `~/.local/bin/late`; latest release ran
~3 months behind main. Architecture: a ~2k-token orchestrator that **structurally cannot write files** — the
session transcript shows the harness refusing it ("You are an architect/planner agent. You cannot write files.
To modify files, you must spawn a coder subagent") — and ephemeral coder subagents that return outcome-only
results, so the orchestrator's context never absorbs the work's errors. Verified end-to-end on this box:
connected to llama-swap, loaded Tiel, read the files, spawned one coder subagent, fixed the seeded bug, tests
PASS, ~40 s wall clock. Supports Agent Skills + MCP + a plugin system.

For the strategic question — whether his own tool ships *inside* a harness like this or competes with it — see the
`ariadne` skill.
