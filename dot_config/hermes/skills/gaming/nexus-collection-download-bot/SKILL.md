---
name: nexus-collection-download-bot
description: Use when running SMNexusAutoDL Nexus collection downloads.
---

# Nexus Collection Download Bot (SMNexusAutoDL)

Image-template clicker that automates non-premium Nexus Mods downloads through
Vortex. It screenshots the primary monitor, matches fixed-size button PNGs
(cv2.matchTemplate, RGB-exact, no grayscale), clicks with the REAL mouse, and
loops forever. The user runs it overnight to grind through a mod collection.

## This box (verified facts)

- Tool: F:\SMNexusAutoDL\smnexusautodl.exe v1.0.0 (release dist.zip). The
  `assets\` folder MUST stay next to the exe (18 button PNGs; hard dependency,
  bot refuses to start without them). Launcher: F:\SMNexusAutoDL\run_bg3.bat
  (`--browser firefox --vortex -v`).
- Monitors: primary 2560x1440 @ 100% DPI (bot captures PRIMARY ONLY by
  default), secondary 1920x1080 at x=3840. 100% DPI matters — templates are
  fixed pixel sizes; non-100% scaling breaks matching.
- Vortex at C:\Program Files\Vortex (Electron, Chrome_WidgetWin_1), manages
  Baldur's Gate 3. Downloads dir: %APPDATA%\Vortex\downloads\<game>\.
- Nexus account is FREE (non-premium) — that's why the bot exists.
- Firefox is the login browser (bot runs `start firefox -new-window`).
- Screen/power: AC sleep=never, video idle=never (verified via powercfg) —
  required for overnight runs, keep it that way.

## Pre-flight checklist (MANDATORY, in order)

1. Run `python scripts/window_layout_check.py` (this skill's script). Verify:
   every window the bot must click is FULLY on the primary monitor, and Vortex
   is small in a corner. An off-screen window = the bot is blind (observed:
   Firefox tiled to x=-6, only 6px visible, zero detections for 5 minutes).
2. Check for a tiling WM. `tasklist | grep -i glaze`, `Get-Process` wmic, AND
   inspect the layout itself: two windows with IDENTICAL sizes side-by-side is
   the telltale. A tiler can exit/crash and leave the tiled layout frozen with
   NO process running — layout check catches what process checks miss.
3. Browser logged into nexusmods.com (default profile).
4. Collection download started in Vortex (collection archive present in
   downloads dir = ~60KB .7z; mod list visible in Vortex).

## The state machine (critical for diagnosis)

Vortex mode (`--vortex`) starts in WAIT_FOR_VORTEX_OR_CONTINUE, which scans
ONLY Vortex-side buttons: vortex_dl (searched within the Vortex window bbox),
vortex_cont, understood, staging. The web "slow download" button is scanned
ONLY in WAIT_FOR_WEB, which is reached ONLY after clicking the Vortex download
button. So the cycle REQUIRES a Vortex Download button visible first:

    WAIT_FOR_VORTEX_OR_CONTINUE → CLICK_VORTEX → WAIT_FOR_WEB → CLICK_WEB
    → WAIT_FOR_CLICK_HERE → CLICK_NEXT → PROCESS_COMPLETE → INIT → repeat

Idle behavior is repeated `Timeout in state WAIT_FOR_VORTEX_OR_CONTINUE.
Resetting.` every ~8s — that is NORMAL idle (no button found), not a crash.
`--no-click-here` is for Wabbajack only, not Vortex.

## Launch + monitor

- `run_bg3.bat` or run the exe directly. From Hermes: terminal(background=true).
- PyInstaller onefile exe shows as TWO processes with identical start time
  (bootloader + app) — that is one instance, not a double launch.
- The bot moves the browser to (0,0) of the primary and repositions Vortex
  (+50,+50) on multi-monitor; it does NOT resize them — size them manually.
- Bot drives the REAL cursor: PC must be untouched overnight, unlocked.
- Watch the first 2-3 mods supervised before leaving it overnight. Expect the
  first detection within seconds IF a matching button is on screen.

## Pitfalls

- TILING WM (GlazeWM): the #1 silent killer. Tiles windows into identical
  side-by-side halves, can push them fully off-screen, and reverts the bot's
  SetWindowPos. If the user mentions a tiler, verify layout immediately —
  don't launch first. Don't restart the tiler for the night; manual arrange.
- Zero detections: fix GEOMETRY first (off-screen/resized windows), then THEME
  (templates assume classic Vortex theme + standard Nexus dark theme; custom
  themes never match — replace the PNG with a fresh screenshot of the real
  button), then THRESHOLDS (lower = easier match, e.g. --web-dl-match-threshold
  0.75). Do NOT jump to thresholds before checking geometry.
- Vortex download internals: in-progress downloads are __vortex_tmp_N files,
  renamed to the final name on completion. A tmp file frozen at the same size
  for minutes = stuck download holding a parallel slot — cancel it in Vortex's
  Downloads tab (right-click → remove), or it can stall the queue all night.
- %APPDATA%\Vortex\network.log is the no-screen way to verify activity:
  `success - getDownloadURLs` = Vortex obtained direct URLs, getCollection
  DownloadLink = collection archive fetch, getUserInfo = logged in. tail it
  with grep for download|nexus|error.
- Non-premium reality: ~1.5-2 MB/s plus a per-file wait timer. Huge collections
  take multiple nights; the bot just continues where it left off.
- Nexus TOS prohibits automated downloads — ban risk, user's call (disclosed).

## Support files

- scripts/window_layout_check.py — enumerate monitors + visible windows,
  flags off-screen windows. Run BEFORE every launch.
- references/smnexusautodl-internals.md — CLI args with defaults, button asset
  table, full state-transition notes, and the observed diagnosis transcript.
