# The bench harness (`llmbench`) and the overnight session formats

## Harness contract

- Tool: `~/benchmarks/llmbench` (symlinked to `~/.local/bin/llmbench`). Results DB: `~/benchmarks/results.csv`.
- **Fixed 28-column SCHEMA, written at measurement time.** Key columns: `format`, `device`,
  `prompt_n`/`gen_n`/`depth_n`, `ctx`, `kv_k`/`kv_v`, `spec`, `acceptance`, `vram_max_gib`/`gtt_max_gib`,
  `engine`, `flags`. Never derive `fieldnames` from a row's own keys - that is what produced the
  7-column-header / 14-field-row corruption and silently broke `list`. A header that does not match
  SCHEMA causes the old DB to be rotated to `results.csv.pre-schema-<ts>` on the next write.
- `--extra` takes ONE quoted string (`--extra "-ctk q8_0 -ctv q8_0 --spec-type draft-mtp"`); with
  `nargs="*"` any flag starting with `-` is swallowed and never parses.
- Extraction profile is `--p 6144 --n 128` (real prompt depth). `--p 512` overstates decode ~4x here.
- Spec runs (`--mtp`) go through llama-server on **port 8093** - 8095-8099 belong to the extraction rig
  and 8096 is the embed server. The probe uses raw `/completion` + a forced JSON continuation and reads
  the API's own timings; a chat-templated probe can make a model emit end-of-turn with 0 tokens.
- `--dry-run` prints the row and touches nothing - the only way to validate a bench change while the
  GPUs are busy.
- **Busy guard:** refuses to bench while the reindex pipeline is busy (`--force` overrides). Benching
  beside a resident extractor spills into GTT and yields garbage with no error anywhere.
- Engine auto-select: fork build for ROCMFP*/ROCMFP4 files (stock cannot load them), else stock.
  `llama-bench` here has no `--version` (prints usage), so attribution uses the sibling
  `llama-server --version` and falls back to a binary hash.
- Residency is sampled by a background thread **during** the run, recording maxima. Post-run VRAM reads
  prove nothing: llama-bench frees the model before it exits.

## Why the wide rows exist (each cost a wrong conclusion)

- card x format dominates: same file, 34.02 t/s on the MI25 vs 97.59 on the 7700XT.
- A 12.0 GiB card carrying 1.56 GiB in GTT ran at **73% of its benched rate** with nothing in any log.
- Missing flags/depth is how a comparison becomes meaningless (EAGLE3: 83% claimed acceptance vs 16.7%
  measured, -45% t/s).

## Session formats (agreed shape, not yet built)

**A - coverage sweep.** Timer inside a timebox (e.g. 01:00), only if: no resident llama-server,
reindex pipeline not busy, disk free, no lock file. Selection pools in order: new arrivals, a RANDOM
sample of not-yet-benched files (without this only new files ever get tested and the format x card
table keeps holes), one re-confirm of a previous champion. Hard stop at window end, hand the box back
clean (benches killed, llama-swap state restored, VRAM/GTT released). Output: rows + a summary in
`~/benchmarks/sessions/<date>.md` that calls out rows contradicting an earlier measurement.

**B - "ruthless optimizer" loop.** PROPOSE (resident small model, thinking off, whitelisted flag space,
must state a predicted effect) -> RUN -> JUDGE mechanically -> KEEP winners -> WRITE a summary from the
recorded table only. Non-negotiable rules: a win must beat the incumbent by >3% AND reproduce on a
second run (28-token probes swung 20.84 -> 35.80 t/s on identical config); the objective must include a
quality proxy (extraction node/edge counts on a fixed doc set + format-error/truncation rate), because a
pure-t/s judge would have adopted EAGLE3; end of session reverts to champion - persistent rig config
changes need the user's sign-off; caps on GPU-hours, and no downloads, no requantisation, no
kernel/power/fan changes.

Mechanically: a systemd user timer driving a SESSION SCRIPT (must survive the terminal closing), with the
LLM confined to two HTTP calls (propose, summarise); Hermes cron only for the morning report. State in
files: `results.csv`, `champions.csv`, `sessions/<date>.md`, `/tmp/bench-session.lock`.
