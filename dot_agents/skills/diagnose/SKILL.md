---
name: diagnose
description: Systematic root-cause isolation and reproduction loop for bugs and test failures.
---

# Root-Cause Isolation (Diagnose)

Execute root-cause isolation in 4 strict phases. Do NOT edit production code until Phase 3.

## Phase 1: Replicate (Red)
1. Run existing test or write a minimal reproduction test in the project's native test suite.
2. Execute via bash (`pytest`, `cargo test`, `npm test`, `ctest`, etc.).
3. **Requirement**: Command MUST fail with non-zero exit code.
4. If un-reproducible, call `kanban_block(reason="[UNREPRODUCED] Symptom does not trigger with provided inputs.")`.

## Phase 2: Isolate
1. Trace the stack trace or failure output back to the root state defect.
2. Identify exact file path and line range causing the bug.

## Phase 3: Remediate (Green)
1. Apply targeted fix to isolated lines only.
2. Re-run reproduction command.
3. **Requirement**: Reproduction MUST pass with exit code 0.

## Phase 4: Verify & Hand-Off
1. Run full project test suite / linter to ensure zero regression.
2. Call `kanban_request_review(summary="[DIAGNOSE] Root cause in <path:line> resolved. Tests pass.", artifacts=["<path>"])`.
