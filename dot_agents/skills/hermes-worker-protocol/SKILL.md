---
name: hermes-worker-protocol
description: Execution, verification, and user-auditing handoff protocol for Hermes Kanban task workers. Use when executing assigned cards, reporting implementation progress, formatting review requests, or blocking.
---

# Hermes Kanban Worker Protocol

Protocol for executing cards on Hermes Kanban boards under Jameson's user-auditing model (`review_dispatch: false`).

## 1. Scope & Ingest
- **Task Ingest:** Your active task id and specification are provided directly in `HERMES_KANBAN_TASK` and your launch prompt. Do not crawl sibling cards or call `kanban_list`.
- **Blast Radius:** Modify strictly what the active ticket specifies. Do not refactor surrounding architecture, clean up unrelated files, or pull unassigned work.
- **Verify the defect exists before you patch it.** A spec line inherited from a memory note or a parent handoff describes the code as it was, not as it is: the defect may already be fixed, or the identifier may have been renamed (a reported `NameError` on `u_tag` when the live code matches the tag inline into `tid` and never defines `u_tag`). Grep the exact identifier and scan the imports of the current file before editing. If the defect is absent, report **no change needed** with the evidence — never invent a plausible-looking fix or a speculative cleanup (an unused-import removal on a symbol that was never imported) to satisfy the ticket's premise.

  ```bash
  grep -n 'SYMBOL' path/to/file.py          # does the reported identifier exist at all?
  python3 -c "import ast,sys; t=ast.parse(open(sys.argv[1]).read()); print([n.names[0].name for n in ast.walk(t) if isinstance(n,ast.ImportFrom)])" path/to/file.py
  ```

## 2. Implementation & Verification
- **Test-First:** Follow the red-green loop. Run tests against public interfaces (seams), not private internals.
- **Verification Proof:** Before concluding, run the test suites, linters, or build scripts locally via `terminal`. Capture the exact command and terminal output.
- **Lint Check for Docs:** Documentation cards must validate with `python3 /home/jamesontb/projects/theseus-ops/tools/site_content_lint.py <path>`.

## 3. Mandatory Review Handoff (User-Auditing Contract)
Jameson audits every card personally before sign-off. Automated workers move tasks to `review`, NEVER directly to `done`.

- **Preflight: confirm you are a DISPATCHED worker before reaching for a closure tool.** `HERMES_KANBAN_TASK` empty and no `running` card on the board means this is an interactive session, not a spawn — there is no card to move to `review`, and guessing a `task_id` from a list of titles risks cross-filing onto a sibling. Deliver the result in chat and offer to attach it to the named ticket instead.

  Probe with the env var and the *pinned* board DB — never a guessed slug and never a sibling board:

  ```bash
  echo "TASK=${HERMES_KANBAN_TASK:-<empty>}"                 # empty => interactive session, not a spawn
  sqlite3 ~/.config/hermes/kanban/<board>.db ".tables"        # no output => board file has no schema
  sqlite3 ~/.config/hermes/kanban/<board>.db "SELECT id,status FROM tasks WHERE status='running';"
  ```

  An empty `.tables` result means the DB file exists but was never initialized: there is no card anywhere on it, so stop probing, stop looking for an id to file against, and finish the handoff in chat with the diff and evidence. A missing `tasks` table is not a blocker to report — it is proof that no card is waiting.
- **If the session is tied to a card but the id was not injected, find it in the board DB by BODY CONTENT, not by title.** A distinctive figure from the spec identifies it uniquely (`body LIKE '%7,868%'`), while two sibling cards can carry near-identical titles. Read the row's body, not its summary line.
- **Closure Tool:** Invoke `kanban_request_review(summary=..., artifacts=[...])`. Never conclude with conversational text alone.
- **Review Summary Format:** Structure your summary for fast human audit:
  ```markdown
  ### Summary
  - [1-2 sentences on what was achieved]

  ### Changes
  - `path/to/file.py:L10-L25`: [Description of change]

  ### Verification & Evidence
  - Command: `pytest tests/test_feature.py` (Exit Code 0)
  - Output: `5 passed, 0 failed in 0.42s`

  ### Deliverables / Artifacts
  - `path/to/file.py`
  ```

## 4. Roadblocks & Blockers
If you hit an external dependency failure, missing hardware permission, or fundamental specification ambiguity:
- Do NOT loop or guess repeatedly.
- Invoke `kanban_block(reason=...)` with the specific blocker and proposed unblocking action so it surfaces in Jameson's morning audit.
