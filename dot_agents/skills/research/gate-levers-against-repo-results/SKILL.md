---
name: gate-levers-against-repo-results
description: Grep a repo's results/ for every candidate lever first.
---

# Gate every proposed lever against the repo's own results first

When asked to find *new* levers in a project that already has a results corpus, run
`grep -rl <term> <repo>/results/` and `grep -n <term> <repo>/docs/quirks.md` for EVERY
candidate term before it enters the report.

## Why

Two consecutive delegates were fired on the spark-v320-bench project to find untested
llama.cpp HIP/gfx900 throughput levers. Both failed identically:

- One re-proposed `GGML_VEGA_FUSE_MULTI_COL=1` as "a new untested lever". It had been
  measured weeks earlier as a **0.4025x confirmed regression** (`results/fusion-assert-ab.json`,
  documented in `results/convert-share-audit.md`).
- Both claimed to have read the repo while producing zero grep hits against `results/`.

The failure mode is not carelessness — it is that the repo's own summary tables describe
*time shares* ("dequant is 18.36%") without describing the *mechanism* you are about to
propose. So a lever reads as novel even when it is closed, because the write-up you read
mentions the kernel and not the lever.

## How to apply

1. Build the candidate list first, from source.
2. Grep each candidate against `results/`, the quirks file, AND the root `*.md` files.
   Root-level `*.md` catches findings that never made it into `results/`.
3. A candidate that hits is **not a finding**. Either drop it or reframe it as a
   correction with a citation.
4. Report the gate explicitly. State which terms were checked and that they returned zero,
   so the parent can audit the claim cheaply.
5. Sanity-check the inverse: grep one known-closed lever and confirm it DOES hit. A sweep
   that returns 0 for everything means the grep is broken, not that the repo is empty.

## Distinguish transcription from inference

Label source-read facts as TRANSCRIBED and conclusions drawn from them as SYNTHESISED.
Delegated audits in this project repeatedly failed by promoting an inference to a headline
and then reasoning from it anyway — twice while it was flagged UNVERIFIED.

## Query the primary artifact, don't take summaries on trust

The repo's SQLite profiler traces carry `workgroup_size_x/y/z` and `grid_size_x/y/z`. When
a results doc claims a kernel is a bottleneck, query the trace for its actual launch
geometry before proposing a launch-config lever. In this case that surfaced the single
largest finding (three kernels launched at 32 threads = half a wave64, 26.54% of GPU time)
which no results file mentioned, because every existing write-up described only the
kernel's *time share*.