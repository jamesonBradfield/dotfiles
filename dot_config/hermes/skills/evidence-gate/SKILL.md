---
name: evidence-gate
description: Use when a state question, measurement or completion claim needs proof from artifacts; also when rival explanations fit one observation or a knob is unmeasured.
version: 0.1.0
author: Hermes
license: MIT
metadata:
  hermes:
    tags: [Evidence, Verification, State, Decisions]
---

# Evidence Gate

Evidence before claims, from live artifacts in the current turn.
The generic gate is `verification-before-completion`; this skill adds the state-rederive and rival-test rules tuned to this box.
Formatting, hand-back, and environment rules live in the SOUL block and `USER.md`, not here.

## When to Use

- A state question: what exists, what ran, what is done, what numbers we have.
- A measurement or completion claim is about to be made.
- Two explanations fit the same observation and he asks which is true.
- A number depends on a knob nobody has measured.
- A compacted summary, status line, or agent report is the only source for a claim.

## Procedure

1. **Re-derive state.** Answer from artifacts in this turn: `ls`, `git status`, `wc`, `grep`, command output. Completion: every count or status has a command beside it.
2. **Measure before proposing.** Read the live state before an architecture opinion. Completion: one command output bears on the recommendation.
3. **Name the rival.** For a causal claim, state the alternative explanation and the observation that separates them. Completion: rival and discriminating test named before the result is believed.
4. **Mark unmeasured knobs unknown.** Say the direction is unmeasured; do not name a candidate value before a run. Completion: no unmeasured value appears as a recommendation.
5. **Quote raw output.** Command plus full output; exit codes, `Up`, `ok`, and handoff notes describe the reporting layer. Completion: each claim cites what the tool printed.
6. **Report in four lines.** What changed, what the tool output proved, what is still open, the single next decision. Completion: one decision at most, with the cost of each branch.

## Evidence

Load `references/evidence.md` when asked why a rule exists or the same symptom returns.

## Verification

Reread the last message: every claim cites a tool output, at most one decision is left open, and a reader knows what changed and what happens next.
