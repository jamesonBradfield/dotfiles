---
name: cpu-llm-inference-tuning
description: Tune CPU inference tps (OxiBonsai) and Process Lasso.
---

# CPU LLM Inference Tuning (Windows + Process Lasso)

Measure first, tune second, and hand the user a live process to grab in Process Lasso.

## Trigger
- User asks "how much tps can X get on my CPU" where X is a local inference tool (OxiBonsai, llama.cpp CPU builds).
- User wants a Process Lasso recipe (which process, priority, affinity) for an inference binary.

## Golden rules
1. **User-named tools are usually LOCAL CLIs, not HF models.** Before assuming a name is a HuggingFace repo, run `which <name>` and check `--help`. (OxiBonsai is a Rust binary, not a model — user corrected this 3x in one session.)
2. **Windows-native binaries invoked from git-bash need Windows paths.** MSYS `/c/...` paths fail with "memory mapping failed: The system cannot find the path specified (os error 3)". Use `C:/...` or `C:\...`.
3. **A missing tokenizer invalidates the benchmark.** If the engine can't find tokenizer.json it silently falls back to raw token IDs and prompt_len=1 — garbage output and meaningless tps. Pass `--tokenizer <path>` explicitly or run the engine's tokenizer download command.
4. **Kernel benchmark != real tps.** Run the built-in `benchmark` (synthetic, no weights) for the ceiling, then run the REAL model for the honest number. On Zen 3 expect the AVX2+FMA tier (256-bit) — no AVX-512 on consumer Zen 3.

## Speculative decoding (drafters): measure plain vs drafted BEFORE wiring in
- A drafter is NOT a free speedup. Bonsai-27B-Q1_0's dspark drafter was a NET LOSS on the RX 7700 XT: 13.7 t/s with drafter vs 46.4 t/s plain, and ~18GB RAM + all 12GB VRAM vs ~7GB VRAM / ~0 RAM plain @32k. Accept rate alone (82%!) does not predict the net win.
- Memory-blowup signature in the server load log: `draft-dspark: raising draft ctx n_batch 2048 -> <full-ctx> (full-context staging + block)`. Staging buffers scale with context (~n_capture_layers x n_embd x ctx x 4B x 2), so a big `-c` turns a 5GB setup into a 30GB one. Read the load log's staging/offload lines before judging memory; check tasklist WorkingSet + VRAM, not just /health.
- Drafters are fork-specific packings. A drafter GGUF from one fork (PrismML "dspark" arch: `markov_head_a/b`, `confidence_head`, `log_snr_fc1/fc2` tensors, `dspark.dspark.*` metadata) will NOT load in another fork's dspark code (rocmfpx/DSV4: `markov_w1/w2` + `conf_proj`, no log-SNR conditioning). Check the GGUF arch string + tensor names + the spec-type list in the binary before assuming compatibility.
- When a fork's release page ships prebuilt binaries, GRAB THOSE instead of rebuilding local forks (user preference, stated twice). PrismML-Eng/llama.cpp releases include `llama-bin-win-hip-radeon-x64.zip` (Windows HIP, dspark-capable) plus win-cpu/vulkan and linux rocm tarballs.

## Workflow
1. `which <tool>`; read `--help` for subcommands (most engines ship `benchmark`, `info`, `run`, `serve`).
2. `info -m <model>` for arch/quant (Windows path!). Note benign warnings (e.g. vocab metadata vs tensor mismatch).
3. `benchmark --tokens 200 --warmup 20` -> kernel ceiling tps.
4. Real run: `run -m <model> --tokenizer <tk.json> -p "<prompt>" --max-tokens 400 --temperature 0.0` **in the background** (notify_on_complete) — the user tunes Process Lasso LIVE against it. 400 tokens ≈ 3 min at 2-3 t/s: enough time to grab the process.
5. Hand over immediately: process name + PID + recommended Process Lasso settings (below).
6. A/B affinity variants across runs; compare final tps, not mid-run numbers.

## Process Lasso recipe (user's rig: Ryzen 9 5900XT, 16C/32T Zen 3)
- Process to configure: the inference binary itself (e.g. oxibonsai.exe).
- CPU Priority: High. I/O Priority: High (model load/mmap).
- Affinity: All CPUs (32) first; if tps flat, test 16 physical cores (0-15).
- Power Profile -> Bitsum Highest Performance (un-parks cores).
- Windows Defender exclusion for the mmap'd GGUF — real-time scan of first-touched pages stutters inference (looks like slow tps).
- Default objective: BALANCED (user runs llama-swap + Hermes concurrently). Max-raw only for pure benchmark runs.

## Pitfalls
- `rtk` token-saving tool prints `[rtk] /!\ No hook installed` noise — filter with `grep -v rtk`.
- Engines may log "uploading weights to GPU" even when running the CPU SIMD tier — check the kernel dispatch line for the truth.
- MSYS bash `/tmp` and Windows python `/tmp` point to DIFFERENT directories — don't write a file in one and read it in the other.
- Mark tuning results as measured vs planned — don't report an A/B winner that wasn't actually run.
- Binary feature-detection: `grep -a` on exe/dll for a feature string is UNRELIABLE. Release builds materialize short literals as x86 immediates (`mov rax, "draft-df"` + `mov [rbp-0x38], "lash"`), so "draft-dspark" greps 0 even when compiled in. Decisive test = run the binary with the flag and read the log.
- CMake GLOB staleness: llama.cpp forks glob `src/models/*.cpp`; adding a model .cpp does NOT re-glob an existing build dir, so a rebuilt binary silently lacks the new arch while the source has it. Re-run `cmake -S . -B <build>` (re-globs) before `cmake --build`, then verify by RUNNING, not grepping.
- From git-bash, `cmd //c "script.bat"` drops into an interactive prompt on some MSYS setups — use `cmd.exe /c` (single slash) or a wrapper .cmd file. The rtk hook can also fail curl `-o` file writes; python urllib download is the workaround.

See references/oxibonsai.md for OxiBonsai-specific detail (paths, measured baselines, quant families).
See references/bonsai-27b-dspark.md for the Bonsai-27B + dspark drafter session: measured numbers, PrismML release assets, llama-swap entry, launcher bat pattern.
