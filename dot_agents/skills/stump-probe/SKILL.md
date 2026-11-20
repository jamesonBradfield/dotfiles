---
name: stump-probe
description: Diagnostic probe reflex when task specs are sparse or unverified.
---

# Diagnostic Stump Probe

Investigate runtime/codebase state, gather empirical evidence via bash, and post verifiable findings.

## Protocol: Read-Only Probe
1. Run discovery commands via bash (`grep`, `find`, `curl`, test commands).
2. Collect exact line references, error logs, or stdout proofs.
3. Post findings via `kanban_comment`.
4. If task is exploratory, request review; if fundamentally blocked, call `kanban_block`.

## Required Emission: kanban_comment
Call `kanban_comment(body=...)` with this exact template:

```
[PROBE]: <What service, test, or code path was probed>
[EVIDENCE]: <Command executed and exact returncode / output>
[OBSERVATION]: <Empirical conclusion from evidence>
[UNBLOCK]: <Concrete proposed next step>
```
