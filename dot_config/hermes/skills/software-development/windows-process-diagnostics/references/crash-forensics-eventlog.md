# Windows crash & outage forensics (event logs)

Context: this box ("theseus", RX 7700 XT / RDNA3). Use when the user reports unexplained
timeouts, terminal crashes, or slowdowns — reconstruct what actually happened from Windows
event logs before theorizing.

## Tooling rules (from git-bash)

- `wevtutil qe ... /f:text` emits UTF-16LE → grep prints "Binary file (standard input)
  matches". Pipe through `iconv -f UTF-16LE -t UTF-8`, or skip wevtutil and use
  PowerShell (below). The iconv route can silently empty output if wevtutil errors — check
  exit codes.
- NEVER inline PowerShell containing backticks in git-bash: bash attempts command
  substitution inside double quotes → `unexpected EOF while looking for matching '`'`
  (observed 2026-08-17). Backticks appear in PS format strings like
  `"$($_.Message -split \"`n\")[0]"` — write a .ps1 file instead (golden rule in SKILL.md).
- `Get-WinEvent` returns LOCAL time; wevtutil returns UTC — do not mix when correlating.

## Event signatures to query

| Question | Query | Read the result |
|---|---|---|
| Unexpected reboot? | System, ProviderName='Microsoft-Windows-Kernel-Power', Id=41 | Properties[2] = bugcheck code (0 = clean-ish/unknown) |
| BSOD details | System, ProviderName='Microsoft-Windows-WER-SystemErrorReporting', Id=1001 | Message: bugcheck hex + minidump path (C:\WINDOWS\Minidump\*.dmp) |
| Sleep / resume | Kernel-Power Id 42 (sleep) / 107 (resume) | timestamps around the failure window |
| Service stop/start forensics | Application, ProviderName='nssm' | 1040 STOP received, 1011/1023/1027 kill-tree — shows exactly when and which PIDs |
| App crash burst | Application, ProviderName='Windows Error Reporting' | see WER section below |

## WER "Fault bucket" events — extract P1/P2 via XML

The message's first line is useless ("Fault bucket , type 0"). The data lives in EventData
P1/P2; text parsing won't reach it. Must use XML + namespace:

```powershell
$xml = [xml]$_.ToXml()
$ns = New-Object System.Xml.XmlNamespaceManager($xml.NameTable)
$ns.AddNamespace('e', 'http://schemas.microsoft.com/win/2004/08/events/event')
$p1 = $xml.SelectSingleNode('//e:EventData/e:Data[@Name="P1"]', $ns)
```

For LIVE KERNEL reports (WER source, hundreds within seconds), P1/P2 are BUGCHECK CODES:

- 141 = VIDEO_TDR_FAILURE (GPU driver reset) — a storm of these = TDR storm; the display
  stack goes down with it
- 144 = VIDEO_ENGINE_TIMEOUT_DETECTED
- 124 = WHEA_UNCORRECTABLE_ERROR (hardware-level)
- 3b = SYSTEM_SERVICE_EXCEPTION (kernel AV — seen as an actual BSOD)
- a1000001 / a2000002 = AMD-specific

A burst of ~100+ WER events in 1-3 s with the same code is ONE incident, not many crashes.
Group by P2 (address) to distinguish events. Correlate with what happened right before
(a GPU-heavy job starting, a service restart).

Observed 2026-08-17: 120 WER live-kernel reports (141/144/124/AMD codes) ~1 min after an
Unsloth fine-tune started; the TDR storm crashed wezterm (GPU-rendered terminal).
"Terminal crash" + "driver storm" + "something grabbed the GPU" is one story, not three.

FIX for load-phase TDR storms (ROCm load/dequant kernels routinely exceed the 2 s watchdog):
HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers → TdrDelay = 15 (REG_SZ), reboot.
Applied 2026-08-17: the same Unsloth job that stormed at TdrDelay=2 then loaded cleanly.
Note: this only raises the watchdog — a storm MID-run (not during load) still signals a real
driver/hardware problem; diagnose, don't just paper over it.

## "N sequential timeouts" diagnosis (local LLM rig)

1. Check sleep/resume: Kernel-Power 42/107 around the window + Application log nssm
   POWEREVENT ("received POWEREVENT control").
2. RDNA3 ROCm servers wedge across sleep/resume: process alive, VRAM resident, /health may
   still answer, but generations never complete → every request times out. Fix = recreate
   the server process (service restart / health-check respawn). Full rig detail in the
   `llama-swap-service` skill.
3. Check a competing GPU job (next section) — that is contention, not a crash.

## Power settings: display-off vs sleep (compute safety)

Display-off does NOT stop compute — the GPU keeps crunching with the monitor dark. Only actual
sleep (S3 / modern standby) wedges the ROCm stack. Verify the plan instead of assuming:

- `Win32_PowerSettingData` (root/cimv2/power) is NOT available on this box ("Invalid class",
  HRESULT 0x80041010) — do not use it.
- Read the timeouts by wrapping powercfg in PowerShell (re-encodes its UTF-16 output; piping
  powercfg straight into git-bash grep yields mojibake or silent empty):
  `powershell -NoProfile -Command "powercfg /q SCHEME_CURRENT SUB_VIDEO VIDEOIDLE; Write-Output '==='; powercfg /q SCHEME_CURRENT SUB_SLEEP STANDBYIDLE"`
  Parse "Current AC Power Setting Index" hex: 0x12c = 300 s (display off), 0x0 = never (sleep).
- Observed 2026-08-17 on this box: display 300 s / AC sleep 0 (never) — display-off is fine;
  the remaining sleep risk is MANUAL sleep (a 14 s manual sleep+resume wedged the resident
  llama-server → 8 sequential timeouts that evening).

## Training-job detection (is a fine-tune running?)

`Get-CimInstance Win32_Process`, filter python/torch/accelerate/wandb/unsloth, print
CommandLine (truncate ~160 chars). Patterns:

- ONE fine-tune = 2 python processes, same script, same start second: a venv launcher
  (0 CPU, e.g. `.unsloth\studio\unsloth_studio`) + the real trainer (Python312, CPU
  seconds climbing, 1.5+ GB WS). Two processes ≠ two jobs.
- The bash ancestor's CommandLine carries the cwd (e.g. /c/AI/unsloth-dataset) and full
  invocation — walk the PPID chain to find it.
- CPU burn snapshot (`Get-Process | Sort-Object CPU -Descending`) + working set tells the
  busy trainer from wrappers.
- Per-process GPU memory counters (`\GPU Process Memory\*`) failed to enumerate on this
  box in one session (possibly post-TDR-storm driver state) — fall back to adapter memory
  counters + CPU burn rather than concluding "no GPU data".

## Cautions

- Do not trust a single log read: wevtutil-vs-Get-WinEvent timezones, "Binary file matches"
  traps, and empty greps can all lie. Cross-check ≥2 sources (WER + Kernel-Power + nssm)
  before declaring a cause.
