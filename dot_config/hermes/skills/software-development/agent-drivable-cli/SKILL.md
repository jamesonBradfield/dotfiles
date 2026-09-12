---
name: agent-drivable-cli
description: Use when building a CLI an LLM agent will drive.
---

# CLIs a language model (or agent) can drive

Asked for "CLI tools the local model can use"? The design target is not a pretty human CLI — it is a command surface a model can pick correctly and read reliably, with no interactive prompts and no reliance on shell vocabulary it may not have. Working example in this environment: `lmctl` (~/.local/bin) over the local-model/RAG stack — status, rig, ingest, embed, gguf, workspace, bench, services verbs. It wraps the proven scripts in `~/benchmarks/` rather than reimplementing them.

## Rules

1. **Plain text by default, `--json` carrying the same data — one data path, two renderers.** JSON is what a model consumes; never assemble it through a different code path than the text.
2. **Global flags must parse BEFORE and AFTER the subcommand.** With argparse, attach them via a shared `parents=[common]` parser and set `default=argparse.SUPPRESS` on the shared copies — without SUPPRESS a subparser's default silently CLOBBERS a value the parent already parsed (`--json status` working while `status --json` errors is the tell).
3. **Never `print(json.dumps(x) if flag else text_fn(x))`.** That prints the *return value* of `text_fn`, so every text verb leaks a stray `None` into output a model then has to parse. Call the text function as a statement.
4. **Prefer one `nargs='*'` positional over several `nargs='?'` positionals.** The `?` group silently routes the argument into the wrong slot, the verb prints nothing, and the model reads "no results" instead of "your CLI is broken".
5. **Dedupe directory scans by `realpath`** whenever the search list holds a parent and one of its children, or every file is reported twice — a wrong count with no error.
6. **Report absence explicitly** (`DOWN`, `UNKNOWN (service down — start it first)`), never `None`, and never let a check that could not run look like a check that passed.
7. **Put guards in the tool, not in the caller's discipline.** Disruptive verbs require `--yes`; any verb that produces measurements refuses to run against known-contaminated state (a busy GPU pipeline, a resident model) unless `--force`. A model will otherwise reach for the destructive verb because it looked cheap in the help text. **A refusal must print the remedy** ("pipeline busy - stop it with X, or pass --force"), not just the refusal: the refusal is read by a model that then has to choose what to do next.
   **Give every expensive or mutating verb a `--dry-run`** that prints exactly what it would do and touches nothing. That is the only way to verify a CLI change while its resource is legitimately busy - and it doubles as the review artifact.
8. **Sweep every verb after every change**, and treat empty output, a `None`, or a traceback as that verb failing. Silent no-op verbs are the easiest defect to ship and the hardest to notice.
9. **Wrap, don't rewrite.** Implement read-only checks natively, but route anything with side effects to already-proven scripts — the tested path stays the tested path, and the wrapper can be rebuilt without re-deriving the risky part.
10. **Discovery is part of the deliverable.** A CLI nobody knows about is dead weight: put the verb map in a skill so future sessions find it, and when the caller is a small model, expose the verbs as native tools (Hermes plugin or MCP server) instead of trusting it to compose shell syntax.
11. **Argparse plumbing fails per-verb, so normalise defensively.** A shared normalisation step that reads an attribute only some subparsers define kills every OTHER verb (`AttributeError: 'Namespace' object has no attribute 'extra'`, exit 1, while the verb that defines it works fine) - use `getattr(args, "x", default)` at the join point. Same family: a flag that forwards foreign arguments (`--extra "-ctk q8_0 -ctv q8_0"`) must take ONE quoted string and be shlex-split, because `nargs="*"` silently swallows every token starting with `-`, so the exact flags a caller needs can never be passed through it.

## Verification

- Syntax, then `--help`, then every verb once — with and without `--json`, and with the global flags in both positions.
- Per verb assert: exit code, non-empty output, and no `None` or traceback anywhere in the text output.
