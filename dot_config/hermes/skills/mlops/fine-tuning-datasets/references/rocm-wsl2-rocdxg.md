# ROCm WSL2 (ROCDXG) — the officially supported AMD training path

Researched + staged 2026-08-18 (primary sources: AMD Radeon-on-WSL docs,
unsloth install.sh / install_rocm_wsl_strixhalo.sh source, local machine checks).
Answer to "for faster we NEED WSL2 GPU passthrough": YES for OFFICIAL SUPPORT,
NO for raw speed. The AOTriton flag (see rocm-windows-attention-gate.md) is the
speedup; WSL2 buys support + stack completeness + fewer hacks. Same gfx1102
silicon, same 12.9 GB VRAM — do NOT promise TFLOPS gains.

## Why WSL2

- AMD's Radeon-on-WSL page states ROCDXG "enables GPU-accelerated workloads —
  including AI inference, machine learning training... directly within WSL."
  The native-Windows page says "No ML training support." WSL2 is the ONLY
  officially supported training path on a Windows host with a Radeon dGPU.
- ROCDXG (librocdxg): user-mode library, talks to the Windows driver over
  Microsoft DXCore (/dev/dxg). Replaces the legacy roc4wsl packaging. NOT
  vfio/GPU-PV passthrough — paravirtualized compute. No RSL (Radeon Software
  for Linux) install, no driver-version pairing. Production as of Adrenalin
  26.2.2 + ROCm 7.2.1. Covers discrete Radeon (7700 XT included) AND Strix
  Halo (gfx1151). AMD: "architected as a downstream integration path toward
  native Windows ROCm."
- JAX is NOT supported under WSL (AMD statement). PyTorch fine.

## Machine state verified 2026-08-18 (theseus)

- WSL2 installed; distros: "docker-desktop" (running, untouched), "Ubuntu"
  (stopped, CLEAN — no ROCm/torch). The existing "Ubuntu" is 26.04 LTS with
  Python 3.14 — too new for torch wheels (need 3.12/3.13); unsloth's installer
  is verified on Ubuntu 24.04. Plan: fresh Ubuntu-24.04 distro alongside, NOT
  the 26.04.
- Host RAM 31.9 GB -> .wslconfig memory=20GB, processors=16.
- C: 26 GB free (tight), F: 774 GB free -> vhdx MUST live on F:
  (wsl --export / --unregister / --import dance; imported distro runs as root,
  fine for training).
- AMD driver 32.0.31035.1003 dated 2026-07-24 >= 26.2.2 ROCDXG requirement. OK.
- Full staged plan: C:/AI/unsloth-dataset/WSL2_SETUP.md (steps, verification,
  bench comparison, rollback, ASD-STE100 style).

## unsloth install.sh WSL internals (read from source 2026-08-18)

`bash -c "$(curl -fsSL https://raw.githubusercontent.com/unslothai/unsloth/main/install.sh)"`
does the whole WSL setup in one run:
- Detects arch: gfx1103|gfx1102|gfx1101|gfx1100 -> "gfx110X-all" wheels.
- Installs ROCm userspace; builds librocdxg from source (pinned commit
  4955d128..., v1.2.2) — the build needs Windows SDK headers from the HOST
  (C:\Program Files (x86)\Windows Kits\10\Include), installed via winget:
  ONE UAC prompt (opt out: UNSLOTH_SKIP_WIN_SDK_INSTALL=1).
- torch constraint >=2.11.0,<2.12.0; wheels come from the AMD index
  (repo.amd.com/rocm/whl/gfx* -> rocm7.13). NOTE: download.pytorch.org had NO
  rocm7.13 Linux wheels at check time — the AMD repo is the source.
- Writes BOTH env vars into the shell profile: HSA_ENABLE_DXG_DETECTION=1 and
  TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1 -> the attention gate opens
  automatically, no hand-rolling.
- HSA_ENABLE_DXG_DETECTION=1 is only REQUIRED for ROCm < 7.13 (no-op on bare
  metal; requirement removed in ROCk 7.13). Harmless to leave set.

## Caveats

- amd-smi does NOT work in WSL. Monitor GPU from Windows: PS
  '\GPU Engine(*)\utilization percentage' (see rocm-windows-attention-gate.md
  diagnostics).
- librocdxg can cap usable ROCm VRAM at the WSL VM's .wslconfig memory= on some
  UMA BIOS layouts (ROCm/ROCm#6022). Discrete dGPU (our case) unaffected, but
  setting memory= explicitly covers the risk. On OOM below capacity: raise
  memory=, wsl --shutdown, watch GPU from Windows.
- Sleep rule applies in WSL too: AC sleep = 0 during training (RDNA3 wedge).
- Do not run WSL training + llama-swap inference concurrently (same GPU).

## Sequence lesson (user's "simplest solution first" preference)

ORIGINAL guidance (2026-08-18 staging): bench the native AOTriton flag BEFORE
WSL2 — free, 15 min; WSL2 = fallback. **SUPERSEDED by user decision the same
day**: user skipped the flag bench ("the aotriton thing is not gonna make me
happy, I can't have another 5-24 hour fine tune of a 4b model") and went
straight to WSL2. WSL2 is now the PRIMARY training path; native Windows ROCm is
the fallback. Do not re-propose the flag bench as a gate before WSL2 work.

## EXECUTED 2026-08-18 — verified runbook + pitfalls

All commands below ran from git-bash on the host (non-admin). WSL2 2.7.8,
kernel 6.18.33.1. Full sequence in C:/AI/unsloth-dataset/WSL2_SETUP.md
(updated to reflect execution).

- **`wsl --install -d Ubuntu-24.04` HANGS at the OOBE username prompt when run
  non-interactively** — but the distro is already created, registered, and
  running at that point. Do NOT wait; kill the client and proceed via
  `wsl -d <name> -u root`. The exported/imported distro runs as root anyway
  (import drops the OOBE default-user state), so the username step is never
  needed.
- **wsl.exe stdout is UTF-16LE** — every `wsl.exe ...` invocation from MSYS
  bash reads like `N\0A\0M\0E\0`. Pipe through `tr -d '\0'` (and note that
  piping through tr/head/tail means `$?` is the PIPE's exit, not wsl's).
- **Move-to-F: dance (verified)**: `wsl --export <name> "F:\WSL\<name>.tar"`
  (~1.2 GB fresh) → `wsl --unregister <name>` → `wsl --import <name>
  "F:\WSL\<name>" "F:\WSL\<name>.tar" --version 2` → `rm` the tar. Imported
  distro boots as root with no password.
- **.wslconfig takes effect on next VM boot**: write `[wsl2] memory=20GB
  processors=16`, then `wsl --shutdown`, then any wsl command restarts the VM.
  Verified: `free -g` inside shows 19 GB (20 GB cap). NOTE: the cap is global —
  docker-desktop's VM shares the same 20 GB budget.
- **Pre-flight probes** (before the big installer): `wsl -d <name> -u root --
  bash -lc 'cat /etc/os-release; ls -la /dev/dxg'` — version + /dev/dxg in one
  call. /dev/dxg present = ROCDXG ready.
- **SDK headers may already exist — the "ONE UAC prompt" is conditional**:
  strixhalo's `_find_win_sdk` checks `/mnt/c/Program Files (x86)/Windows
  Kits/10/Include/` first; headers present (10.0.22621.0 + 10.0.26100.0 here)
  → winget/UAC skipped entirely. Check this before running; it decides whether
  the user must be near the keyboard.
- **install.sh is safe to run non-interactively as root**: its two interactive
  prompts (sudo elevation, "Start Unsloth Studio? [Y/n]") read `/dev/tty` with
  a `|| REPLY="n"` fallback — no tty ⇒ safe defaults. As root, no sudo needed.
  Verified pre-launch by grepping the downloaded script for `read -r` /
  `</dev/tty`.
- **Log INSIDE WSL, not through wsl.exe stdout** (UTF-16 + MSYS mangling):
  `wsl -d <name> -u root -- bash -lc 'bash /mnt/c/.../install.sh >
  /mnt/c/.../install.log 2>&1; echo "EXIT=$?" >> log'` — the log is UTF-8 and
  lands on a drive Windows can read.
- **HF_HOME=/mnt/f/hf-cache SHARES the native Windows cache** (F:/hf-cache) —
  the base model is already there, no re-download. The dataset/scripts live at
  /mnt/c/AI/unsloth-dataset (NOT /mnt/f as the original plan guessed — verify
  actual locations, don't trust a staged plan's path assumptions).
- **MSYS curl `-o /c/...` fails with exit 23** (write error) but `-o C:/...`
  works — same for any -o/redirect target; use Windows-form paths.
- install.sh internals re-verified from the live script: hard `VERSION_ID`
  check for 24.04 (dies on anything else — `_maybe_reroute_strixhalo_to_2404`
  at ~line 2067), `/dev/dxg` hard requirement, profile lines
  `HSA_ENABLE_DXG_DETECTION=1` + `TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1`
  written at ~lines 4131-4142.

Post-install verification (4.4) — VERIFIED 2026-08-18, installer exit 0 (~19 min):

- `torch 2.9.1+rocm7.2.1.gitff65f5bc`, `cuda_avail True`, device `AMD Radeon RX
  7700 XT` over /dev/dxg. WSL studio env (activate first): `source
  /root/.unsloth/studio/unsloth_studio/bin/activate` — NOT the Windows-path
  studio; the WSL installer creates its own at /root/.unsloth/.
- **CORRECTION to the internals section above: the installer installed ROCm
  7.2.1 (apt) + torch 2.9.1+rocm7.2.1 — the official Radeon-on-WSL combo, NOT
  the predicted torch 2.11/rocm7.13 wheels.** The >=2.11.0 constraint in
  install.sh applies to a different branch than the WSL/studio path. Don't
  expect 7.13 in WSL; 2.9.1 is what AMD supports there and it still gets the
  AOTRITON flag (written to /root/.bashrc, confirmed).
- **CORRECTION: rocminfo inside WSL enumerates the 7700 XT as gfx1101 (Navi
  32), not gfx1102.** Grep the log for gfx1101 (or just "gfx110" — the
  gfx110X-all wheel set covers all). The aotriton amd-gfx11xx images cover
  both. Do not hard-code gfx1102 in WSL checks.
- `unsloth 2026.8.18` imports clean in WSL. Profile lines
  `HSA_ENABLE_DXG_DETECTION=1` + `TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1`
  confirmed in /root/.bashrc.

### Bench runbook inside WSL (verified 2026-08-18)

- **`bash -lc` from `wsl -u root` does NOT source .bashrc — installer-written
  env vars are MISSING in every such launch.** `bash -lc 'cmd'` is a
  non-interactive login shell: it reads .profile, and .profile only sources
  .bashrc for INTERACTIVE shells. So `TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL`
  and `HSA_ENABLE_DXG_DETECTION` written to /root/.bashrc by install.sh never
  reach the training process. ALWAYS export them explicitly in the launch
  line and verify in the same command:
  `export TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1 HSA_ENABLE_DXG_DETECTION=1
  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True && echo
  "AOTRITON=$TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL" && python ...`
- **Closed attention gate = OOM at step 1 even when the model fits.** With the
  flag missing, causal SDPA takes the MATH fallback: first forward (batch 2 ×
  seq 4096) allocated 10.68 GiB and died requesting 300 MiB on the 11.80 GiB
  WSL-visible capacity (torch reports 11.80 GiB inside WSL vs native 12.9 GB —
  ~0.25 GB less headroom, so native-marginal configs OOM in WSL). DIAGNOSTIC
  TRAP: a non-causal SDPA probe (B=1, no mask → flash-eligible) peaks ~16 MB
  even with the gate shut — a tiny probe peak does NOT prove the gate is open
  for training (causal masks need mem-efficient/flash under the flag). Check
  the env var in the launch env, not via an SDPA memory probe.
- **accelerate's auto device_map mis-budgets under DXG**: 4-bit load dies with
  `ValueError: Some modules are dispatched on the CPU or the disk` despite
  10.99 GB free (`mem_get_info` fine). Fix: pass `device_map="cuda:0"` to
  FastLanguageModel.from_pretrained — verified to get past load (the failure
  then moved on to step 1, i.e. the map was the load blocker, not memory).
- **Scripts carry Windows-form paths — sed-translate the copy**: `C:/AI/...`
  → `/mnt/c/AI/...`, `F:/models` → `/mnt/f/models`, `F:/hf-cache` →
  `/mnt/f/hf-cache` (os.makedirs would otherwise create a literal `F:` dir
  inside the Linux rootfs). `os.environ.setdefault` means an env var exported
  in the launch shell still wins over the script's defaults — export
  `HF_HOME=/mnt/f/hf-cache` if in doubt.
- **Cap the bench with `max_steps=8`** (TrainingArguments max_steps overrides
  num_train_epochs) — insert after num_train_epochs in the bench copy.
- **CRITICAL: redirect OUT to a scratch dir in the bench copy** — a capped
  run still executes the script's final `save_pretrained(OUT)` after the loop,
  silently OVERWRITING the real LoRA with an 8-step junk adapter. Bench copies
  must never share the production OUT.
- Model load from /mnt/f (HDD over 9p) is slow one-time; judge steady-state
  s/it after step 2-3, and compare against the native Windows rate (~92 s/it
  short-example / 183 s/it average for the 274-step run).

## Sources

- AMD Radeon-on-WSL (ROCDXG production support, install steps)
  https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/wsl/howto_wsl.html
- ROCm/librocdxg README (build, HSA_ENABLE_DXG_DETECTION note)
  https://github.com/ROCm/librocdxg
- unsloth scripts/install_rocm_wsl_strixhalo.sh + install.sh
  https://github.com/unslothai/unsloth
- AMD Ryzen limitations (native Windows: no ML training) — limitationsryz.html
