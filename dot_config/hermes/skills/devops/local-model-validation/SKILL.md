---
name: local-model-validation
description: "Validate a local model/workload config by measurement."
---

# Validating a local model or serving config on this box

Use when choosing a model, quant, backend, device assignment or context size for a real workload (chat, coding, RAG extraction, batch), or when a third party (blog, HF card, another AI) claims a number. This user judges by measurement; he forwards outside claims expecting adjudication against real numbers, not deference.

Rig reference (measured facts live in the user-owned skills `local-rag-stack` (per-model/per-format numbers, contamination lesson) and `cachyos-gpu-fan-control`; read those before re-deriving anything): RX 7700 XT 12GB (Vulkan0, display card), Instinct MI25 16GB (Vulkan1), CachyOS, llama.cpp Vulkan b10705.

## Procedure

1. **State the question as a number.** "Fastest 27B config", "does model X extract cleanly", "does backend Y win" — else the run produces trivia.
2. **Fit first (free):** `llmbench fit <model.gguf>`. Usable VRAM ≈ **10.2 GiB** (7700 XT with desktop live) / **15.4 GiB** (MI25); add ~**1.5 GiB** for KV+buffers. Anything that does not fit its card must go dual-GPU or to the MI25.
3. **Clear the decks:** llama-swap keeps spawned models resident for their ttl. Bench/serve a second instance while one is resident and you get GTT spill: throughput collapses (e.g. 70 → 3.6 t/s) with ZERO errors or warnings. `kill $(pgrep -x llama-server)` before any solo bench; `llmbench` does this by default (`--no-kill` to skip). Sub-4 t/s on a model that size = spill signature, not a real number.
4. **Run it:** `llmbench bench <model.gguf> [--devices v0 v1 both] [--mtp] [--tag name]`. It auto-selects configs by fit, runs llama-bench with 5 reps, and appends to `~/benchmarks/results.csv`; per-run JSON feeds `~/benchmarks/plot.py` (SVG chart). `llmbench list` shows history.
5. **MTP/spec decode cannot go through llama-bench** — embedded or sidecar heads need the server path: `llama-server --spec-type draft-mtp` (`llmbench --mtp` wraps this). Always read the "draft acceptance" line from the log; a flag that raises acceptance but lowers t/s is a loss.
6. **Report**: table of configs with device, quant, ctx, t/s (min-max over reps); state the winner and the failure modes. No adjectives.
7. **Retest anything surprising** before it becomes a conclusion. Dual-GPU configs show 2.5x run-to-run spread, so single reps are noise both ways.

## Rules that keep results honest

- **Never place >10.5 GB on the 7700 XT while the desktop runs**: framebuffer pin fails (-12) and hyprland is evicted (looks like a desktop crash). Big models: MI25 solo, dual-GPU, or bench from a TTY.
- **Device arguments are NAMES, not indices**, in this build: `-dev Vulkan0,Vulkan1`. Numeric indices are rejected outright (`invalid device: 0`). Enumerate with `llama-cli --list-devices`.
- **Context ceiling is found by probing, not assuming**: raise `-c` and watch `/sys/class/drm/cardN/device/mem_info_gtt_used` — it must stay ~0.00 GiB; any steady GTT use means host-RAM spill over PCIe and a dead config. Re-check after raising context, since KV grows with it.
- **Contamination is the default failure mode of this rig's benchmarks.** Before believing a collapse (ctx cliff, sudden 3 t/s), check for a second resident model and for a llama-bench run that overlapped a previous one; the earlier "64k ctx cliff" on Tiel was exactly this and the config was later measured fine at 131k.
- **Hybrid/DeltaNet models (qwen35 family) have near-free KV**: huge contexts fit in flat VRAM, so do not cap their ctx on paper reasoning.
- **Fingerprint the artifact's baked chat template before comparing fine-tunes of the same family** (dump `tokenizer.chat_template` from GGUF metadata without loading the model: `scripts/gguf-kv.py`, also at ~/benchmarks/gguf-dump-kv.py). House templates differ ~4x in size (17-29KB of jinja vs a 7.7KB plain one) and correlate with output-shape behaviour, so a template-baked model A/B'd against a plain one measures the template, not the weights. Isolate the weights with `llama-server --jinja --chat-template-file <dump.jinja>` and re-run.
- **Thinking-capable models need CoT disabled for structured-output work and a ONE-request smoke test before any long run** (content non-empty, `finish_reason=stop`): Qwen-family `--chat-template-kwargs '{"enable_thinking":false}'`, gpt-oss `{"reasoning_effort":"low"}`. Otherwise every call burns the token budget on reasoning and returns empty content — the failure looks like a broken pipeline, not a model setting.
- **Judge extraction/graph candidates by type discipline and edge count, not node count**: over-extraction adds junk (bare values, identifiers lifted from code examples), so diff the entity sets and spot-check entities unique to the winner before declaring it; more nodes with wrong types is a worse index.
- **When the user proposes a mechanism ("is it the template?"), build the cheap isolating experiment and run it** — same weights, one variable changed. That is the expected reply, not a discussion of the hypothesis.

## A/B a model against a live service (e.g. LightRAG extraction)

- Run a **second instance on a scratch workdir + port** with a copied `.env` overriding only `PORT` and `LLM_MODEL` (the working-dir `.env` is what the service reads); the production instance keeps serving on its own port.
- The candidate model id must exist in llama-swap `config.yaml` — services send the id verbatim and fail on unknown ids.
- Poll `/documents/status_counts` (done when `processed+failed == all` and busy/pending are 0). `/documents/track_status/<id>` can return an empty status immediately after scan — a poller that exits on "status != processing" kills the run at 0 min and yields meaningless data.
- Ingested inputs get archived to `inputs/__parsed__/` even by an aborted run; restore the files to the inputs ROOT before the next scan (scan is non-recursive).
- Kill scratch servers by scanning `/proc/*/cmdline`; `pgrep -f <name>` self-matches the grep and lies about what is running.

## Screening an unfamiliar artifact (before download)

When the user forwards an HF repo asking "can we run this / is this an exception", screen it first:
standard GGUF types only (fork types, NVFP4, MLX/safetensors and vLLM/Marlin formats cannot load
here), then fit (≤~14 GiB ⇒ MI25 solo is the target — anything needing a dual dense split is a bad
config on this rig), then what the format buys *on that card* (prefer MTP-bearing files; simple
ALU-cheap types on the MI25), then whether the card's numbers can transfer at all (CUDA/Blackwell/
Strix-Halo figures cannot). Full table: `references/model-artifact-screening.md`.

## Adjudicating outside claims (a blog, another AI, forum consensus)

The user forwards these expecting a verdict against local evidence, not agreement. Settlement order,
cheapest first:

- **A claim about code we have on disk is settled by grepping that code.** Quant bpw =
  `sizeof(block_<type>)` in `ggml-common.h` plus the type-traits row (`.blck_size`, `.type_size`) —
  e.g. `{ggml_half d; uint8_t qs[12];}` at block 32 is 14 B per 32 values = 3.5 bpw. A report that
  reaches a different bit-width through a different block size is wrong about the mechanism even when
  its arithmetic is internally consistent, and the fork's own comment usually states the intent
  outright.
- **Establish whether a format is a WEIGHT type or a KV-CACHE type before pricing it.** The source
  comments say which; quoting a KV-cache bpw as a model file's size is a category error, and the two
  families are described by different tables (`-ctk/-ctv` versus per-tensor weight types).
- **CLI syntax is settled by the binary, not the report**: `--help` for the flag list
  (comma-separated `--spec-type a,b` really is supported here) and `strings <libllama-common>` for
  flag names. "Proposed feature" claims are checkable the same way — if the syntax is in `--help`
  today, there is nothing to wait for.
- **A mechanism claim also has a precondition; test the precondition against this hardware first.**
  Advice born on a UMA/APU device, an RDNA3.5 coopmat part or a CUDA box does not transfer: both cards
  here report `uma: 0`, so a caveat that made a flag "untestable without a source patch" was simply
  inapplicable and the flag was directly testable. Likewise a code path that only runs when a request
  exceeds a SLOT cannot affect a pipeline whose proxy truncates to fit — check reachability before
  spending a cycle on it.
- **"Costs nothing measurable" / "no noticeable overhead" means unmeasured.** Ask which metric, then
  measure it here; for speculative decoding that is both the t/s cost AND whether output is identical
  to no-spec greedy.
- **Report in verdict language**: cite the file and line, or say plainly that the claim is unverified.
  Never restate an outside number as though it were ours.

## Card identity and power headroom (the card called "MI25" is a V320)

- **Identify the card from the SUBSYSTEM id, not the marketing name in `lspci`.** Device 0x6860 plus
  subsystem 0x0c35 = Radeon PRO V320 (vBIOS part 113-D0513500-N00); pci.ids lumps 0x6860 across
  MI25 / MI25x2 / V340 / V320, and the vBIOS part number (113-D051* family) says which board it is.
  Authoritative sources are the card itself — `vbios_version`, ROM strings, `amdvbflash -i`, and the
  PowerTuneTable; treat web BIOS collections as third-party uploads.
- **There is no "latest BIOS" to chase on Vega10** (firmware frozen years ago). What differs between
  the images people trade is the POWER PROFILE (110 / 170 / 220 / 264 W) and the WX9100 cross-flash
  buys display output + the onboard fan header + consumer-board boot compatibility — never throughput.
- **Probe for the power sensor by candidate name.** This card exposes `power1_input` and NOT
  `power1_average`; a sampler that filters on one hard-coded file returns zero rows and reads as "the
  card was idle".
- **Is the power cap binding?** Sample under real load for ~20 s. Cap pinned while
  `gpu_busy_percent` is ~95%+ and the top `pp_dpm_sclk` state is never selected and temps sit far from
  their limits = TABLE-limited, not thermally limited. Here `power1_cap` = `power1_cap_default` =
  `power1_cap_max` = 110 W, so hwmon can only lower it — raising it needs a pp_table edit (upp, or the
  `mi25-ppt-limit.sh` path) or a flash; there is no `echo` shortcut.
- **Decode insensitivity to power/clock on gfx900 is already measured** (110 W vs 170 W and a +36%
  clock: no decode gain — decode is access-bound). The untested axis is PREFILL, which is where a long
  extraction batch spends its wall clock; test that axis only, and say which one the number is.
- **Judge a cooling/enclosure change by a 30+ minute soak, not by "temps didn't rise".**
  `~/benchmarks/thermal-soak.py <minutes> <tag>` samples both cards every 10 s and prints the three
  verdicts: junction drift (first-10% vs last-10% mean — plateaued versus still climbing), percent of
  samples within 5% of the power cap (the binding detector), and the sclk-state distribution. Before
  promising a quiet box, check what is actually making noise — `lsblk -d -o NAME,ROTA` (rotational
  media) and the fan RPMs — because low-frequency hum is what blankets and baffles do not fix.

## Related

- Rig measurements/archives: user-owned `local-rag-stack` (llama-swap/LightRAG/per-format numbers) and `cachyos-gpu-fan-control` (GPU + fans).
- Kernel-side GPU enablement (MI25 BAR/PSP): `cachyos-kernel-rebuild`.
- Local fine-tuning feasibility (LoRA/QLoRA VRAM+RAM math, AMD tooling, what to train instead): `references/local-training-feasibility.md`.
- Picking an extraction engine, the chat-template confound, and graph-quality metrics: `references/extraction-model-selection.md`.
- If those skills need correcting, they are user-owned: recommend `hermes curator adopt <name>`, or patch them from a foreground session.
