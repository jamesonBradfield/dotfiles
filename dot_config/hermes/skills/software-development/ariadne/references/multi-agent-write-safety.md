# Multi-agent write safety — borrow tokens over files, ranges, and hardware

His framing: a Rust-style tool-call borrow checker — "no expensive state, but LLMs need to negotiate who will
have the scalpel." It is the third axis of this stack (Late owns *attention* by destroying subagent context;
Ariadne owns *control* with an HFSM; nothing owned *data*). Design doc mirrored at `~/thunk-v5-design.md`;
this file is the distilled, reusable rule set.

## Prior art, and what is genuinely left

- **CoAgent** (arXiv 2606.15376) — optimistic concurrency control; agents never block on each other.
- **Position paper** (OpenReview) — multi-agent systems must prioritise concurrency control; adding agents
  reduces reliability.
- **MTPO** — assigns a serialisation order, applies writes speculatively, tracks per-tool read/write
  footprints, and appends an *advisory notification* to the affected agent's context so the LLM judges whether
  the conflict invalidates its plan. Framing worth keeping: "agents are not transactions" — a transaction lasts
  minutes, its read set is fuzzy, and an abort costs a re-plan.
- **STM / STO "type-aware transactions"** — semantics-aware units reduce false conflicts; the code analogue is
  node-level (byte-range) borrows.
- **git worktrees / branch-per-task** — conflicts avoided by construction; costs a copy and a merge step.

Left open, and therefore worth building: **plan-time validation** (refuse to schedule overlapping writers
before any token is spent), **capability tokens** instead of advisory notices (a 2B will not reliably choose to
react), **byte-range granularity**, **suspend/resume lifetimes**, and **hardware as a resource**.

## Resource model

```
resource := (path, start, end)          # half-open byte range
          | (gpu, device) | (model, name, slot)
mode     := read (many) | write (one)
claim    := {id, resource, mode, task, holder, base_blob, acquired_at, expires_at}
```

Git already supplies version identity, an audit log, rollback, and isolation, so prefer **git as the arbiter**
(blob/commit hash as `base_blob`) over inventing a versioning scheme — his own enforcement commit did exactly
this and its message is the principle: "correctness never depends on model output format."

## Protocol rules — each with the failure it prevents

1. **Reads never block, and non-zero exits from read-only commands are data, not death.** `grep` exits 1 on no
   match, `diff` on difference, `test` on false. This asymmetry is what makes enforcement survivable — a blunt
   "non-zero exit → task failed" turns successful reconnaissance into failures, which is the mechanism behind
   every stripped guardrail on this box.
2. **A mutate must present a live capability token.** The arbiter is the only issuer; no write without it.
3. **A mutate must match the range's current blob hash and its `expected` text.** Kills stale writes from an
   agent whose view predates someone else's edit.
4. **A successful write invalidates overlapping read claims.** Readers become stale and their next mutate is
   refused with STALE. Without this rule the whole thing is advisory.
5. **Claims expire (TTL), and expiry is a refused write, not a crash.** Deterministic, cheap, actionable — the
   "compile error" analogue. Prevents a dead holder wedging a range forever.
6. **A suspended parent narrows or releases overlapping claims and re-acquires with a version check on
   resume.** Otherwise it self-deadlocks (parent holds X, child needs X, parent waits on the child) and, worse,
   resumes with a message tape that predates the child's edits and writes over fresh work.
7. **One arbiter process = deadlock-free by construction.** A single mutex makes multi-resource acquisition
   atomic (all or nothing), so hold-and-wait cannot occur and canonical ordering discipline is unnecessary.
   Keep the arbiter single; distributing it reintroduces the classic problem.
8. **Plan-time check:** the orchestrator submits a task DAG with declared read/write sets; the arbiter orders
   overlapping writers or rejects with the cycle path. Static check for the schedule, dynamic check for the
   truth — declarations from an LLM are approximately right, never exactly right.
9. **Fairness is policy, not mechanism.** A slow writer holding a hot range starves a fast one, so expose
   `narrow` (function-level instead of file-level) and let the orchestrator reorder its DAG. Negotiation should
   be a tool call returning a few lines of JSON, never a conversation.

## The hard part: disjoint ranges in one file are not independent

Two writers on `[100,200)` and `[500,600)` look conflict-free until the first insert shifts every offset above
it and the second range's `base_blob` goes stale. Options, in the order to try them:

- **Rebase at commit** — apply bottom-up per file, recompute offsets above each insertion, refuse when drift
  cannot be proven. maps-nav already orders edits per file, so this is an extension, not a rewrite.
- **Serialize per file** — correct and simple, gives up exactly the parallelism you wanted.
- **Copy-on-write per worker** (worktree/overlay) — no conflicts by construction; costs a copy and a merge.

## Hardware resources

Measured on this rig, which is why the model should include them:

| measured failure | claim that prevents it |
|---|---|
| DFL brain evicted mid-nag | long-lived read claim on the model entry |
| GTT spill → 3.6 t/s cliff | write claim while weights load |
| desktop death when the 7700 XT filled | reserved read claim for the compositor |
| warm llama-swap server torn down | claim on the model with ttl > task duration |

A model handle is a hash of `(name, quant, device, ctx)` — the same "collapse it to a pointer" move his
hash-chain commit made for context. Two GPUs make parallel workers physically free; residency claims are the
only thing serializing them.

## Enforcement, or it is theatre

A checker is real only if the mutation path is exclusive. A worker with a shell can `sed -i` outside its
declared scope and no rule above notices.

- **Cheap (detect):** hash the scope before/after each shell call; any out-of-scope mutation = task failure,
  same guardrail family as the anti-yapping override. Produces telemetry about how often workers wander.
- **Strong (constrain):** run each worker against a scratch checkout (worktree/overlay), then land its diff
  through the single commit path with the version check. Costs a copy, buys real exclusivity.

Run the cheap one first; it tells you whether the strong one is worth the copy.

## How to know it was worth it

Three arms, one model, one task set: (A) bash grunt as at HEAD, (B) B + maps-nav navigation, (C) B + borrow
tokens with two workers on two GPUs. Metrics: prompt tokens per task, wall-clock, success rate, corrupted
writes, recovery cost. **Expect A to win on a 30-line fixture** — the deliverable is a *crossover point*
("above ~2k lines or ~10 files touched, B beats A by X% at equal success"), which is more useful than a
headline win and is the artifact neither Late nor MTPO has.

## What could still kill it

Declaration accuracy (mitigated, not solved, by the dynamic check); the shell bypass; model compliance (the
protocol must be tool-enforced, never prompt-enforced — assume a 2B forgets, and design so it does not matter);
and complexity creep — if the arbiter grows a network protocol or consensus, it has failed. If the crossover
measurement shows no win, keep bash+diff and drop the design.
