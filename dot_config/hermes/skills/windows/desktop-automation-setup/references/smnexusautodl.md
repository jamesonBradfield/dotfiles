# SMNexusAutoDL (Nexus Mods slow-download bot)

Repo: https://github.com/Mimocro/sm-nexus-nuto-dl (also SMNexusAutoDL)
Latest release: v1.0.0 — asset `dist.zip` (~60 MB) → `smnexusautodl.exe` + `assets/`.

## Install on this machine (as of Aug 2026)

- Tool dir: `F:\SMNexusAutoDL\` (C: too tight — 12 GB free)
  - `smnexusautodl.exe` — PyInstaller, self-contained (no Python needed)
  - `assets\` — 18 PNGs, 6 button families x 3 variants. MUST stay adjacent to exe.
  - `run_bg3.bat` — launcher: `smnexusautodl.exe --browser firefox --vortex -v` + pause
  - `CHECKLIST.txt` — user-facing overnight-run checklist
- Machine facts: Vortex at `C:/Program Files/Vortex` (Electron), BG3 profile already present in `%APPDATA%\Vortex\baldursgate3`, 2 monitors (primary 2560x1440 @ 100% DPI), Chrome+Firefox+Edge all installed, screen never sleeps on AC. **Firefox** has the Nexus login (user-confirmed).

## How it works (verified from source, not README)

- Image recognition: `cv2.matchTemplate` on RGB (NOT grayscale) — color matters. Scan loop over 6 button families.
- State machine: `INIT → WAIT_FOR_VORTEX_OR_CONTINUE | WAIT_FOR_WEB → (CLICK_UNDERSTOOD|CLICK_STAGING|CLICK_CONTINUE|CLICK_VORTEX|CLICK_WEB) → WAIT_FOR_CLICK_HERE → CLICK_NEXT → PROCESS_COMPLETE → INIT` — infinite loop until Ctrl+C.
- Vortex flow: user starts the collection queue in Vortex; Vortex opens mod download tabs in the browser; bot clicks Nexus "slow download" → waits ~5s → clicks "Click here" → Vortex grabs file → next mod. Vortex download button is searched only inside the Vortex window bbox.
- Window auto-positioning: browser window moved to primary-monitor top-left (moves, doesn't resize); Vortex moved to monitor[1] top-left+50 ONLY if >1 monitor selected. The script opens the browser itself via `start <browser> --new-window about:blank` (default profile → login must live there).
- Tab hygiene: sends Ctrl+W to the browser before clicking Vortex download — keeps ≤2 tabs open.
- Default thresholds in code (README says 0.9 for these — trust code): vortex_dl 0.8, vortex_cont 0.9, web_dl 0.8, click_here 0.9, understood 0.9, staging 0.9.
- Timeouts: WAIT_TIMEOUT_VORTEX 7s, WEB 4s, CLICK_HERE 6s; scan intervals 0.2/0.5/0.5s; post-click delay 2s.
- Tuning: miss a button → lower its threshold (e.g. `--web-dl-match-threshold 0.75`) or replace the PNG in `assets\` with a crop of the real button (preferred).

## Caveats (disclosed to user)

- Nexus TOS prohibits automation — account ban risk; repo's own disclaimer says so.
- Non-premium: ~1.5-2 MB/s + wait between files → 50+ GB collection may need multiple nights; bot resumes where it left off.
- PC must stay unlocked, screen awake (verified: AC video idle = never), user must not touch mouse/keyboard overnight.
