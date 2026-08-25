---
name: windows-process-diagnostics
description: Use when the user asks "is it frozen?" on Windows.
---

# Windows process diagnostics (from git-bash)

The user's host runs Windows with git-bash (MSYS) as the terminal shell. Answering "is it frozen?" / "is X hung?" requires PowerShell, NOT bash builtins or tasklist.

## When to use

- User asks "is it frozen?" / "is X hung?" / "is the editor/backend still responding?"
- Any check for non-responding, wedged, or idle-but-alive processes on this Windows host
- Before killing or restarting anything: verify what is actually running first

## Diagnostic ladder (fastest first)

1. **Hermes-tracked background processes** — `process` tool action=list. Only shows processes Hermes started; NOT system-wide. An empty list proves nothing about the OS.
2. **The actual "frozen" test** — non-responding check:
   `Get-Process | Where-Object { -not $_.Responding }`. Anything listed here is genuinely hung at the OS level.
3. **Is the app even running?** — match by name (`Get-Process | Where-Object { $_.Name -match 'godot|llama' }`). If the process does not exist, the app is CLOSED, not frozen (e.g. Godot absent = editor closed; there is no hang to diagnose).
4. **GPU state** — perf counters:
   `\GPU Engine(*)\Utilization Percentage` (active compute) and `\GPU Adapter Memory(*)\Dedicated Usage` (VRAM). A loaded-but-idle server shows VRAM in use with ~0 engine utilization — that is idle, not hung.
5. **Known service health endpoints** — llama-swap: `curl -s http://127.0.0.1:9081/health` (expect OK). Rig-specific llama/GPU/TDR detail lives in the `rocmfpx-requant` skill.

## The golden rule: write a .ps1 file, never a PowerShell one-liner

MSYS mangles inline PowerShell: `$` vars get path-converted (`$_` becomes `/c/...`), hashtables `@{...}` and `$()` break the parser, backticks inside double quotes make bash attempt command substitution and die with `unexpected EOF` (observed 2026-08-17), and `//FO`-style flags are rejected by Windows tools. Anything containing `$`, `{}`, or backticks MUST go in a script file:

```bash
# write the full PowerShell to a temp file (no escaping needed), then:
powershell -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\<user>\AppData\Local\Temp\check.ps1'
```

Short commands without `$` are safe inline (e.g. `powershell -NoProfile -Command "Stop-Process -Name x -Force"`).

## Pitfalls

- **FALSE NEGATIVE: `tasklist //FO CSV` fails SILENTLY in git-bash.** The `//` escape is rejected ("Invalid argument/option - '//FO'"); with stderr piped to /dev/null the failure vanishes, grep matches nothing, and you report "no processes" while the process IS running (observed 2026-08-08: concluded no llama-server, it was up with 5.8 GB). ALWAYS verify the diagnostic command itself succeeded (exit code / stderr visible) before trusting a "nothing found" result. Plain `tasklist` (no flags) works; `wmic` is gone on modern Windows.
- **`process` tool list is Hermes-only** — use PowerShell for system-wide state.
- **Idle != frozen.** A loaded model server (llama-server holding 5+ GB RAM) at 0% GPU engine utilization is normal idle, not a hang. Check `Responding` + engine utilization before declaring anything frozen.
- **Get-Counter needs `-SampleInterval 1 -MaxSamples 2`** and a `CookedValue -gt 1` filter to see GPU engine usage; without sampling intervals you get one stale sample.

## Scripts

- `scripts/frozen_check.ps1` — drop-in diagnostic: non-responding processes, game/editor/llama processes with RAM+Responding, top-CPU list, GPU utilization + VRAM. Copy to %TEMP% and run with `powershell -NoProfile -ExecutionPolicy Bypass -File`.

## References

- `references/crash-forensics-eventlog.md` — when the question is "what crashed / why the timeouts" rather than "is it frozen": Kernel-Power 41/42/107, WER P1/P2 bugcheck extraction via XML (TDR storm = 0x141 signature), nssm stop/start forensics, sleep/resume ROCm wedge, training-job detection via process tree.

## Related

- `rocmfpx-requant` — rig-specific llama-server / GPU / TDR diagnostics and kill procedures
