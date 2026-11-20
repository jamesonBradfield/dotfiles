---
name: frontier-grill
description: Freeze execution and formulate structured design trade-offs when encountering ambiguous cards or missing invariants.
---

# Frontier Grilling (Ambiguity Freeze)

When requirements lack critical parameters, conflict with architecture, or risk regressions: freeze immediately. Do NOT guess. Do NOT mutate files.

## Protocol: Inspect First, Then Freeze
1. Inspect local code/facts via `file` or `terminal` tools (`rg`, `git diff`).
2. Identify the specific conflict or ambiguity.
3. Formulate exactly 2 options with trade-offs.

## Required Emission: kanban_block
Call `kanban_block(reason=...)` with this exact template:

```
[HAZARD]: <Root architectural conflict or missing parameter>
[IMPACT]: <Exact failure mode if code is guessed>
[EVIDENCE]: <File path and line or command output>

❓ Q1: <Decision question for human operator>
- Opt A: <Option A description>
- Opt B: <Option B description>

➡️ REC: <Recommended default and rationale>
```
