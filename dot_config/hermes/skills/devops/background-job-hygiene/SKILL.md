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
- **The same rule applies to throwaway GENERATORS, not just jobs — and there the loss is silent.** A one-shot script written to `/tmp`, run once, and deleted by the reboot leaves behind the artifact it produced with no way to reproduce or correct it. Real case: a `/tmp/mkenv.py` regenerated a shell env file from `~/.bashrc` source text and single-quoted an unexpanded `$HOME` into it, creating a real directory named `$HOME` (173 MB); the config outlived the generator by weeks, and the tool had to be recovered from the session transcript to fix the cause rather than the symptom. If a script writes config, dotfiles, or infrastructure that persists, the script persists too — keep it beside the thing it generates and version it.
- A supervisor that must survive the job's restart should key off an artifact (log line, sentinel file), not a PID: PIDs are reused and `kill -0` waits break on reuse.
- When a job legitimately needs a service restarted (e.g. a proxy reload to pick up config), restart in one call and verify readiness with a health probe in the NEXT call — never a blind sleep.

## Verify with the artifact, not the process table

- "Process alive" is not "job healthy" (wedged builds stay alive); "process gone" is not "job failed" (wrappers exit while a detached child runs on). Check the captured exit code, the expected output's presence/size, and the job log's last lines.
- A job that reports success still needs its effect verified: installed version, the new server answering on its port, the file's mtime/size. A green log plus an unchanged artifact is a failed job.
- **`pgrep -f` also lies in the FALSE-POSITIVE direction, not just the self-match direction.** A pattern embedded in your own wrapper command line matches the wrapper itself, so a server that is already dead reads as running ("load active") and you skip the check that mattered. For server liveness the authoritative tests are the listening socket and the service's own health endpoint — `ss -ltn | grep -E ':(8096|8098)'`, `curl -s localhost:PORT/health` — with the process table a hint at best, and `pgrep -x <exact-name>` when you must use it.

## A job is only as durable as its cgroup, not its `setsid`

- `setsid` / `nohup` / `&` detach a process from the terminal's *session*, not from its *systemd
  scope*. Everything started from one terminal window shares that scope, and the default
  `OOMPolicy=stop` means a single OOM kill anywhere in the scope makes systemd stop the WHOLE
  scope — silently taking down every job started from that window. Measured once: a runaway
  python hit the OOM killer and in the same instant died wezterm, two model-server lanes, an
  embed server, a proxy, an indexer and two watchers, with no error of their own in any log.
- Give long jobs their own cgroup instead:
  `systemd-run --user --unit=<name> --collect --service-type=simple -p MemoryMax=NNNG
  -p OOMPolicy=continue -p StandardOutput=append:/path/log /bin/bash -c '<job>'`.
  Then `systemctl --user status|stop <name>` is the lifecycle, and an OOM inside the unit is
  contained by MemoryMax rather than escalating to the scope and the desktop.
- Verify the isolation you think you bought: `systemctl --user show <name> -p ControlGroup` (it
  should own a unit cgroup, not the terminal's), and confirm the job outlives its launcher — kill
  the launching client, then re-probe the job. A scope keeps running after its client exits; that
  is the entire point, and it is cheap to prove before you rely on it.
- Diagnose these kills from the journal, not from missing processes: `journalctl --since <time>`
  for `oom-kill` and "The kernel OOM killer killed some processes in this unit" tells you which
  scope was stopped and which process was the trigger.
