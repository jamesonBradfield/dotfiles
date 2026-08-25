---
name: apollo-sunshine-streaming
description: Diagnose Apollo/Sunshine Moonlight streaming on desktop.
---

# Apollo/Sunshine (Moonlight) streaming on the Windows host

## When to use
- User reports Moonlight/Apollo connection, streaming, virtual-display, headless, or display-power problems ("no virtual display", "monitors don't turn off", "black stream", "resolution wrong").
- Setting up or tuning: new clients, per-client display modes, encoders, headless streaming.

## Topology (as of 2026-08)
- Host: desktop rig (B550M Pro4, RX 7700 XT, Radeon). Apollo 0.4.6 (SudoMaker package) installed at `C:/Program Files/Apollo/` — the executable is `sunshine.exe` inside that folder.
- Named clients in Apollo: `deck` (Steam Deck), `theseus-jr` (Acer Spin 514, Moonlight client). The laptop is a CLIENT; all virtual-display machinery lives on the host.
- Virtual display driver: SudoMaker Virtual Display Adapter (IddSampleDriver fork), PNP `ROOT\DISPLAY\0000`. It enumerates as an extra "GPU" in Win32_VideoController — that is normal, not a broken device.
- Virtual displays are created on client connect and REMOVED on disconnect. They never exist at idle.

## Files
- `C:/Program Files/Apollo/config/sunshine.conf` — user config overrides (dd_* options, encoder, server_cmd).
- `sunshine.log` — current session; `sunshine.log.backup` — previous session (usually bigger; holds the interesting history). Both grow/rotate per Apollo restart.
- `sunshine_state.json` — per-client settings under `named_devices[]`: `always_use_virtual_display`, `display_mode`, `perm`.
- `apps.json` — streamable apps (Desktop, Steam Big Picture); each entry has `virtual-display: true`.
- Config UI: https://localhost:47990

## Virtual display semantics (Apollo 0.4.6, from upstream docs/configuration.md)
- `dd_configuration_option` choices: `disabled` / `verify_only` (verify active only) / `ensure_active` (activate if inactive — does NOT disable other displays) / `ensure_primary` (activate + make primary) / `ensure_only_display` (activate + DISABLE all others). User's rig uses `ensure_active`; the log can still show the topology going virtual-only.
- `dd_config_revert_on_disconnect = enabled` → virtual display removed + physical topology restored when the last client disconnects. Consequence: the virtual display NEVER appears in Windows Display Settings outside an active stream. A user reporting "no new display in Windows" is often checking at the wrong time — verify DURING a live session.
- The virtual display's friendly_name is the client's Apollo name (e.g. "theseus-jr").
- Client-requested mode is logged: `Display mode for client [theseus-jr] requested to [1280x720x60]`.

## Log signatures (grep sunshine.log / sunshine.log.backup)
- `Virtual Display created at \\.\DISPLAY6` — creation event. High display numbers (DISPLAY6) are normal; Windows reuses stale numbers.
- `Display mode for client [X] requested to [WxHxFPS]` — what the client asked for.
- `Active topology before any changes:` + `Currently available devices:` — a device with `"info": null` is INACTIVE (turned off). A single-element topology = virtual-display-only (physicals dark).
- `Will compute new display device topology` / `change is needed: false` — Apollo decided no change needed.
- `Capture size : 1280x720` + `Virtual Desktop : 1280x720` on the encoder block — AMF captured the virtual display; hard proof it was genuinely active in Windows.
- `CLIENT CONNECTED` / `Session resuming for app [Desktop].` — stream established.
- `HDR reverted for display` + `Virtual Display removed successfully` — disconnect cleanup.
- `Force stop from system tray` / `Resetting display device config from system tray` — user manually aborted. A pattern of quick aborts (~15-20s after connect) means something looked wrong to the user even when the logs read clean — ask what they saw.

## Diagnosis workflow
1. Confirm which machine you're on (Win32_ComputerSystem) before assuming the client is the problem.
2. Read config: sunshine.conf + sunshine_state.json (per-client flags like always_use_virtual_display).
3. Read logs: tail sunshine.log; grep sunshine.log.backup for the client name + "Virtual Display".
4. Check live display state with scripts/activescreens.ps1 (run as `powershell -NoProfile -ExecutionPolicy Bypass -File`).
5. Check Windows System event log for display/TDR errors: Get-WinEvent filtered on provider/message matching display|amd|dxgkrnl|kernel-pnp.
6. Ask the user what they SEE — their observation disambiguates clean-looking logs (black stream? monitors stay lit? no new display? no connection?).
7. Live repro: have the user connect and KEEP the stream connected, then run activescreens.ps1 + log tail while it is up. This distinguishes "Windows never had the display" from "user looked at the wrong moment" (revert-on-disconnect removes it instantly).

## Pitfalls
- MSYS/git-bash mangles `$_` (and `$()`) inside double-quoted PowerShell one-liners (becomes `/c/AI.DeviceName` garbage) — ALWAYS write the .ps1 to a file and run with `-File` instead of `-Command`.
- Win32_DesktopMonitor / Win32_VideoController do not show active/attached state reliably — use Screen::AllScreens for ACTIVE displays only.
- A virtual-only topology means Windows deactivated the physicals, but the monitors themselves may still show a bright "no signal" screen — "display turned off" ≠ "monitor powered off".
- Known upstream issues (check GitHub ClassicOldSong/Apollo, filter open): AMD + virtual display black screen (e.g. #1166 "error: -1", Apollo 0.4.6), virtual display disconnecting from Windows (#1235), cursor disappearing (#1429).

## Scripts
- scripts/activescreens.ps1 — lists ACTIVE Windows displays (device name, bounds, primary). Run during a live stream to prove the virtual display exists in Windows.
