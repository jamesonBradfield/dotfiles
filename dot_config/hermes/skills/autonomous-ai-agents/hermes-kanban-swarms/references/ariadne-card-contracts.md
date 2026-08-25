# Ariadne HFSM → kanban swarm role mapping

Ariadne (~/Projects/ariadne) is a surgical code-repair engine: a
Hierarchical Finite State Machine where each state is a narrow, single-
purpose LLM call (~500-900 tokens), history is discarded between steps
(amnesia), and every call outputs ONLY a JSON object (response_format
json_object + [TURN_DONE] stop sequence). Its ~98% token savings come from
the engine showing only the relevant AST slice — Hermes kanban gives the
amnesia half for free (fresh spawn per task); the "constricted view" half is
card-content, not config.

## State → role mapping

| Ariadne state        | Swarm role      | Card shape / profile |
|----------------------|-----------------|----------------------|
| DISPATCH (test contract) | decomposer  | auxiliary.kanban_decomposer on the small model |
| FILE_EXPLORER        | navigator       | read-only: maps-nav skill, discovery only |
| THINKING (architect) | thinker         | JSON repair plan, no edits |
| MAPS_NAV / MAPS_SURGEON | surgeon     | maps-nav skill + edit tools, exact byte-range edits only |
| EVALUATE             | verifier        | runs tests, comments failures, re-opens worker card (feedback loop) |
| POST_MORTEM          | synthesizer     | final write-up; self-opt cases if retries > N |
| Amnesia              | all             | fresh `hermes -p <profile> chat -q` per task; card = only context |

## Swarm invocation

    hermes kanban swarm \
      --worker navigator:"Map symbols + byte ranges":maps-nav \
      --worker thinker:"Produce JSON repair plan only" \
      --worker surgeon:"Apply surgical fix":maps-nav \
      --verifier verifier --synthesizer synthesizer "<goal>"

## Card output-contract templates (put IN the card body)

Every worker card carries one of these contracts. The pattern:
"Output ONLY a JSON object. Do not reason. <schema>." — mirror ariadne's
strict-output discipline; it is what makes an 8B model deterministic.

Thinker (repair plan):

    Output ONLY a JSON object. Do not reason.
    Rule: if ADDING a method, you MUST pick an EXISTING symbol as an anchor.
    {"reasoning": "<one line>", "steps": [{"symbol": "<anchor>", "action": "add|replace|delete"}]}

Navigator (discovery):

    Output ONLY a JSON object. Actions: ls, cd, preview, spawn.
    {"reasoning": "<one line>", "action": "cd", "target": "src/entities"}

Surgeon (edit):

    Output ONLY a JSON object. Actions: replace, insert_before, insert_after, delete.
    Rule: ONLY the specific node or new code needed — no surrounding blocks.
    {"reasoning": "<one line>", "action": "insert_after", "target_id": "<node>", "code": "<exact code>"}

Verifier (feedback loop):

    Run the test suite. Output ONLY a JSON object.
    On failure: {"passed": false, "errors": "<compiler/test output>", "reopen": "<worker card id>"}
    On success: {"passed": true}

Synthesizer (final):

    Merge worker results into the final deliverable. Cite which cards produced
    each section. If retries exceeded N, append a self-optimization note.

## Feedback loop mechanics

- verifier depends on worker cards via `hermes kanban link` (parent→child).
- On failure the verifier comments (`hermes kanban comment`) and the worker
  card is unblocked/re-dispatched — do NOT let a failed run feed the
  synthesizer.

## maps-nav skill

Located at ~/Projects/ariadne/maps-nav (Hermes-format SKILL.md + references/
+ profiles/). Deterministic symbol→byte-range discovery via ast-grep/
tree-sitter; stateless, one invocation one operation. Installed into the
navigator and surgeon profiles. Its own rules: run the CLI, never recall
tools; it is unrelated to the geocoding `maps` skill. Requires its venv
bootstrap (setup_venv.sh).
