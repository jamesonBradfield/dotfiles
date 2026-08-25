# Training strategy: mix all disciplines for a general agent (2026-08-17)

Session detail behind the "train on everything, hold out per discipline" decision.
Established while the first train_gemma4.py run was live (203 examples, 9 disciplines).

## The question

"Did we make a mistake throwing the whole dataset at the model instead of by
discipline?" — i.e. should the 203 examples be split into per-discipline training runs?

## Conclusion: no — mix everything for a GENERAL agent

- The stated goal is a functional coding agent that drives the toolset. The core
  lesson is cross-discipline: recognize task → pick tool → emit well-formed
  tool_call → consume observation. That skeleton is learned BETTER from 9 diverse
  disciplines than from any one slice; the diversity is what makes it generalize.
- Per-discipline slices are too small to train on. Distribution at the time:

      core-tools        86   (42%)
      godot             37
      meta              20
      docs/research     18
      browser           13
      memory/lcm        12
      skills            11
      editor/lsp         4
      tool-introspection 2

  A "tool-introspection run" = 2 examples = memorizing two trajectories. Even
  godot (37) would under-fit format learning vs the 86 core-tools.

- When per-discipline training IS right: a SPECIALIST model for a specific
  deployment target (e.g. a godot-only agent). That's a separate retrain via
  `filter_dataset.py godot -o train_godot.jsonl`, not the default.

## The discipline tag's real job: EVAL, not training

The first run's real gap was not the mixing — it was measurement. No held-out set,
loss-only logging → nothing measurable until the final save. For run #2:

- Stratify a ~10% holdout ACROSS disciplines (so every discipline is represented in
  eval, including the small ones).
- Train on the rest; score the final adapter per discipline. That answers "where did
  it stick, where didn't it" — the useful question the discipline taxonomy exists for.

## Misc facts from the live run (context for future runs)

- 156 total steps (num_train_epochs=6 × ~26 steps/epoch at batch 1 / grad-accum 8).
- Loss ~2.79 flat across steps 1-2 while LR ramps (10% warmup) = sane start, not a
  plateau.
- Step-1 timing is warmup-dominated (7:43 on this box) — the ETA shown at step 1
  (~20 h) is wildly pessimistic; judge the rate after steps 2-3.
- Measured steady-state (same run): ~328 s/it at step 7 (46:41 elapsed) — the rate
  settles only slightly below step 1, NOT an order of magnitude. 156 steps ≈ 13.5 h
  is the credible number for this config (QLoRA 8B r=16, seq 8192, batch 1, 7700 XT).
- Epoch guidance for ~200-example datasets: prefer 2-3 epochs (52-78 steps ≈ 4.7-7 h).
  LoRA on an IT base converges fast; 6 epochs risks memorizing mined trajectories.
  Overfit is SILENT here (no held-out eval in train_gemma4.py) — underfit is
  recoverable (loss still falling at run end → re-run with +1 epoch), overfit is not
  visible without an eval set.
- Loss rising during LR warmup (~first 15 steps, up to ~3.5 here) is normal; it falls
  after LR peaks.
