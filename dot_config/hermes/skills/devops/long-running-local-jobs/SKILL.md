---
name: long-running-local-jobs
description: "Use when running long local jobs: detach, log, kill safely."
---

# Long-running local jobs (ingest, bench, A/B, builds)

Class of task: anything that runs minutes-to-hours and owns a scarce resource — GPU/VRAM, a port, a shared service, hours of wall clock. Corpus ingests, benchmark sweeps, engine/kernel builds, model A/B legs.

## Procedure

1. **One leg per job, launched detached.** `nohup setsid bash job.sh <label> <args...> > ~/logs/job-<label>.log 2>&1 &` — a single long-lived wrapper script that runs every leg is the failure shape: if anything kills it (including your own next mistake), all remaining legs are lost and whatever cleanup it owed never runs. Per-leg jobs mean a kill costs one leg.
2. **Progress goes to a log file, never through a pipe.** `bash job.sh 2>&1 | tail -40` buffers everything until exit — the job can run for an hour with zero visibility and you cannot tell "slow" from "hung". Write to a file and read the tail when you check in.
3. **Emit one machine-readable result per leg** (append JSON/CSV to a results file). Then a leg killed late still leaves earlier legs' data usable.
4. **Free the scarce resource explicitly, and restore it in a trap.** If the job needs the whole GPU or must stop a shared service (llama-swap and friends), do it inside the job and put the restore in `trap '...' EXIT`. Verify the service is back after every job — a stranded service reads to the user as an outage.
5. **Kill precisely, by explicit PID.** Resolve PIDs first, print them, then kill those numbers. Never kill by pattern in the same breath as matching.

## Process-control pitfalls (each cost a self-inflicted failure in one session)

- `pgrep -f <pattern>` and `kill $(pgrep -f <pattern>)` **match the agent's own wrapper**: the pattern string is part of the command line of the very shell performing the kill, so the kill lands on itself — the symptom is the tool call itself dying with SIGTERM (exit -15) rather than any error message. Resolve PIDs with a **file-based /proc scanner** (walk `/proc/*/cmdline`, skip its own pid and its ancestors) so the pattern never appears in the invoking command line; then kill by number. Same reason a `pgrep -f <own-job-name>` wait loop waits forever — the loop's own command line matches.
- `pkill -g $(ps -o pgid= -p $!)` resolves to the **runner's own process group** when the child was not truly detached → the script kills itself mid-run and can leave services stopped. Launch children with `setsid`, then kill by PID.
- `kill -0 <pid>` as a liveness wait breaks on **PID reuse** and can hang a chain on an unrelated process. Prefer the job's own completion signal: a log line, an output file, or an HTTP health probe.
- Never `pkill -f` a generic interpreter/daemon name (`python`, `llama-server`, `node`) on a shared box — it takes out other sessions' work. Match the full command line, then kill by PID.
- **`setsid` children survive the parent's death** — killing a runner by PID frees nothing. Its detached backends (llama-server, indexer, proxy) keep running and keep holding the scarce device; a replacement job then silently competes with them for VRAM/ports. After any runner kill, re-scan /proc for children that carry the job's unique strings (its port, working-dir path) and kill those numbers too, then prove the ports are free (`curl -s -m 3 http://127.0.0.1:<port>/health` must fail) before launching the next leg. **`setsid` does NOT move a process out of its systemd cgroup** — it detaches the controlling terminal only, so a failure of the launching terminal's scope (OOM cascade, window killed) still takes every detached child with it; see scope isolation below.
- **Verify kills and launches by EFFECT, never by a pattern-based process listing.** A `pgrep -f <string>` liveness check self-matches the shell performing it, so it reports a dead service as alive (and a live one as absent) — probe the port or the artifact instead. Conversely, "is anything running?" answered from a process list is a hint; the port probe is the verdict.

## Scope isolation: make the job survive a crash that is not yours

A job launched from a terminal runs inside that terminal's systemd **app scope**, and systemd's default `OOMPolicy=stop` means one OOM-killed process anywhere in the scope stops the WHOLE scope. Measured consequence: the kernel picked an unrelated runaway python in the terminal's scope, and systemd took down the terminal *and* both model lanes, the embedder, the proxy, the ingest server and both watchers — every port dead at once, with no error in any of their own logs. `setsid`/`nohup` do not help: they detach the terminal, not the cgroup.

Launch the job in its own transient user unit instead, so a crash elsewhere cannot reach it and a runaway INSIDE it is killed by the cgroup before it takes the box:

    systemd-run --user --unit=<job> --collect --service-type=simple \
      -p WorkingDirectory=<wd> -p MemoryMax=8G -p MemoryHigh=6G -p OOMPolicy=continue \
      -p Environment=PATH=/home/<user>/.local/bin:/usr/local/bin:/usr/bin:/bin \
      -p StandardOutput=append:<log> -p StandardError=append:<log> \
      /bin/bash -c '<start the children in the background>; exec sleep infinity'

- `exec sleep infinity` is what keeps the unit active while its backgrounded children run; a oneshot whose main process exits lets systemd reap the entire cgroup.
- Verified behaviour, do not re-derive: the unit keeps running after its `systemd-run` client dies (so a terminal crash no longer touches it), and `systemctl --user stop <job>` reaps every process in the cgroup in one go.
- Give each component its own unit (`<job>-lanes`, `<job>-server`, `<job>-watch`) so a MemoryMax kill is attributable and one component can be restarted alone. The watchdog belongs in a unit too — it dies in the same cascade otherwise.
- **Query transient units WITH their suffix.** `systemctl --user is-active <name>` asks about `<name>.service`; a `--scope` unit must be queried as `<name>.scope`, or a live job reports "inactive" and you go chasing a phantom. Use the full name in `show`/`stop`/`journalctl --user -u` as well.
- Set `MemoryMax` even when nothing is wrong today: the point is that the next runaway dies inside its own cgroup instead of choosing a victim across the box.

### Diagnosing the cascade after the fact

    journalctl --since "<time>" | grep -E "oom-kill|Out of memory: Killed"

The OOM dump carries a per-process table (`[ pid ] uid tgid total_vm rss ... oom_score_adj name`) — sort it by rss to name the actual hog, and read the victim line for its final size. `systemd[1]: <scope>: Failed with result 'oom-kill'` is the tell that a scope stop, not your job, killed the rest.

**Your own diagnostic command can be the hog.** An ad-hoc parser or one-liner that honours an unvalidated length from a binary file can allocate gigabytes and trigger exactly this cascade — a hand-rolled GGUF header walk did. Validate every length before allocating, bound every read with an explicit cap, and run a first-time parser under `ulimit -v <bytes>` so a bug fails as an exception instead of an OOM.

## Checking in on a running job

- Read the log tail plus one cheap status probe (port health, status endpoint, output-file mtime). Prefer counts/percentages the job itself publishes over guessing from process CPU.
- Distinguish three failure shapes: **hung** (no new log lines), **slow** (log advancing, less than expected), **contaminated** (another process holds the scarce resource — check the other side, e.g. a proxy service that spawned a model on the same GPU).
- When a job's numbers look implausible (10x off, or a cliff where none was expected), suspect **resource contamination before believing the result** — re-run with the competing holder killed and compare.

## Stopping a long job without damaging its state

- **Snapshot before you kill.** Write the pre-kill state to a file first: the status endpoint or state store, the `pgrep -af` process listing, and the tail of the progress log. A resume invented later is much harder without it, and it is the only record that the stop was deliberate. Shape it as one script (`stop-<job>.sh`) with an explicit PID list, a `--dry-run`, and a flag for whether to also free the scarce device.
- **Graceful TERM before KILL when the state store is plain files.** A pipeline persisting to JSON/GraphML can be corrupted by a mid-write kill, and TERM lets it close cleanly. Do not escalate just because the process is still listed a few seconds later — that is usually an in-flight request finishing, so re-check `/proc/<pid>` before forcing, and **verify the stop by the PORT closing rather than by the process list**.
- **Progress counters can run backwards, and any ETA built on them is garbage.** A monitor reported "41 h remaining" off a counter that moved 512 -> 206 because it resets per item. Cross-check progress on the PERSISTED artifact's mtime — the state store had not been written for 57 minutes, which was the real story — plus a monotonic counter, and discard ETAs derived from the resetting one.
- **A stalled job can look perfectly healthy.** Measure COMPLETED UNITS over a window (count the job's own completion lines, wait ~90 s, count again) instead of asking "is it running": 96-98% GPU busy with a lane generating 4,000+ tokens and ZERO units finished in 90 s is a stall, not load.
- **Killing the client does not kill in-flight work.** A proxy in front of the model lanes keeps its upstream request alive when the client disappears, so the GPU keeps generating for nobody — the give-away is `FIN-WAIT-2`/`CLOSE-WAIT` on the proxy's own sockets while its upstream socket stays `ESTAB` in `ss -tnp`. Check that shape before declaring the box idle, and stop the lanes explicitly if freeing them was the point.
- **Count your runners.** Starting the same resume script twice leaves two runners and two monitors over one pipeline, double-polling and double-retrying behind you; enumerate the instances before trusting a status line.
