# SMNexusAutoDL internals (from source read, v1.0.0)

Repo: https://github.com/Mimocro/sm-nexus-nuto-dl (releases ship dist.zip;
source has main.py + utils/). State machine rewrite of jaylann/NexusAutoDL.

## CLI args (click) with defaults

    --browser [chrome|firefox|edge|]      (opens via `start <browser> -new-window`)
    --vortex                              Vortex-side logic (WAIT_FOR_VORTEX_OR_CONTINUE first)
    -v, --verbose
    --monitor N                           default: primary only (even on multi-monitor)
    --no-click-here                       Wabbajack only — skips the click-here wait state
    --vortex-dl-match-threshold 0.8       Vortex Download button
    --vortex-cont-match-threshold 0.9     Vortex "Continue" (re-download prompt)
    --web-dl-match-threshold 0.8          Nexus site "slow download" button
    --click-here-match-threshold 0.9
    --understood-match-threshold 0.9      adult-content "Understood" (author unsure it exists)
    --staging-match-threshold 0.9         Vortex staging prompt (author unsure)
    --wait-timeout-vortex 7.0 / web 4.0 / click-here 6.0
    --scan-interval-vortex 0.2 / web 0.5 / click-here 0.5
    --post-click-delay 2.0

Lower threshold = easier match. Templates are matched RGB-exact (no grayscale)
so theme/color changes break matching.

## Button assets (assets/ folder, 3 alternates each)

    vortex_dl   VortexDownloadButton{1,2,3}.png   (searched ONLY inside Vortex window bbox)
    web_dl      WebsiteDownloadButton{1,2,3}.png  (Nexus slow download)
    click_here  ClickHereButton{1,2,3}.png
    vortex_cont VortexContinueButton{1,2,3}.png
    understood  UnderstoodButton{1,2,3}.png
    staging     StagingButton{1,2,3}.png

Assumes CLASSIC Vortex theme + standard Nexus dark theme. Custom themes need
replacement PNGs (crop a screenshot of the real button).

## State machine (Vortex mode)

    INIT --(vortex?)--> WAIT_FOR_VORTEX_OR_CONTINUE
    WAIT_FOR_VORTEX_OR_CONTINUE scans ONLY: understood, staging, vortex_cont,
        vortex_dl (bbox-limited to the Vortex window). NO web scan here.
        Timeout ~7s -> reset to INIT (the idle loop).
    CLICK_VORTEX / CLICK_CONTINUE -> WAIT_FOR_WEB
    WAIT_FOR_WEB scans: understood, staging, web_dl (slow download).
    CLICK_WEB -> WAIT_FOR_CLICK_HERE (skipped if --no-click-here)
    CLICK_NEXT -> PROCESS_COMPLETE (sleeps post-click-delay) -> INIT -> repeat

Key consequence: the cycle NEVER starts on a web page. A Vortex-side Download
button must be visible first. If the user is sitting on a Nexus page with
nothing clickable in Vortex, the bot idles in WAIT_FOR_VORTEX_OR_CONTINUE
forever — that's not a bug, it's the design.

## Window behavior

- _prepare_browser: opens `start <browser> -new-window about:blank`, finds hwnd
  by title/class, SetWindowPos to primary (0,0), SWP_NOSIZE (keeps last size).
- _prepare_vortex: only when monitors list > 1 — with default --monitor the
  list is [primary] only, so it SKIPS positioning; user must place Vortex
  manually (small, corner). With --monitor N it repositions Vortex to that
  monitor at (+50,+50), still without resizing.
- When it clicks the Vortex Download button it first sends Alt (menu) then
  Ctrl+W to the browser to close the finished tab (keeps 2 tabs max).

## Observed diagnosis transcript (2026-08-23)

Symptom: bot launched with --browser firefox --vortex -v; logged repeated
"Timeout in state WAIT_FOR_VORTEX_OR_CONTINUE. Resetting." every ~8s for 5+
minutes; zero detections; downloads not progressing.

User report: "i have glazewm running rn, is that stopping it" — correct.

Evidence gathered (order matters):
1. tasklist / Get-Process / wmic for glaze*: NO process found — but windows
   still showed a tiled layout. Tiler had exited (or crashed) AFTER applying
   the layout, leaving plain Win32 windows frozen in tiled positions.
2. EnumWindows geometry: Firefox at (-6,0) 1292x1398 and Vortex at (1274,0)
   1292x1398 — IDENTICAL sizes side by side = tiling telltale. Firefox 99%
   off-screen -> invisible to the bot's mss capture of the primary monitor.
3. Monitors: primary 2560x1440 @ 100% DPI, secondary 1920x1080 at x=3840.

Fix: quit the tiler for the night (don't restart), manually arrange (Vortex
small in a corner, browser fully on primary), relaunch the bot. Verified the
bot itself was healthy (PyInstaller onefile = 2 procs, same start time).

Lesson: check LAYOUT (window rects), not just processes. Identical window
sizes + side-by-side = tiling leftover even with no WM process alive.
