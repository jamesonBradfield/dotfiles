# Windows process cleanup after killed HF downloads (2026-08-19, Qwen3.8-9B)

Complete saga: 4 real `download_repo.sh` trees survived hermes `process.kill`, kept
respawning curls that locked target files, and nearly caused hermes itself to be killed
during cleanup. This is the full process map, the safe detection/kill sequence, and the
two filter traps that cost hours.

## The failure chain

1. Multiple `bash scripts/download_repo.sh <repo> <dest> N M` sessions were launched as
   hermes background processes. `process kill` reported them "terminated" — but on
   Windows/MSYS that only killed the tracked wrapper, NOT the `bash.exe` process running
   the script.
2. The surviving trees became descendants of the hermes agent's OWN child process
   (agent venv python -> uv cpython-3.11 child -> ... -> bash tree). They are invisible
   to `ps` in new shells and absent from hermes' process registry.
3. Each tree's `until curl ...; do ...; done` retry loop keeps spawning fresh
   `/mingw64/bin/curl` children. Those curls re-lock the repo files (tokenizer.json,
   vocab.json, ...) → huggingface_hub's delete-and-replace throws
   `PermissionError [WinError 32]` on unlink → the hub downloader dies.
4. Killing just the curls does not help: the tree respawns them within seconds
   (observed: curl count went 2 → 1 after a kill, i.e. a new one had already spawned).

## Process tree map (the thing to know before killing anything)

```
15060  hermes-agent venv python        <- THE AGENT. NEVER KILL.
  └─ 3328  uv cpython-3.11 (agent's child; owns terminal backends + MCP)
       ├─ 13084 oxibonsai MCP rag server python        <- DO NOT KILL
       │    └─ 25040 uv python (MCP child)
       ├─ bash "hermes-snap-*" wrappers   <- CURRENT session's own terminal chains!
       │    (matches ANY string in your query text — see filter trap #1)
       └─ bash scripts/download_repo.sh ...   <- THE TARGETS (leaf trees)
            └─ /mingw64/bin/curl children
```

Rule: kill ONLY the leaf `bash.exe` trees whose cmdline matches the download script.
Never kill python processes in this tree — the "respawner python" hypothesis was wrong;
those pythons are hermes' own session backends. A taskkill /T on them kills the agent
mid-command ("so we keep killing hermes" — user correction).

## Filter trap #1 — self-matching CommandLine filter

`Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'download_repo' }`
matches YOUR OWN query chain: the bash wrappers that execute your command and the
powershell running the check all carry your command text in their cmdlines. Symptoms:
the count never drops to 0 ("4 trees left" no matter what you kill), PIDs change every
listing, and it looks like an unstoppable respawner.

Safe pattern (joined string cannot appear in your own cmdline):
```powershell
$pat = 'download_repo' + '.sh '   # concatenation; the literal never appears in your text
Get-CimInstance Win32_Process |
  Where-Object { $_.Name -eq 'bash.exe' -and $_.CommandLine -match $pat }
```

## Filter trap #2 — broad `Name -match 'curl|python'`

Matches every python on the box including the hermes agent and MCP servers. Always pair
a Name filter with the narrowest cmdline pattern (script path + repo args).

## The kill sequence that worked

```powershell
# 1. Enumerate the REAL trees with the safe pattern (leaf PIDs + parents).
# 2. Kill exactly those leaf bash PIDs (leaf-first; never the python ancestors):
Stop-Process -Id <bash1>,<bash2>,<bash3> -Force
# 3. Kill any curls they spawned, then verify with the SAME safe pattern:
Get-Process -Name curl -ErrorAction SilentlyContinue | Stop-Process -Force
$b = @(Get-CimInstance Win32_Process |
       Where-Object { $_.Name -eq 'bash.exe' -and $_.CommandLine -match $pat }).Count
$c = (Get-Process -Name curl -ErrorAction SilentlyContinue | Measure-Object).Count
# expect: trees 0 | curls 0
```

Result: real trees 0, curls 0, then the small-file fetch via `hf_hub_download`
completed cleanly (config/tokenizer files).

## Corollary — check local dirs BEFORE downloading

The model was already complete at `F:/models/hf/Qwen3.8-9B-Distill/` (all 12 repo
files, model.safetensors at the exact repo size) while a duplicate 19.31 GB download
ran into `F:/models/safe-tensors/qwen3.8-9B`. Before any big download:
1. `ls F:/models/hf/*/config.json F:/models/safe-tensors/*/config.json`
2. Compare `model.safetensors` size against the repo tree API
   (`curl .../api/models/<REPO>/tree/main?recursive=true&expand=true`).
3. Same size + config present = likely complete → verify sha256 vs X-Linked-ETag
   (page-cache-warm hash of 19.3 GB took 12 s on this rig) and skip the download.
