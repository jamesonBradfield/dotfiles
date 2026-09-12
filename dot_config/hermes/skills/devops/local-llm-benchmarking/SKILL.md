---
name: local-llm-benchmarking
description: Use when benchmarking local LLM inference or quants.
---

# Local LLM benchmarking & quant evaluation (MI25 + 7700XT, CachyOS)

Use for any throughput measurement, quant-format comparison, patch validation, or "what should I run on
which card" question. Rig: gfx900 Instinct MI25 16GB (`Vulkan1`, display-less) + gfx1101 RX 7700 XT 12GB
(`Vulkan0`, display card). Models live on a spinning NTFS drive — loads are slow; keep campaigns resumable.

## Benchmark procedure

1. Kill resident backends first: `kill $(pgrep -x llama-server)`. llama-swap keeps spawned models
   resident for its ttl after last use; loading a second instance spills VRAM and decode collapses with
   ZERO errors. Signature: sub-4 t/s (or ~20x below expectation) on a model that comfortably fits.
2. Confirm the model LOADS before benching it. A published quant that fails to load is a findings item,
   not a benchmark row.
3. Use the engine build matched to the backend under test. For gfx900 that is the ROCmFPX fork Vulkan
   build (`cmake -B build-linux-vk -DGGML_VULKAN=ON -DGGML_HIP=OFF -DCMAKE_BUILD_TYPE=Release`); HIP on
   this card is dead and measured slower everywhere. Stock llama.cpp is the fallback.
4. Pass devices by NAME: `-dev Vulkan0,Vulkan1` (numeric indices are rejected by this build). `-ts` maps
   to that order.
5. Baseline runs: `-p 512 -n 128 -r 3`. Append every row to a CSV as you go and skip already-done
   combinations — long campaigns get interrupted and must resume without redoing.
   Write every row against ONE fixed column list (`csv.DictWriter(f, fieldnames=SCHEMA, restval="",
   extrasaction="ignore")`), never against the row's own keys: per-row fieldnames append columns the
   existing header does not declare, and every later read then maps values under the wrong names — a
   7-column header with 14-field rows reads back garbage with no error. If the existing file's header
   does not match the schema, RENAME it aside and start a fresh one; never append into it.
   A row is only usable if it carries provenance AND residency: model file + weight format, device,
   engine build, the flags that produced it (ctx, `-ctk/-ctv`, spec type and depth), the MEASURED depths
   (this build has no `-c` and derives ctx from p+n+d, so requested and measured depths differ), and peak
   VRAM + GTT. Sample residency DURING the run, not after it. See
   `references/results-schema-and-provenance.md`.
   The harness on this box is `llmbench` (`~/.local/bin/llmbench`, real file in `~/benchmarks/`), which
   writes `~/benchmarks/results.csv` in exactly this schema, refuses to run while a GPU pipeline is busy,
   and has a `--dry-run`. Extend it rather than hand-rolling another ad-hoc CSV — a dozen per-experiment
   CSVs with no shared schema is how the same format comparison gets re-measured from scratch.
6. Aggregate and compare in Python from the CSV. Never eyeball deltas across separate terminal outputs.

## Hypothesis-first campaigns (standing convention for this user)

Every test starts with a stated hypothesis, and the statement travels with the data:

- Format: `<model> <quant> was <N> t/s on <card>, but fails as/in <qualitative way>; TESTING <variant>
  to find whether <outcome>`. Name the measurement that would REFUTE it in the same breath - a
  hypothesis with no refutation condition is a wish.
- Carry it into the row (`hypothesis` column) so the results table self-documents why each run exists and
  a later "what did we learn" pass is grounded in rows rather than recollection.
- Keep pending tests in a queue file (JSONL: id, priority, model, format, device, flags, hypothesis,
  predicts, refuted_if, est_gpu_min, prereq, status) rather than deciding ad hoc, and estimate GPU-minutes
  per entry and per window.
- **A conclusion measured at one prompt DEPTH is not evidence at another.** Prefill moved ~4x between 512
  and 6144 prompt tokens on this rig, so a set of lever sweeps recorded only at pp512 could not be cited
  for extraction-shaped work and had to be re-run at its real depth. Bench at the depth the workload
  actually runs (`-p 6144 -n 128` for extraction), and re-bench older conclusions before building on them.

## Adopting a configuration (judging discipline)

- **Judge mechanically, never by the model's own opinion.** A candidate must beat the incumbent by more
  than the noise band AND reproduce on a second run, or it is noise - identical configs have swung
  20.84 -> 35.80 t/s on short samples here.
- **Never let speed alone win.** Pair throughput with a quality proxy (extraction node/edge counts on a
  fixed doc set; the server log's format-error and truncation rate). A published draft head advertised 83%
  and measured 16.7% on the real workload.
- **If a local model drives the search**, keep it in a narrow JSON-contract role (propose ONE experiment
  from a whitelist, or summarise a table it did not produce). It must not see the objective function, must
  not judge its own family, and must never grade its own proposal.
- **Propose, never adopt.** Persistent config changes (rig scripts, service flags) are written up as a
  proposal for the user to accept, per the Ask-First gate.

## Validating a patch (A/B)

- Build each variant in its OWN build dir (e.g. build-linux-vk vs build-arith-vk). Never rebuild over a
  binary a running campaign is still using — every later row would silently mix variants.
- Interleave variants per (file, device) and record a `variant` column.
- Include files whose code path the patch does NOT touch. Those rows are a built-in null control that
  establishes the noise band; a delta inside that band is not a result. (Real split: patched files -45%,
  null-control files 0-4%.)
- A measured negative result is a deliverable: write it down (rule + magnitude + why) so the next session
  does not re-attempt it. A regression should be left uncommitted, not shipped.

## Reading a result (bottleneck classification)

- `effective GB/s = file_bytes x t/s`. Near the card's practical peak => bandwidth-bound. Far below =>
  dequant/compute-bound, so a smaller file will NOT be proportionally faster (per-byte decode cost and file
  size cancel out). Far ABOVE peak on an MoE => only active experts stream and the card idles between
  kernels: a per-step fixed cost that only amortization (speculation, batching) can reduce.
- Sub-4 t/s on a model that comfortably fits is a spill signature, not a result.
- Non-monotonic cost across quant widths (3-bit slower than both its 2-bit and 6-bit neighbours,
  reproducible across models) is access-pattern cost, not bandwidth: no flag fixes it, substitute the format.
- Before declaring a hardware ceiling, check two things: whether the card is power/clock-starved rather than
  slow, and whether unported upstream work already targets the same weakness.
  `references/gfx900-model-selection.md` carries both checklists.

## Pitfalls

- `pgrep -f <name>` / `pkill -f <name>` match the invoking shell's own command line. A wait loop like
  `while pgrep -f script.py; do sleep 5; done` never exits, and status checks report false "still
  running". Use the bracket idiom `pgrep -f '[s]cript.py'`, or `-x` against the exact binary name.
- Never chain background jobs on PIDs (`while kill -0 <pid>; do ...`): a recycled PID makes `kill -0`
  succeed forever, so the queued stage never starts and the GPU sits idle with no error anywhere. Run the
  stages sequentially in one shell, or wait on a sentinel/exit-code file.
- Correctness/parity checks: compare raw `/v1/completions` text, not chat `message.content`. Reasoning or
  chat-templated models can return empty content, so "both empty → identical" is a FALSE PASS. Require
  non-empty text before claiming agreement, and say plainly when a check was inconclusive.
- Never load >10.5GB onto the display card while the desktop is up: the framebuffer pin fails (-12) and
  the compositor dies. Bias `-ts` toward the non-display card, or bench headless.
- Speculative decoding: ALWAYS set the draft depth explicitly to 3-5; never trust an engine default.
  Defaults differ per engine and can be actively harmful — the ROCmFPX fork ships
  `--spec-draft-n-max 16`, and per-position acceptance decays to zero within ~5 positions, so ~11 of every
  16 drafted tokens are pure waste (16 -> 26.2 t/s vs 3 -> 66.3 on an 18GB MoE dual-GPU; a stock
  llama.cpp 35B-A3B fell from ~75 to ~29.7 when raised to 6). Cap depth at the point measured acceptance
  dies. Where a fork offers adaptive drafting that follows measured acceptance (`--spec-draft-adaptive`),
  prefer it to any fixed deep n.
- The speculation win is architecture-dependent: large on step-bound MoE (~2.1x) and marginal on dense
  (~+9%), because a dense verify pass costs in proportion to the tokens it verifies.
- External draft models are a dead end in practice: a foreign 2B distillation scored 0.00000 acceptance,
  a requantized 1-bit copy of the target 0.039, and a same-family 9B IQ1_M reached ~2.5 mean length
  (58 t/s vs 75 for the target's own embedded MTP head). A draft must also share the exact tokenizer —
  a wrong-vocab draft silently yields zero acceptance (check token IDs with `llama-tokenize` first).
  A published, purpose-trained EAGLE3 head for the exact target family is no exception: 16.7% acceptance
  on real extraction prompts against the 83% its card claims for its own training domain, mean accepted
  length 1.50, and a 44-46% net SLOWDOWN — byte-identical whether the draft sat on the target's card or
  the other one, because the cost is the target's verify pass, not the drafter's. Acceptance is
  task-specific: measure it on YOUR prompts and treat any published rate as a claim about its own domain.
  Before writing any drafter off, confirm the probe actually generates tokens — a chat-templated probe can
  make a model emit end-of-turn immediately, which logs `#gen drafts = 0` and makes a working spec head
  look dead.
- Per-card model and format choices are NOT interchangeable; the ranking inverts between cards.
  Read references/gfx900-model-selection.md before recommending a quant.
- A pass-through flag for extra engine args must take ONE quoted string (`--extra "-ctk q8_0 -ctv q8_0"`)
  and be shlex-split. `nargs="*"` silently swallows every token starting with `-`, so the exact flags a
  row needs for provenance (kv types, spec type) can never be passed through it.
- Parse rates from bench JSON matching the depths you ASKED for. A hardcoded `n_gen == 64` / `n_prompt
  == 32` filter yields an empty list at any other depth, surfacing as a missing row or a
  ZeroDivisionError rather than a wrong number.
- Attribute the engine by running the sibling `llama-server --version` (or hashing the binary) when
  `llama-bench --version` prints usage instead of a version. An unattributed row is worthless when two
  engines disagree about which formats can even load.
- Fit arithmetic must not mix units: file sizes arrive as decimal GB (`bytes/1e9`) while VRAM budgets are
  GiB, and comparing them directly understates the requirement by ~7%. A gate that errs in either
  direction is worse than no gate - convert once (`bytes/2**30`) and keep one unit per comparison.
- Predict KV from metadata only WITH the hybrid correction: an arch declaring
  `<arch>.full_attention_interval = N` keeps a growing KV cache on just 1 block in N (the rest are
  Gated-DeltaNet / linear). Charging every block over-counts by ~N (84 KB/token computed vs ~27 measured
  on a 35B-A3B hybrid) - exactly the optimistic gate that waves a spill through. Partial indexes into
  `/proc/mounts` are the same class of quiet bug: `[0]` device, `[1]` mount point, `[2]` fstype.

## References

- `references/gfx900-model-selection.md` — measured per-card model+format table, the MoE-vs-dense rule,
  dual-GPU rules, MTP and long-context notes, a pre-bench checklist, plus measured dead ends, hardware
  power/clock limits with the starvation test, unported upstream levers, and GGUF artifact checks.
- `references/results-schema-and-provenance.md` — the bench row schema, sampling residency during a run,
  the busy-pipeline guard, dry-run verification, and engine/format attribution.
