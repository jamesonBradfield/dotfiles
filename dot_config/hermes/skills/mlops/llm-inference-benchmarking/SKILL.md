---
name: llm-inference-benchmarking
description: Benchmark local LLM tps + tune process priorities (Windows).
---

# LLM Inference Benchmarking & Process Tuning

For "how much tps can we get on <hardware>" questions, engine benchmark sessions, and Process Lasso / priority recipes for inference processes on this user's Windows rig.

## Workflow

1. Identify hardware + engine ON THE MACHINE first, before any web search.
   - "5900xt" on this box = AMD Ryzen 9 5900XT CPU (16C/32T Zen 3, AVX2, NO AVX-512) — NOT a GPU. The GPU is RX 7700 XT (ROCm, irrelevant to CPU engines).
   - `which <engine>` + `--help` / `--version`. The user's tools are usually already installed (cargo/scoop). Never assume an engine name is a HuggingFace model — check the local install first (this was a real miss: "oxibonsai" is a local Rust binary, not an HF model).
2. Engine capability: use the engine's built-in benchmark command (e.g. `oxibonsai benchmark`) for the SYNTHETIC kernel ceiling, but report real decode tps — the synthetic number is never achievable end-to-end (181 t/s kernel vs 2.7 t/s real in the oxibonsai case).
3. Real run needs a tokenizer. Verify tokenizer vocab matches the model's tensor vocab: watch for "vocab_size mismatch" warnings; tokenizer.json `model.vocab` count + `added_tokens` should equal the model's tensor_vocab. Run 3-4x for a stable number (temperature 0).
4. Measure CPU utilization DURING decode: PowerShell `Get-Counter '\Process(<name>*)\% Processor Time'` — 100% = one core fully busy, N*100% = all N logical cores busy. Use scripts/cpu_usage_sample.ps1.
   - Launch the run with terminal(background=true), then sample in a follow-up call. Sampling after the process exits returns 0 and proves nothing.
5. Determine the engine's threading model from SOURCE, don't guess: cargo registry src at C:\Users\mcraf\scoop\apps\rustup\current\.cargo\registry\src\index.crates.io-1949cf8c6b5b557f\<crate>-<ver>\src\. Grep for available_parallelism / rayon / par_iter.
   - PITFALL: engine "pool" sizes (e.g. available_parallelism().min(4)) are often REPLICA concurrency pools, not per-forward-pass threads. Read what the pool actually gates before concluding threading.
6. Diagnose engine-bound vs scheduler-bound: if priority/affinity changes don't move tps, the workload is compute/kernel-bound — Process Lasso then plays PROTECTION, not acceleration. Report the ceiling honestly instead of promising tuning gains.

## Process Lasso recipe (this rig, compute-bound CPU inference)
- High priority + ProBalance exclusion (never get throttled)
- High I/O priority (big mmap'd weight files)
- Bitsum Highest Performance power profile (kills core parking)
- NO affinity restriction for Rayon-based engines — they want all logical CPUs; restricting shaves tps
- Name-based rules (processName: oxibonsai.exe) cover CLI and serve invocations alike
- The ruleset JSON is exportable from Process Lasso — ask the user to paste it if the exact config matters

## Windows/MSYS pitfalls
- Windows-native binaries fail on /c/... MSYS-style paths ("os error 3") — pass C:/... paths
- PowerShell via bash: $ variables get eaten by bash — single-quote the whole -Command, or better write a .ps1 file and run with `powershell -File`
- Foreground terminal refuses '&' backgrounding — use background=true for the run, then a separate call for the sampler

## Support files
- references/oxibonsai-bonsai8b.md — oxibonsai engine + Bonsai-8B Q1_0 specifics: measured numbers, kernel source map, model/tokenizer paths, Process Lasso ruleset.
- scripts/cpu_usage_sample.ps1 — sample % Processor Time of a named process for N seconds; prints avg/max and per-core percent.
