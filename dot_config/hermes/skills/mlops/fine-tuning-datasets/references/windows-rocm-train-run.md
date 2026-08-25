# Running the Unsloth fine-tune on Windows (ROCm, RX 7700 XT)

Context: train_gemma4.py in C:/AI/unsloth-dataset, first successful run 2026-08-17 after a
TDR-storm failure.

## Launch (background, tail-able log)

Wrap in a login shell so .bashrc env applies (BNB_ROCM_VERSION=714, ROCm paths), redirect to a
log, run via terminal(background=true, notify_on_complete=true):

    bash -lic 'cd /c/AI/unsloth-dataset && PYTHONUNBUFFERED=1 "C:/Users/mcraf/.unsloth/studio/unsloth_studio/Scripts/python.exe" train_gemma4.py > train_run.log 2>&1'

Verify after ~2 min: log file size growing AND a python child with multi-GB working set
(training is a Python312 child, not the launcher).

## Process/env anatomy

- The studio venv python.exe is a SHIM: it spawns the base interpreter
  (C:/Users/mcraf/AppData/Local/Programs/Python/Python312/python.exe) with the venv's
  site-packages on sys.path. Two python processes, same script, same start second = ONE job
  (launcher ~0 CPU + real trainer). Do not double-count jobs.
- Env split: torch 2.11.0+rocm7.13.0 / datasets live in Python312 base site-packages;
  unsloth / peft / transformers 5.5.0 / bitsandbytes / triton_windows live in the studio
  venv's Lib/site-packages. Both must be importable — run through the shim, or set PYTHONPATH
  to the venv site-packages when launching the base interpreter directly.
- `BNB_ROCM_VERSION=714` comes from .bashrc; the startup warning "loading
  libbitsandbytes_rocm714.dll" is benign.

## Log quirks

- Output is BLOCK-buffered even with a file redirect: the log stays empty for minutes, then
  jumps in chunks. `tail -f` looks dead between flushes — watch the FILE SIZE
  (`ls -la train_run.log` twice a minute), not the visible lines.
- tqdm progress bars are one giant \r line, so `tail -n` shows almost nothing useful.
- Success markers early in the log: `torch ... | cuda.available = True | bf16_supported =
  True`, `GPU: AMD Radeon RX 7700 XT | VRAM 12.9 GB`, then "Loading weights" at 50-90 it/s.

## TDR storms during load — the fix

Symptom: driver resets every ~2 s while the model loads (ROCm dequant kernels exceed the GPU
watchdog); ~120 WER live-kernel reports (0x141/0x144/0x124/AMD codes) within seconds; GPU-
rendered apps (wezterm) die. Diagnosis detail: windows-process-diagnostics
references/crash-forensics-eventlog.md.

Fix (applied 2026-08-17, worked): raise the watchdog —
HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers, TdrDelay = 15 (REG_SZ), reboot.
The same job that stormed at TdrDelay=2 then loaded cleanly.

## Progress reading

- Step 1 timing is warmup-dominated (kernel autotune / Triton warmup / cudagraph capture): on
  this box step 1 took 7:43, so the ETA shown at step 1 (~20 h for 156 steps) is wildly
  pessimistic. Judge the real steady-state rate only after steps 2-3 land.
- Loss ~2.79 flat across steps 1-2 while LR is still ramping (10% warmup) is sane — don't panic
  over a flat start; `learning_rate` '0' at step 1 is expected.
- Parse the log: `tr '\r' '\n' < train_run.log | grep -E "'loss'|it/s" | tail -N` — tqdm bars
  are \r-joined so the file only grows in flushes.

## Pre-flight checklist

- Disk: everything heavy is on F: (base, outputs, HF cache) — ~780 GB free typical. C: only
  needs a few GB for %TEMP% + pagefile spikes (was 12 GB free, cleared to ~31 GB).
- Confirm no second training job is already running (forensics reference, training-job
  detection section).
- Machine must NOT sleep during the run — sleep/resume wedges ROCm (accepts but never
  produces). On this box AC sleep = 0 (never), display-off = 300 s, so display-off is SAFE
  (GPU keeps computing) and only MANUAL sleep is a risk. Verify, don't assume: read via
  PS-wrapped powercfg (Win32_PowerSettingData unavailable here) — see windows-process-diagnostics
  crash-forensics reference.
- A leftover/empty output dir from a dead run is fine; the run overwrites at the end.

## Health checks — "it looks idle / only using 1 thread" is NORMAL for GPU training

Measured 2026-08-17 on the running QLoRA job: 100 threads, ~0% CPU over a 5 s window
(~1 core average over the whole run), GPU compute engine at ~74% duty. The CPU is only the
kernel dispatcher — it submits and waits. Task Manager per-process CPU% will always look like
"1 thread"; the GPU is the worker. Quiet fans are ALSO normal: QLoRA + short sequences pull
~60-90 W, which RDNA3 cools without fan noise. Neither is an alarm.

Working GPU-duty probe (the only GPU counter that enumerates on this box):

    powershell -NoProfile -Command "Get-Counter '\GPU Engine(*)\utilization percentage' -SampleInterval 2 -MaxSamples 1 | ForEach-Object { $_.CounterSamples | Where-Object { $_.CookedValue -gt 0.5 } | Sort-Object CookedValue -Descending | Select-Object -First 8 | ForEach-Object { '{0,6:N1}%  {1}' -f $_.CookedValue, $_.InstanceName } }"

The training process shows as `pid_<PID>_..._engtype_compute`. `\GPU Process Memory\*` and
`\GPU Adapter Memory\*` return NOTHING on this machine — do not burn time on them.

Duty-cycle interpretation: ~74% (not 95%+) is the overhead signature — kernel-launch gaps
between the many small kernels of the un-fused attention fallback. Same root cause as the
~272-328 s/it step rate that doesn't scale with sequence length (1.5k-token steps cost ~the
same as 8k-token steps). Levers: TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1 (fuse the AMD
attention path) + per_device_train_batch_size 2 (amortize launches).

## "Is X the bottleneck?" — measure ALL candidates simultaneously

When the user suspects a specific resource (e.g. "we're on the HDD, is that the slowdown?"),
grab GPU duty + CPU + per-drive disk in ONE Get-Counter call, same window — a single
measurement decides it. Measured 2026-08-18: F: at **0 B/s** (queue 0) while the GPU compute
engine ran 74-103% duty and CPU ~0% → HDD is not the bottleneck, training is GPU-compute-
bound. The IronWolf is idle during steps because the model lives in VRAM, the tokenized
dataset in RAM, and no checkpoints are written mid-run (load-once profile). Decisive rule:
a disk- or CPU-starved run shows the GPU compute engine near 0%; if it's pinned, the
bottleneck is inside the GPU (kernel gaps / slow kernels), never the disk.

- Disk instance-name gotcha: `\PhysicalDisk(F:)\Disk Bytes/sec` returns NOTHING — the real
  instance is `0 f:` (disk number + letter). Use `\PhysicalDisk(*)\Disk Bytes/sec` +
  `\PhysicalDisk(*)\Current Disk Queue Length` and read `InstanceName` from the samples.
- CPU: Get-Process CPU delta over a 5 s window (`TotalProcessorTime` diff) — ~0% = dispatcher-
  only, expected.

## git-bash + PowerShell: NEVER inline `$` vars in -Command

`powershell -NoProfile -Command "...$_..."` from git-bash lets bash expand `$_` (→ the
previous command's path, producing a parse error). Always write the probe to a .ps1 file
(write_file) and run `powershell -NoProfile -ExecutionPolicy Bypass -File C:/AI/tmp_x.ps1`,
then delete. Both failed inline attempts this session were fixed instantly by the file form.
