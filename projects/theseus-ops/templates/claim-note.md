---
title: "A closure predicate that only checks for a marker pays for format mimicry"
status: verified
claim_id: closures-pay-format-mimicry
instrument: harness/terminate.py profile=verdict
population: "results/base_pretrained_413/baseX.jsonl, 413 rows, card2, cap 2048"
date: 2026-11-19
seed: n/a
verdict: pass
---

The 413-row closure predicate accepted any row with a close marker, a non-empty
answer, and no cap. A pretrained base satisfied it 181 times (43.8%) while
faking the format: 72 of those rows carry more than one `</think>` because the
model answers, then invents further conversations until EOS. One row has 1,016
markers. Requiring a single marker drops the arm to 109 (26.4%).

Every arm that reasons is unaffected: ORPO 366, SFT 351, v3 390, moved by at
most one row each.

## Links

- sharpens::[[wall-verdict-rule-locked]]
- refutes::[[base-closes-84-percent]]
- uses::[[harness-one-classifier-one-budget]]
- measured-by::[[base-pretrained-413-arm]]
