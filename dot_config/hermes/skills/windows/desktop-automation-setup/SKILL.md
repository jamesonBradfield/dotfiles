---
name: desktop-automation-setup
description: Use when setting up desktop bots that drive the real cursor.
---

# Desktop Automation Bot Setup

Third-party tools that automate the real desktop (cv2.matchTemplate clickers, download bots, macro recorders) for unattended/overnight runs. NOT for Hermes' own background `computer_use` driver — that is the bundled `computer-use` skill.

## Golden rules

1. These bots move the REAL mouse cursor and click whatever matches. NEVER launch them while the user is at the PC, and never launch a full run as "verification". `--help` / `--version` is the safe smoke test; a real run hijacks the desktop.
2. Supervised test first: watch the bot handle 2-3 real items before any unattended overnight run. The repo README almost always says this; enforce it anyway.
3. The PC must stay awake, unlocked, and untouched overnight: check `powercfg` sleep + video idle (AC) and Windows lock-after-idle before promising an unattended run.
4. Fixed-size image templates are resolution/DPI-sensitive. Check DPI scaling (100% is ideal) before setup — non-100% scaling breaks matchTemplate silently, and users blame the bot.
5. If the bot launches a browser, it uses the browser's DEFAULT PROFILE — the target site's login must be in that profile. Ask the user which browser has the login (single clarify question) instead of assuming.
6. Read the tool's source before running it. READMEs go stale (window positioning, thresholds, defaults live in the code). The state machine and auto-positioning behavior are only reliably visible in source.

## Setup workflow

1. Fetch tool: GitHub releases API (`api.github.com/repos/<owner>/<repo>/releases`) to find the latest release asset; prefer zip; verify size.
2. Check system prereqs in parallel: the app the bot integrates with (install path + game profile dirs, e.g. `%APPDATA%/<app>`), browsers present, drives (`df -h` — install off a tight C:), monitors + DPI via python ctypes (`GetSystemMetrics(80)`, `GetDpiForSystem()`), power state (`powercfg /getactivescheme`, `powercfg /query SCHEME_CURRENT SUB_VIDEO`).
3. Extract next to the exe: any `assets/` (button templates) MUST stay adjacent to the exe — the tool fails hard if not.
4. Read source: `curl` main.py from the repo, map the state machine, button-asset families, match thresholds, and window-positioning code (which monitor, does it move or only resize).
5. Create a launcher `.bat` (cd to tool dir, exe + args, `pause`) and a plain-text CHECKLIST.txt for the user (ASD-STE100-ish, steps + stop key + caveats).
6. Verify without launching: exe `--help` confirms flag validity; ad-hoc temp-script check (tempfile with `hermes-verify-` prefix, run, unlink) confirms file deps, adjacent assets, launcher content. State explicitly that this is ad-hoc verification, not a suite.
7. Disclose the TOS/ban risk and the throughput ceiling (e.g. Nexus slow downloads ~1.5-2 MB/s + per-file wait → a huge collection needs multiple nights; it resumes).

## Pitfalls

- Script may auto-position windows per its own logic (e.g. browser to primary-monitor top-left, app to second monitor) — tell the user to pre-size windows small; the bot moves but often does not resize.
- Default match thresholds in code may differ from README (e.g. vortex_dl 0.8 vs "0.9" documented). If a button is missed, LOWER the threshold or replace the template PNG with a screenshot of the actual button — replacing assets is more reliable than threshold fiddling.
- Multi-monitor: the capture area may default to primary only while the bot searches other windows — read `_define_capture_area`/monitor selection code before assuming.

## Support files

- `references/smnexusautodl.md` — SMNexusAutoDL session detail: install location, state machine, button families, this user's machine facts.
