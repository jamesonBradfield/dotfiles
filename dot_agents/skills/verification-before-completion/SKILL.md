---
name: verification-before-completion
description: Use when about to claim work is complete, fixed, or passing, AND when about to claim something does not exist, was never run, or has no data - requires running verification commands and confirming output before any success or absence claim; evidence before assertions always
---

# Verification Before Completion

## Overview

**Core principle:** Evidence before claims, always.

**Violating the letter of this rule is violating the spirit of this rule.**

## The Iron Law

```
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
```

If you haven't run the verification command in this message, you cannot claim it passes.

## The Gate Function

```
BEFORE claiming any status or expressing satisfaction:

1. IDENTIFY: What command proves this claim?
2. RUN: Execute the FULL command (fresh, complete)
3. READ: Full output, check exit code, count failures
4. VERIFY: Does output confirm the claim?
   - If NO: State actual status with evidence
   - If YES: State claim WITH evidence
5. ONLY THEN: Make the claim

Skip any step = lying, not verifying
```

## Negative claims are claims

"Never run", "no data", "zero results", "does not exist" are falsifiable assertions. They
need a search receipt, not a memory. An absence claim carries more risk than a success
claim, because nothing in the environment will contradict it.

BEFORE saying a measurement, file, or feature does not exist:

1. NAME the claim and the paths, globs and repos that would hold it.
2. SEARCH by filename, then by content, across every plausible root — `/mnt/*` is not under
   `/home`, and a project's harness often lives in a *different* repo from the workdir.
3. QUOTE the command and its empty output.
4. CHECK the alternative instrumentation: a bespoke stdlib harness, a separate results
   directory, a telemetry CSV. A missing package (`lm_eval`, `bfcl`) is not a missing
   measurement; a stale index is not an empty directory — count the files.

A compacted summary never proves absence; it encodes what a previous turn believed.
Measured case this rule exists for: an agent told its owner a benchmark was "never
executed, zero results, no data" while 77 run files and 7,712 graded rows sat on disk,
because the venv happened not to carry the upstream package.

## Common Failures

| Claim | Requires | Not Sufficient |
|-------|----------|----------------|
| Tests pass | Test command output: 0 failures | Previous run, "should pass" |
| Linter clean | Linter output: 0 errors | Partial check, extrapolation |
| Build succeeds | Build command: exit 0 | Linter passing, logs look good |
| Bug fixed | Test original symptom: passes | Code changed, assumed fixed |
| Regression test works | Red-green cycle verified | Test passes once |
| Agent completed | VCS diff shows changes | Agent reports "success" |
| Requirements met | Line-by-line checklist | Tests passing |
| X was never run / no data / does not exist | Search command, paths searched, its empty output | "I don't see results", a summary that says so, a missing package |

## Scripted verdicts

A script that prints a verdict must compute it per item and print the items beside it.

- A compound condition — `if [ chassis ok ] && [ gpu ok ]` — collapses partial success into the
  wrong word. Report each conjunct so a partial result reads as partial.
- When the script prints something the world contradicts, the finding is the verdict function,
  not the measurement. Rewrite it and re-run before repeating the claim to the user.
- A verdict printed as prose ("REVERTED") hides which check drove it. Print the values too.

## Static-Analysis Gates

Type checkers measure different things. Two gates, two numbers, reported separately.

| Claim | Evidence needed |
|-------|-----------------|
| "Repo has N type errors" | one full-tree run of EACH gate present (mypy *and* pyright), with exact flags quoted |
| "My files are clean" | the same gate run scoped to just the files you touched |
| "The failures are pre-existing" | per-file error counts from the full run, showing no touched file appears |

Count errors per file so ownership is evidence, not assertion:

```bash
<gate> <repo args> 2>&1 | grep -oE "^[A-Za-z0-9_/]+\.py" | sort | uniq -c | sort -rn
```

- **Never present one tool's count as the repo's error count.** mypy and pyright disagree by design (annotation-driven vs inference-driven; `--follow-imports=silent` skips the bodies of imported modules). Quote both counts and the flags that produced them, or say which single gate you ran and why.
- **Pair the repo-wide run with a scoped run.** "18 errors, 0 in the 3 files I changed" is verified; "they look unrelated" is a guess wearing evidence's clothes.
- **Confirm the gate reached the end of the tree** before trusting a low error count — check for a "no issues found in N source files" footer or a plausible file count. A gate that aborted early reports a partial tree as a clean one.

**mypy pitfall — duplicate module names:** when a file is importable both as `pkg.mod` and as a top-level script, mypy halts with `source file found twice under different module names` and emits nothing for everything after it. Fix with `--explicit-package-bases` and the repo root as cwd. Do NOT fix it by deleting the offending path from the command — that shrinks the gate silently and re-introduces the partial-report failure above.

## Red Flags - STOP

- Using "should", "probably", "seems to"
- Expressing satisfaction before verification ("Great!", "Perfect!", "Done!", etc.)
- About to commit/push/PR without verification
- Trusting agent success reports
- Relying on partial verification
- Thinking "just this once"
- Tired and wanting work over
- **ANY wording implying success without having run verification**

## Rationalization Prevention

| Excuse | Reality |
|--------|---------|
| "Should work now" | RUN the verification |
| "I'm confident" | Confidence ≠ evidence |
| "Just this once" | No exceptions |
| "Linter passed" | Linter ≠ compiler |
| "Agent said success" | Verify independently |
| "I'm tired" | Exhaustion ≠ excuse |
| "Partial check is enough" | Partial proves nothing |
| "Different words so rule doesn't apply" | Spirit over letter |

## Key Patterns

**Tests:**
```
✅ [Run test command] [See: 34/34 pass] "All tests pass"
❌ "Should pass now" / "Looks correct"
```

**Dependency independence:**
```
✅ Run suite under project venv AND a bare /usr/bin/python3 — passes under both
❌ "Tests pass" inside an env where the deps happen to be installed
```

**Regression tests (TDD Red-Green):**
```
✅ Write → Run (pass) → Revert fix → Run (MUST FAIL) → Restore → Run (pass)
❌ "I've written a regression test" (without red-green verification)
```

**Build:**
```
✅ [Run build] [See: exit 0] "Build passes"
❌ "Linter passed" (linter doesn't check compilation)
```

**Requirements:**
```
✅ Re-read plan → Create checklist → Verify each → Report gaps or completion
❌ "Tests pass, phase complete"
```

**Agent delegation:**
```
✅ Agent reports success → Check VCS diff → Verify changes → Report actual state
❌ Trust agent report
```

## When To Apply

**ALWAYS before:**
- ANY variation of success/completion claims
- ANY expression of satisfaction
- ANY positive statement about work state
- Committing, PR creation, task completion
- Moving to next task
- Delegating to agents

**Rule applies to:**
- Exact phrases
- Paraphrases and synonyms
- Implications of success
- ANY communication suggesting completion/correctness
