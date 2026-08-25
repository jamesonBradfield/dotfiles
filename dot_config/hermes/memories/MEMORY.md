docs-rag MCP (docs_query) indexes godot/nvim/hermes docs — call FIRST; synthesize + cite paths.
§
llama-swap = NSSM service spawning llama-server per request; never kill (session-0 children need admin).
§
rocm-smi absent; PS GPU Engine util works; GPU Mem counters don't enumerate.
§
FP4 quants F:/models/rocmfp4 UNPREFIXED (no Q4_0_) except Q2/Q3/Q6.
§
HF downloads can be corrupt despite byte-exact size — sha256-verify via X-Linked-ETag; scattered corruption → kat-repair.py fullcmp.
§
decode; Process Lasso High prio/IO + Bitsum HP, no affinity.
§
Windows Python/rg reject MSYS /c/ args — use C:/ (bash-only ok). PS: $_ mangled — write .ps1, run -File.
§
llama-swap default = heretic-3.5-9b (qwen35+MTP draft-mtp, 39.8 tps). bonsai-27b Q1_0 (PrismML HIP, 46 tps; dspark NET LOSS).
§
HERMES_HOME Windows-form only (C:/Users/mcraf/.config/hermes); MSYS /c/ mangles to C:/c/. Registry user-level = same (setx 2026-08, was AppData).
§
Deck dock via 2nd Realtek NIC (ICS 192.168.137.1, deck .137.x, 100M hub); Deck torrents stall ALL big downloads.
§
AOTriton: TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1 (set pre-import); prebuilt kernels head_dim 128 ONLY
§
HF user JamieBradfield; token in huggingface-hub skill
§
RX 7700 XT: training 'driver timeout' toasts cosmetic (no Windows TDR/4101 logged); real TDRs → TdrDelay/TdrDdiDelay (HKLM SYSTEM CurrentControlSet Control GraphicsDrivers) after run, reboot.
§
SMNexusAutoDL bot: F:\SMNexusAutoDL, run_bg3.bat (firefox --vortex -v).
§
GlazeWM tiling WM installed — verify window layout before image-template bots (tiles windows off-screen). Nexus = free acct; Vortex manages BG3. SMNexusAutoDL setup: nexus-collection-download-bot skill.
§
C:\Users\mcraf\Projects and C:\AI are symlinks → F:\Projects / F:\AI (moved 2026-08; don't recreate real dirs there).
§
Ternary Bonsai-27B TQ2_0 (type-42 upstream) → PrismML HIP ONLY (thetom rebadges 42=TURBO2_0 KV → crash). 131k fits: 6.67GiB+q8_0 KV, 15-18 tps.
§
skill_manage create: desc ≤60 chars or rejected; quote descs with ': ' (YAML breaks).
§
Bonsai-8B Q1_0 1.16GB 64k ctx turbo4 KV; kanban worker profiles (navigator/thinker/surgeon/verifier/synthesizer) pinned; recipe: hermes-kanban-swarms skill.