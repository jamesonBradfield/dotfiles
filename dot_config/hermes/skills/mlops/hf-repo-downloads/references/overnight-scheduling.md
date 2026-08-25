# Overnight / scheduled downloads with schtasks (Windows)

When the user says "pause this and run it overnight", do NOT use a Hermes cron
job — it only runs while Hermes is alive. Use a Windows Task Scheduler one-shot
task: it fires from the OS scheduler regardless of what else is running.

## Pattern

1. Write a `.bat` wrapper (e.g. `F:/models/run_genesis_night.bat`) that calls
   bash and chains repos SEQUENTIALLY — never two script instances in parallel
   (doubles connection count, contention for the pipe):

       @echo off
       "C:\Program Files\Git\usr\bin\bash.exe" -c "bash /f/models/download_repo.sh <REPO_A> <DEST_A> 3 10M >> /f/models/a_night.log 2>&1"
       "C:\Program Files\Git\usr\bin\bash.exe" -c "bash /f/models/download_repo.sh <REPO_B> <DEST_B> 3 0 >> /f/models/b_night.log 2>&1"

   bash full path: `cygpath -w "$(which bash)"` → `C:\Program Files\Git\usr\bin\bash.exe`.
   RATE `0` = unlimited (fine overnight — nobody is using the network; 3
   uncapped workers ≈ 40-60 MB/s on this rig).

2. Create the task:

       schtasks /create /tn "GenesisOvernightDownload" /tr "F:\models\run_genesis_night.bat" /sc once /st 00:00 /sd 08/10/2026 /f

   GOTCHAS:
   - `/sd` must be ZERO-PADDED `mm/dd/yyyy` — `8/10/2026` is rejected with
     "Invalid Start Date". Get the culture format with
     `powershell -NoProfile -Command "(Get-Date).AddDays(1).ToString((Get-Culture).DateTimeFormat.ShortDatePattern)"`
     then pad to two digits.
   - `/st` is 24-hour or AM/PM as entered; `00:00` = midnight.
   - If the PC is asleep at start time, the task fires on wake (this rig runs
     llama-swap 24/7 so it never sleeps).

3. Verify:

       schtasks /query /tn "GenesisOvernightDownload" /v /fo list

   Check `Status: Ready`, `Task To Run`, `Start Time: 12:00:00 AM`.

4. Morning check: `tail <log>` — last line should be `ALL DOWNLOADS COMPLETE`.
   One-shot tasks stay in the schedule as completed; remove with
   `schtasks /delete /tn "GenesisOvernightDownload" /f`.

## Session example (Aug 2026)

Genesis GGUF repo (132.6 GB) paused at 17.1 GB during the day, then:
00:00 Genesis resume (3 workers uncapped, ~40-60 MB/s, ~45 min) → 00:45
KAT-Coder-V2.5-Dev (69.4 GB bf16 safetensors, 13 shards) → ~01:15 done.
Both into F:/models/safe-tensors/.
