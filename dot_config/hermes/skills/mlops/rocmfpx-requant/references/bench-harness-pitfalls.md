# Bench harness pitfalls: MSYS process management + AMD TDR diagnostics

Session 006/007 (2026-08-07) detail behind the SKILL.md pitfalls. Two debugging
sagas: (A) the orphaned-server pileup that invalidated three bench runs, and
(B) the AMD driver-timeout (TDR) triage that closed the session.

## A. The orphaned-server saga (29 llama-servers, one port)

### Symptom
A 25-combo bench suddenly measured EVERY combo at ~24-28 tps (vs ~285-305
minutes earlier), with scattered garbage rows (`predicted_n=1`, tps=1e6) and
one FAIL-start. A probe with nothing else running still read 22.3 tps. User
reported seeing multiple llama-servers in Task Manager.

### Root cause (two compounding bugs)
1. `taskkill //F //IM llama-server.exe` fails under `MSYS_NO_PATHCONV=1`:
   the `//F` is passed literally (NO_PATHCONV disables the `//` -> `/`
   translation), Windows taskkill rejects it ("Type TASKKILL /? for usage"),
   and `>/dev/null 2>&1` hid the error. So every "cleanup" was a no-op.
2. `kill -9 "$srv"` kills the bash SUBSHELL pid (`$!` of the `(cd ... &&
   ./llama-server.exe ...) &`), not the Windows exe. The server survives.

Consequence: every combo's server became an orphan. Because llama.cpp binds
with SO_REUSEADDR, up to N servers stacked on 127.0.0.1:9086; the kernel
routed each curl to an arbitrary one. /health passed against whichever
healthy server answered, warmup and measure could hit different servers, and
all servers shared the GPU -> uniform ~25 tps plus random 1-token responses.

Notable: an early "cold 81 tps vs warm 298 tps" finding was actually the
SAME server measured cold-then-warm (the "kill" before the second run had
silently failed) — the JIT story was real but the two-process framing was
wrong.

### Detection commands (use a .ps1 file for anything with `$_.`)
```
# count of llama-server processes (want 0 after cleanup, 1 during a run)
tasklist | grep -ci llama-server
# listeners on the bench port (want exactly ONE LISTENING pid)
netstat -ano | grep ":9086"
# identify whose servers they are — bench orphans carry the exact bench flags
# powershell -File list-servers.ps1:
Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" |
  ForEach-Object { '{0} | {1}MB | {2}' -f $_.ProcessId,
    [math]::Round($_.WorkingSetSize/1MB), $_.CommandLine }
```

### The fix (baked into bench-lfm25.sh)
```
killservers() {
  powershell -NoProfile -Command "Stop-Process -Name llama-server -Force -ErrorAction SilentlyContinue" >/dev/null 2>&1
  sleep 2
}
```
Call it before each server start, after each measure, and at script end.
Verified: killed 27/29 orphans in one pass. Inline PowerShell is safe only
when the command has NO `$` variables (MSYS mangles `$_` -> `/c/AI.X`);
otherwise write a .ps1 file and run with
`powershell -NoProfile -ExecutionPolicy Bypass -File C:/AI/<x>.ps1`.

### Measurement sanity retry (also in bench-lfm25.sh)
After parsing the response: if `predicted_n < 16` OR tps > 9000 OR parse
error -> the request hit a busy/loading/wrong server. Kill, restart the
server, re-warm (64 tokens), settle 2s, re-measure. Up to 3 attempts. Log
`retry <model>/<quant> attempt N`.

### Bench script evolution (v1 -> v4)
- v1: no warmup -> cold-JIT contaminated (81 tps 8B FP4).
- v2: 8-token warmup, no pre-burn, broken taskkill -> cold-clock + orphans.
- v3: pre-burn 1024 tok + 64-tok warmup + settle, still broken taskkill ->
  orphans visible; 29 servers found; garbage rows identified.
- v4: killservers() + sanity retry. Post-DDU run 4 validated the harness:
  2.6B + 8B rows all real; 1.2B Q3/FP4F/FP4C/Q6 exposed broken-quant + 
  zombie-steal failures (section C below).

### MSYS environment gotchas that compounded this
- `MSYS_NO_PATHCONV=1` persists in the terminal session across calls — an
  export in one command breaks `//`-style args (cmd //c, taskkill //F) in
  later commands. Check with `echo $MSYS_NO_PATHCONV`.
- MSYS cygheap fork corruption in long-running bash (hours of process churn):
  "cygheap read copy failed" in logs, children intermittently fail to spawn.
  Fresh bash per long job; keep fork count low in hot loops.

## B. AMD driver timeouts (TDR) — RESOLVED: DDU + driver reinstall (2026-08-07)

Situation: after the reboot, the user saw 5 driver timeouts during normal
desktop use + chat (one even fired mid-conversation). Resolution: FanControl
killed + shader caches cleared + **DDU clean reinstall of the display driver
→ zero timeouts since**. The old driver install itself was the corrupted
component (likely from the earlier force-kill pileup / crashes).

### TDR fallout: leaked VRAM → cudaMalloc OOM on a "12GB free" card
The most destructive after-effect: a ~2.6GB model buffer alloc failed with
`cudaMalloc failed: out of memory` while the server init reported 12126 MiB
free. TDR resets leak VRAM in the driver, and the leaks are INVISIBLE to
live-process counters: `Get-Counter '\GPU Process Memory(*)\Dedicated Usage'`
showed only ~2.2GB in use across all processes. Small allocs (~400MB, the
1.2B model) still succeeded; multi-GB contiguous allocs failed. Only a
driver reset (DDU reinstall, or reboot IF the driver state itself is
healthy) reclaims it. Note: `rocm-smi` is NOT shipped with this Windows
ROCm install (`C:\Program Files\AMD\ROCm\7.1\bin` has no smi binary) — the
PowerShell performance counters are the VRAM-usage tool:
```
Get-Counter '\GPU Process Memory(*)\Dedicated Usage' -SampleInterval 1 -MaxSamples 2
Get-Counter '\GPU Adapter Memory(*)\Dedicated Usage' -SampleInterval 1 -MaxSamples 2
```
(Dedupe the double samples; sort by CookedValue; filter >50MB.)

### DDU does NOT remove HIP/ROCm
DDU only uninstalls the display driver + Adrenalin. The ROCm SDK is a
separate install and survives untouched: verified `C:\Program Files\AMD\ROCm\7.1\bin\amdhip64_7.dll`
present post-DDU, and llama-server (ROCm build) ran fine immediately after.
If a DDU'd machine suddenly "lost HIP", check that path before reinstalling
anything.

### Stop-Process is not a guarantee either
A llama-server wedged in a GPU/driver call (post-TDR, mid-kernel) survives
`Stop-Process -Name llama-server -Force` AND taskkill — observed: the 1.2B
FP4_COHERENT orphan (started 17:32) refused repeated kills and only died to
the DDU reboot. Verify with `Get-NetTCPConnection -LocalPort 9086 -State
Listen` (exactly one owning PID) when a kill seems to have not taken.

### What the logs showed (and what their ABSENCE means)
- ZERO Event 4101 (Display), zero amdkmdag errors, zero WHEA 18/19 in the
  System log despite visible "timeouts" — classic TDR events were NOT being
  logged. When the user sees timeouts but no 4101, consider: Adrenalin toast
  vs real TDR, or a log that is being cleared/disabled.
- Driver: 32.0.31035.1003 (2026-07-23), RX 7700 XT. Also present: SudoMaker
  Virtual Display Adapter (virtual display driver — a known TDR cocktail
  ingredient alongside wallpaper engines).

### Suspects ranked (diagnostic order)
1. FanControl GPU fan control: polls the GPU via SMBus/I2C-style access; a
   known RDNA3 TDR trigger. User killed it — first test lever. (If it was the
   cause, use Adrenalin's own fan curve instead.)
2. Corrupted AMD shader caches from force-killing processes mid-kernel
   (today's 29-server pileup did exactly this). Cleared:
   `%LOCALAPPDATA%\AMD\DxCache` (was 136.7MB) and `\AMD\VkCache` (83.9MB) —
   both rebuild automatically. No GLCache/GpuCache dirs on this box; no
   separate HIP/ROCm cache dirs found (HIP kernels JIT per-process here).
3. llama-swap spawning a fresh HIP backend per chat message (NSSM
   auto-start; every message = new GPU context init under wallpaper +
   RadeonSoftware load). If timeouts correlate with messages, this init path
   is the common denominator.
4. Driver-level issue -> DDU clean reinstall as the escalation — and in this
   episode, the actual resolution.

### TDR query (tdr-check.ps1 pattern)
```
Get-WinEvent -LogName System -MaxEvents 1500 | Where-Object { $_.Id -eq 4101 }
Get-WinEvent -LogName System -MaxEvents 800 | Where-Object { $_.ProviderName -match 'amd|Display' -and $_.Level -le 3 }
Get-WinEvent -LogName System -MaxEvents 800 | Where-Object { $_.ProviderName -match 'WHEA' -and $_.Id -in @(18,19) }
Get-CimInstance Win32_VideoController | Select Name, DriverVersion, DriverDate
```

## C. Post-DDU bench (run 4): broken-quant + zombie-steal diagnosis

Run 4 on the fresh driver: 2.6B all 5 quants REAL (161.4 / 100.2 / 155.7 /
147.2 / 106.7 tps, 256 tok each), 8B Q2/Q3 real (203.8 / 119.5) — but 1.2B
Q3/FP4F/FP4C/Q6 still `1e6/1` garbage while 1.2B Q2 measured a real 282 tps.
Per-quant files, NOT the driver: same quant types on 2.6B were fine.

Signature split (from the combo server logs + response JSON):
- **FP4_FAST (broken FILE)**: the combo's own server died on the WARMUP —
  `eval time = 0.00 ms / 1 tokens (1000000.00 tps)`, `stop processing:
  n_tokens = 14` — first sampled token was EOS. Prefill real, content empty.
- **FP4_COHERENT (zombie-steal)**: its own server generated 64 real warmup
  tokens (243 tps), but the 256-token measure task NEVER appeared in its
  log — yet a response came back (30-token prefill, then 1 token @ 1e6). A
  stale server sharing 9086 (SO_REUSEADDR, Stop-Process-resistant) answered
  the measure. The CSV row is garbage even though the file is fine.

So "garbage row" is two different diseases. Decode order: (1) read the
combo's OWN server log — did the measure task arrive? (2) did the warmup
itself die at 1 token? (3) cross-check the same quant type on another model.
File-mtime check (1.2B quants 14:42, last-good run 14:52) proved the files
were NOT rebuilt — execution-side, not re-quantization. Fix: re-quantize the
broken types from the known-good BF16 + hard-verify sole 9086 ownership per
combo. Imatrix is NOT relevant to EOS-first (calibration ≠ decode
correctness).
