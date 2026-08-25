# Bonsai-27B-Q1_0 + dspark drafter on RX 7700 XT (2026-08-14)

Goal: "a coding model that can do shit" via llama-swap. Result: Bonsai-27B-Q1_0 PLAIN
(no drafter) is the keeper; the dspark drafter is a net loss on this card.

## Final wiring (what works)
- Binary: PrismML-Eng/llama.cpp prebuilt `llama-bin-win-hip-radeon-x64.zip` from release
  `prism-b9599-9ca265a` (2026-08-01), extracted to `C:/AI/llama-prism/`. This is the ONLY
  local build with the `dspark` arch + `draft-dspark` spec-type compiled in (rocmfpx and
  rotorquant builds have qwen35 but no dspark; rocmfpx source has it but its build lacks it).
- Models: `F:/models/Bonsai-27B-Q1_0.gguf` (arch qwen35, ftype 40 = MOSTLY_Q1_0, 3.6GB)
  and `F:/models/Bonsai-27B-dspark-Q4_1.gguf` (arch dspark, 6 blocks, embd 5120, block_size 4).
- Launch (launcher bat `C:/AI/llama-prism/llama-swap-bonsai-launcher.bat` sets
  HIP_PATH/ROCM_PATH/ROCBLAS_TENSILE_LIBPATH for ROCm 7.1, then `%~dp0llama-server.exe %*`):
  ```
  llama-server -m F:/models/Bonsai-27B-Q1_0.gguf -ngl 99 -fa on -c 32768 -np 1
               --reasoning-budget 1024
  ```
- llama-swap entry id: `bonsai-27b` in ~/.config/llama-swap/config.yaml. Service restart
  needs admin shell: `net stop llama-swap && net start llama-swap` (no hot reload).
- Measured (plain, @32k): 46.4-46.9 t/s decode, 28 t/s prompt, ~7GB VRAM, ~0 RAM.
  Thinking model: with tiny max_tokens the visible content is EMPTY (all tokens go to
  reasoning_content) — needs generous max_tokens and/or `--reasoning-budget`; the budget
  flag is the right llama-swap default (1024).

## Why the dspark drafter was rejected (measured)
- With drafter: 13.7 t/s, 82% draft acceptance, ~18GB RAM + all 12GB VRAM at -c 32768.
- Log signature: `draft-dspark: raising draft ctx n_batch 2048 -> 32772 (full-context
  staging + block)` + `n_capture=5`. Staging buffers scale with context
  (5 layers x 5120 embd x ctx x 4B, main + draft sides). At -c 16384 it would halve,
  but that context is too small for Hermes (17.3k-token system prompt).
- Verdict: drafter was SLOWER and ate the machine. Plain model wins. Don't retry the
  drafter on this card unless the fork gets a cheaper staging path.

## Compatibility wall (why rocmfpx/rotorquant can't load the drafter)
- rocmfpx fork's dspark (charlie12345 PR #60, DSV4-oriented) expects: arch `dflash`,
  tensors `markov_w1/w2.weight` + `conf_proj`, metadata `dflash.dflash.target_layer_ids` /
  `dflash-draft.dflash.block_size`, DSV4 n_hc>1 path with sqrtsoftplus asserts.
- PrismML drafter GGUF uses: arch `dspark`, tensors `markov_head_a/b.weight`,
  `confidence_head.*`, `log_snr_fc1/fc2.*`, `hidden_norm.weight`, metadata
  `dspark.dspark.*` (target_layers=[61], block_size=4, mask_token_id=248319,
  log_snr_conditioning=True). The fork has NO log-SNR conditioning code at all.
- Result: `unknown model architecture: 'dspark'` on local builds; PrismML binaries only.

## Debugging techniques that paid off
- Binary feature-detection: grep -a on exe/dll is unreliable (string literals compiled as
  x86 immediates, e.g. "draft-dflash" split across `mov rax, "draft-df"` + `mov [..], "lash"`).
  Runtime test (run with the flag, read the log) is the only truth.
- CMake GLOB staleness: `src/CMakeLists.txt` uses `file(GLOB LLAMA_MODELS_SOURCES
  "models/*.cpp")`; adding dflash.cpp did not re-glob the existing build-rdna3 dir, so the
  binary silently lacked the arch. Fix: `cmake -S . -B build-rdna3` (re-globs) then build.
- Dump GGUF metadata locally with the repo's gguf-py (C:/AI/llama/gguf-py): arch string,
  tensor names, dspark.dspark.* keys — settle compatibility questions without downloading.
- spd_*.bin files in F:/models (GGUF magic, 5 files) fail GGUFReader reshape -> corrupt
  or unknown-quant leftovers from another experiment; not needed for this setup.
- git-bash: `cmd //c "x.bat"` drops interactive; use `cmd.exe /c` or a wrapper .cmd.
  The rtk hook can fail curl -o writes; python urllib works.

## Files / state
- C:/AI/llama-prism/ — PrismML HIP build + `llama-swap-bonsai-launcher.bat`
- C:/AI/srv-bonsai-prism.log — drafter load log (staging evidence)
- ~/.config/llama-swap/config.yaml — `bonsai-27b` entry (comment documents the rejection)
- HF sources: prism-ml/Bonsai-27B-gguf (main + dspark-Q4_1 + mmproj),
  Danny-Dasilva/Bonsai-27B-antidoom-1bit-DSpark (README has the CUDA recipe:
  `-md <drafter> --spec-type draft-dspark --spec-draft-n-max 4 -ngl 999 -ngld 999`),
  PrismML-Eng/Bonsai-demo (AGENTS.md + SPECULATIVE.md: drafter needs block_size==n_max,
  disables prompt-cache reuse, single slot, re-prefills every request).
