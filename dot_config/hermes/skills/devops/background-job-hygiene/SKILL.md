---
name: background-job-hygiene
description: "Supervise background jobs: wait, kill, verify safely."
---

# Supervising long background jobs (builds, benchmarks, indexers, servers)

Use whenever a job runs for minutes-to-hours in the background: kernel/library builds, benchmark sweeps, corpus indexing, model servers, watchers. Every failure mode below is self-inflicted and silent — the job keeps running while the supervision logic lies to you.

## Waiting must never match the waiter

- `pgrep -f <own-script-name>` (or any pattern that appears in the waiter's own command line) matches the shell RUNNING the wait — the loop then waits on itself forever. Bracket the pattern so it cannot match itself: `pgrep -f '[m]y-script.sh'` (the bracket form is the fix, not a typo).
- Same class: a wrapper whose command line contains the target string. Put the wait in its own script file, or drop the hand-rolled loop and use the harness's background session instead (start with background=true + notify=true, then poll/wait on the session id).
- A waiter that exited non-zero says nothing about the job — read the job's own artifact (exit code, output file, sentinel line, produced package) before concluding anything.

## Killing must not kill you

- `pkill -f <pattern>` kills EVERY process whose command line contains the pattern — including the shell executing your current command when the pattern is in it (a port string, a script name). Kill by exact process name: `pgrep -x llama-server` / `pkill -x llama-server`.
- In /proc scans (Python), build the pattern from concatenated pieces and skip your own pid (`os.getpid()`); a literal pattern string inside your own `-c` command line self-matches and the scan SIGKILLs itself.
- Kill servers/daemons that hold device or file state before starting a measurement or a rebuild; a resident instance contaminates the new run (memory residency, locked files) and shows up as a mysterious slowdown rather than a conflict.

## Persistence and restarts

- Long builds belong in a persistent directory, never /tmp — tmpfs is wiped on reboot and a restart mid-job costs the full re-fetch. Check free space first; LTO builds need tens of GB.
- A supervisor that must survive the job's restart should key off an artifact (log line, sentinel file), not a PID: PIDs are reused and `kill -0` waits break on reuse.
- When a job legitimately needs a service restarted (e.g. a proxy reload to pick up config), restart in one call and verify readiness with a health probe in the NEXT call — never a blind sleep.

## Verify with the artifact, not the process table

- "Process alive" is not "job healthy" (wedged builds stay alive); "process gone" is not "job failed" (wrappers exit while a detached child runs on). Check the captured exit code, the expected output's presence/size, and the job log's last lines.
- A job that reports success still needs its effect verified: installed version, the new server answering on its port, the file's mtime/size. A green log plus an unchanged artifact is a failed job.
- **`pgrep -f` also lies in the FALSE-POSITIVE direction, not just the self-match direction.** A pattern embedded in your own wrapper command line matches the wrapper itself, so a server that is already dead reads as running ("load active") and you skip the check that mattered. For server liveness the authoritative tests are the listening socket and the service's own health endpoint — `ss -ltn | grep -E ':(8096|8098)'`, `curl -s localhost:PORT/health` — with the process table a hint at best, and `pgrep -x <exact-name>` when you must use it.
