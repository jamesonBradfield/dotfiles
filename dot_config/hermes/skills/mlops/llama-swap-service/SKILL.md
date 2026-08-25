---
name: llama-swap-service
description: Use when managing the llama-swap proxy service on Windows.
version: 1.0.0
license: MIT
platforms: [windows]
metadata:
  hermes:
    tags: [llama-swap, llama-server, proxy, NSSM, windows, model-routing]
---

# llama-swap service management (Windows)

Use this skill when adding a model to the llama-swap proxy, restarting the service,
spawn-testing launcher `.bat` files, debugging "new model missing from /v1/models",
or wiring Hermes' default model to a llama-swap entry on the Windows rig.

llama-swap is a local OpenAI-compatible model router: it spawns a `llama-server`
per configured entry on demand, exposing all models on one port (this box: 9081).
It runs as an NSSM Windows service — never kill its process directly (session-0
children need admin; `taskkill` on it breaks the fleet).

## Step 0: identify the model's arch (before choosing a build)

A model's FILENAME lies — "NeoMax", "MTP", "Q4_K_M", "Heretic" are merge branding, not arch.
Read the GGUF header on disk to decide which launcher/flags to reuse:

    python scripts/gguf-header.py F:/models/Model.gguf

Watch `general.architecture` (e.g. `qwen35`, `qwen3`, `llama`), `general.name`,
`<arch>.nextn_predict_layers` (>=1 = MTP heads), and `*.ssm.*` (hybrid GDN). Then match against
entries already in the config: same arch -> reuse that entry's launcher + flags, don't hunt for a
special fork. Example: a Qwen3.5-9B "NeoMax" MTP Q4_K_M is plain `qwen35` + `nextn_predict_layers=1`,
served by the ROCmFPX fork with `--spec-type draft-mtp --spec-draft-n-max 3` (~40 tps on the 7700 XT).

**Hybrid/SSM models size their KV budget from the header, never from a pasted spec**: hybrid
archs (qwen35 `*.ssm.*` keys) only allocate KV on `full_attention_interval` layers. Per-token KV
(f16) = full_attn_layers x kv_heads x key_length x 2 B x 2 (K+V). Bonsai-27B: interval 4 -> 16 of
64 layers, 4 kv-heads x key/value 256 -> 64 KiB/token -> 131k ctx = 8 GiB f16, 4 GiB q8_0.
Trust header numbers (24 q-heads, key_length/value_length 256) over model names AND over LLM-written
feasibility reports: a "deep research" report for this exact model claimed 40 heads / head_dim 128 /
4.29 GB KV @131k — every one wrong, the real KV was 2x larger. Check `<arch>.attention.head_count`,
`key_length`, `value_length`, `full_attention_interval` directly before committing to a ctx size.

## Core workflow: add a model

1. **Write the launcher bat** (llama-swap invokes `cmd` lines; env must be set in the bat):
   ```bat
   @echo off
   set HIP_PATH=C:\Program Files\AMD\ROCm\7.1
   set ROCM_PATH=C:\Program Files\AMD\ROCm\7.1
   set PATH=%HIP_PATH%\bin;%PATH%
   set ROCBLAS_TENSILE_LIBPATH=C:\Program Files\AMD\ROCm\7.1\bin\rocblas\library
   "%~dp0llama-server.exe" %*
   ```
   Use `%~dp0` so the bat works from any cwd. llama-swap appends `--port ${PORT}`.

2. **Add the config entry** in `~/.config/llama-swap/config.yaml`:
   ```yaml
   "entry-name":
     name: "Human label"
     cmd: |
       C:/path/to/launcher.bat
       --model F:/models/Model.gguf
       --ctx-size 32768
       --n-gpu-layers 99
       --flash-attn on
       -np 1
   ```
   Validate the YAML parses before restarting (count entries).

3. **Restart the service from an ADMIN shell** — new entries are NOT hot-reloaded:
   `net stop llama-swap && net start llama-swap`
   `System error 5` = shell not admin → ask the user to run it.

4. **Verify pickup**: `curl http://127.0.0.1:9081/v1/models` — count increments, new id present.

5. **Wire Hermes**: `hermes config set model.default <entry>` (never hand-edit hermes config.yaml). Takes effect on NEW sessions.

6. **Smoke test through the proxy**: chat completion against `:9081` with the entry name — expect a real answer + sane tps.

## Verification pattern

Static script checks (config entry, launcher env form, exe + model exist, no stray flags) plus a
live spawn test of the bat exactly as llama-swap invokes it, then /health + one tiny completion
measuring tps. Full recipe: `references/llama-swap-windows.md`. Automated: `scripts/spawn-verify.py`
(spawns the bat, waits for /health, completes, taskkill /T /F the tree; catches wrong-build bats
that pass --help but crash at load).

## Pitfalls

- **`cmd //c` does NOT execute in git-bash/MSYS on this box** — the double slash is not translated;
  cmd drops to an interactive prompt (banner + `C:\...>` prompt, command never runs). Use
  `cmd.exe /c "..."` (single slash). This cost a full verify cycle via a `.cmd` wrapper before
  the simple fix was found.
- **Stale watch notifications**: killed background test servers still deliver queued
  `"server is listening"` / `"error"` watch-pattern matches minutes later. Verify real state with
  `tasklist | grep llama-server` + `netstat | grep <port>` — don't trust the notification.
- **Thinking models need `--reasoning-budget N`** or all tokens go to reasoning and `content`
  comes back empty (Bonsai-family chat templates). Small `max_tokens` on such models also yields
  empty content — the budget is consumed first. Detect a reasoning model from the spawn log line
  `init: chat template, thinking = 1` (qwen35 hybrid), then confirm with a tiny NON-stream
  completion that `content` is non-empty (not just `reasoning_content`); add `--reasoning-budget
  1024` for agent/tool-call use if long prompts starve content.
- **Speculative drafters can be a net loss on 12GB cards** even at high acceptance (see reference:
  0.79-0.82 accept but 3.4x slowdown from full-context staging). Measure plain vs drafter on the
  actual card before committing.
- **Drafter/main pairing is arch + dims + vocab + spec keys**: same arch/embd/heads/kv is not
  enough. Remote-probe both GGUF headers BEFORE downloading (hf-repo-downloads skill,
  `scripts/gguf-remote-head.py`) — vocab deltas and missing dspark spec keys (`mask_token_id`,
  `log_snr_conditioning`) are load-rejection risks. Note Bonsai-8B is qwen3 arch (vocab 151669),
  unlike 27B's qwen35 — drafter must match the FAMILY, not just the name.
- New entry shows in config but not `/v1/models` → the service was started before the edit; restart.
- **HTTP 502 `unable to start process: upstream command exited prematurely but successfully` = the spawned upstream EXITED 0 before serving** (server never came up). #1 cause found on this rig (2026-08-18): the LAUNCHER BAT appends flags the build's llama-server does not support — `--cache-disk`/`--cache-disk-limit` had been added to a launcher bat for a newer build, then the same bat was reused by an older fork build. llama-server prints `error: invalid argument: --cache-disk` and exits 0; cmd's exit code is the bat's LAST command, so the failure looks like a clean exit. Diagnostic ladder: (1) spawn-test the bat EXACTLY as llama-swap invokes it — through the BAT, never the exe directly (the exe alone exits 127 under MSYS: it needs the bat's env — HIP_PATH/ROCM_PATH/PATH/ROCBLAS_TENSILE_LIBPATH); (2) read the spawn output: an arg-rejection line + immediate exit 0 is the signature; (3) reconstruct the service restart timeline from the Windows Application log (`Get-WinEvent -LogName Application | Where-Object ProviderName -eq nssm` — 1008 "Started ...", 1040 START/STOP controls, 1011/1023/1027 kill events). Fix = remove the unsupported flags from the bat (or point the entry at the build that supports them). Same class: a bat whose referenced exe/path is missing also exits 0 (cmd continues after the error) — always confirm the exe exists AND supports the flags.
- **A launcher bat placed next to the WRONG build's exe passes --help but crashes at load**: `%~dp0llama-server.exe` resolves to the sibling exe, so a bat sitting in the wrong build dir launches the wrong fork. Measured 2026-08-24: a new bat was created in the thetom build-hip dir for a TQ2_0 model that only the PrismML build can serve — `--help` worked, but the spawn died at warmup (exit 0xC0000409, the type-collision crash). Always place new launcher bats beside the exe of the build family that owns the quant format, then spawn-verify the exact bat (see `scripts/spawn-verify.py`).
- **Serving-build x quant-format compatibility is a fork matrix, not a given**: ROCmFPX custom types (ggml type 101/107, e.g. `-ROCMFP4_FAST.gguf`) load ONLY on the llama-rocmfpx build; the thetom family dies at load with `tensor 'token_embd.weight' has invalid ggml type 101. should be in [0, 51)`. Conversely thetom's `-ctk turbo3/turbo4` KV flags are absent from rocmfpx (its turbo machinery is tensor-level tq1_0/tq2_0 + a kv turbo_type). Verify the pair (quant format x server build) BEFORE wiring an entry; launcher bat + exe must come from the same build family as the model file.
- **GGML type numbers COLLIDE across forks — same number, different meaning (measured 2026-08-24)**: upstream `TQ2_0` ternary weights are ggml type 42; the TheTom fork rebadges 42 as `TURBO2_0` (a KV-cache type) and its enum stops at 50, so an upstream-TQ2_0 model loads on thetom with `llama_model_loader: unknown type turbo2` then dies at warmup (`ggml-cpu/ops.cpp` fatal). The PrismML build (tracks upstream numbering) loads the same file cleanly. Diagnose by reading the ggml.h enum of the fork (`grep -n "TQ1_0\|TQ2_0" <fork>/ggml/include/ggml.h`) — if the numbers differ from what the GGUF's tensors carry, that fork cannot serve the file regardless of arch match.
- **TheTom build-hip launcher bats broke 2026-08-23 (rebuild)**: `llama-swap-launcher.bat` and `llama-swap-bonsai-nothink-launcher.bat` in `build-hip/bin` append `--cache-disk C:/AI/.prompt-cache --cache-disk-limit 8192` which the rebuilt exe rejects (`error: invalid argument: --cache-disk`, exits 0 → llama-swap 502 "exited prematurely"). Symptom matches the classic launcher-flag pitfall above. Fix = new bat without cache-disk flags (the build still accepts `--cache-reuse 256 --cache-prompt --cache-ram`). The rotorquant build-hip's launcher is NOT affected (cache-ram only). Prism build supports cache-reuse/prompt/ram but NOT cache-disk. Prompt caching (`--cache-ram`) is system-RAM, ZERO VRAM cost — raise it to 16384 for agentic loops (holds ~6x of a 17k-token agent prompt) and pair with `--cache-reuse 256` so overlapping non-prefix tool-call prompts get KV-shift reuse instead of full reprocessing; repeated long prefixes are then ~free after the first pass (prefill stays the fast path, ~144 tps).
- **Prism build KV cache types top out at q8_0 (no turbo KV) — big-ctx still feasible on the 7700 XT**: allowed `-ctk/-ctv`: f32/f16/bf16/q8_0/q4_0/q4_1/iq4_nl/q5_0/q5_1. Bonsai-27B (qwen35, 64 layers, `full_attention_interval=4` → 16 KV layers, 4 kv-heads × head_dim 256) = 64 KiB/token FP16 KV; @131072 ctx → 8 GiB f16 (OOM), 4 GiB q8_0 (fits with the 6.67 GiB ternary: ~12 GiB total, verified OK). Prefill ~144 tps @10k, decode 15-18 tps, all in-VRAM.
- **"Why so slow" — decode tps physics on this card (measured 2026-08-24, ternary TQ2_0 @131k)**: decode is VRAM-bandwidth bound: every token re-reads the whole model (6.67 GiB / 432 GB/s ≈ 64 tps theoretical floor; the TQ2_0 float-dequant shader path in the prism build halves that → 18 tps). Attention cost scales with ACTUAL KV fill, not capacity: 18 tps empty ctx → 14.95 @10k fill → ~10-12 @100k (the 16 full-attn layers scan all used context). The 27 tps @2k-ctx vs 18 @131k-ctx (both empty) gap is unexplained but consistent with capacity-sized attention dispatch + q8_0 KV dequant overhead — quote the FILL-dependent number for agentic expectations, not the empty one. Drafter/MTP don't rescue this: dspark was a net loss on 12 GB, this file has no MTP heads. Bigger ctx is a q4_0-KV trade (16 KiB/token ≈ 200k max, fuzzier long-range recall — q8_0 matters for finding things in 100k+ history).
- **The config file may be mid-edit while you diagnose**: `cat` showing no entry while `/v1/models` lists it can mean the user's editor is between writes (their save landed mid-diagnosis) — re-read before concluding. The live model list reflects the config loaded at service START; after any config edit the service must be restarted (admin) to converge.
- **Big-context flash-attn crash on the rotorquant/thetom build (measured)**: `E ggml_cuda_compute_forward: FLASH_ATTN_EXT failed` + `ROCm error: operation not permitted when stream is capturing` at warmup with `--flash-attn on` at ctx 65536 (same build served fine at ctx 24576 in an earlier smoke test); `--flash-attn off` then segfaults (exit 139). If a serving entry needs big ctx on this build, switch the entry to a different build (e.g. the rocmfpx build) or shrink ctx — don't chase the kernel.
- **Stale config reads → failed patches**: the config is hand-managed and has been fully rewritten
  (its entry set changed wholesale across sessions). `cat` output and patch anchors can be stale or
  inconsistent. Before editing, get ground truth: `read_file` (returns exact current text + mtime),
  or dump entry keys + mtime via `python -c "import os,re; ..."`. If a patch reports "could not find
  match", re-read the file fresh — don't re-guess the anchor. grep false-negatives are the same class:
  quote-in-quote patterns through the shell wrapper (e.g. `grep -c '"entry-name"'`) returned 0 on a
  PRESENT entry (wrapper mangles embedded quotes) — confirm with a plain pattern or read_file before
  concluding an entry vanished.
- **Valid YAML ≠ valid llama-swap config — and ONE broken entry blocks the WHOLE service.** The
  Go config parser rejects things PyYAML accepts, and a single bad entry makes config load fail so
  NO model is served (service won't start / stays PAUSED). Real case: a half-finished cloud stub
  whose cmd omitted ${PORT} threw: Error loading config: model qwen3.8-27b-cloud: proxy uses
  ${PORT} but cmd does not - ${PORT} is only available when used in cmd. Diagnose by running
  llama-swap -listen 127.0.0.1:<testport> -config <path> directly — it prints the exact model +
  reason, where yaml.safe_load reports success. Fix = remove/fix the entry.

- **Sleep/resume wedges a resident ROCm llama-server — symptom is N sequential timeouts with no server error.** Observed 2026-08-17: box slept (Kernel-Power 42) and resumed 14s later (107); llama-swap logged "received POWEREVENT control" (Application log, source nssm). From resume onward the heretic entry timed out ~8x in a row — server process alive, but generations never completed (stale HIP context on RDNA3). The wedge persists until the server process is recreated (service restart / health-check respawn). After-the-fact confirmation: `Get-WinEvent` Kernel-Power Id 42/107 around the timeout window + nssm POWEREVENT lines. Prevention: avoid sleep while a server is resident, or wire a health-check respawn. Display-off is SAFE (GPU keeps computing); on this box AC sleep = 0 (never), so only MANUAL sleep is a risk — verify via PS-wrapped `powercfg /q` (raw powercfg is UTF-16 mojibake in git-bash; Win32_PowerSettingData unavailable here). Full event-log forensics recipe: `windows-process-diagnostics` → `references/crash-forensics-eventlog.md`.
- **Burst of timeouts + a crashed GPU-rendered app (wezterm/browser) = GPU driver TDR, not a server bug.** A ~120-event WER burst within seconds (Application log, source "Windows Error Reporting", P1 codes 141/144/124/3b or AMD a1... = bugcheck/TDR codes) means the driver reset — e.g. ROCm load-phase kernels exceeding the ~2 s watchdog. GPU-rendered apps die as collateral. Check the WER burst timing vs first timeout and `HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers\TdrDelay` (raise to 15 on this box) BEFORE debugging llama-swap config.

## References

- **[llama-swap-windows.md](references/llama-swap-windows.md)** — detailed recipe: launcher template, entry shape, restart/verify commands, spawn-test sequence, measured numbers, PrismML build notes, Bonsai-8B + dspark drafter hunt (arch facts, candidate drafter, pending test), qwen35-MTP serving recipe
- **[scripts/gguf-header.py](scripts/gguf-header.py)** — read a LOCAL GGUF header to identify arch / MTP heads / SSM before choosing a build (run it, don't hand-parse)
