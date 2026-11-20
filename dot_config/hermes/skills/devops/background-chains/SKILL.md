---
name: background-chains
description: Use when a job must outlive the turn. Queue its successor.
version: 1.0.0
author: Wintermute
license: MIT
tags: [background, systemd, cron, monitoring, queue]
metadata:
  hermes:
    tags: [background, systemd, cron, monitoring, queue]
    related_skills: [detached-long-jobs, totem-poll]
---

# Background chains

## When to Use

Load this skill when any of these is true:

- you start work that outlives the turn (training, generation, benches, downloads)
- a unit stops and nothing waits behind it
- you need to know when a job finished, or why it stopped
- a probe or totem has gone silent

A job that outlives the turn has two failure modes. The box goes idle when the job exits,
because nothing starts the next step. Or the job fails and nobody learns until someone asks.
Both failures are silent. Fix them with two mechanisms, not with vigilance.

## The rule

**Queue the successor before you report the launch.**
An obvious next step is the one that never gets written down. Then it waits on a human
reminder, and the human is the bottleneck you were hired to remove.

```bash
nextup add NAME 'command' --note 'why' --needs card2 --after <unit>
nextup list
```

## Which mechanism

The trigger decides. Do not use both for the same trigger.

- **`nextup`** — the trigger is "unit X exited" or "card free".
  A watcher (`nextup-watch.service`) starts the first ready pending item every 60 s.
  An item is ready when its `after` unit is inactive.
  A GPU item also needs a free claim, and under 2 GiB in use on its card.
  No claim tool on the box: VRAM alone gates.
- **`totem-poll`** — the trigger is a state you can only see by looking: a row count,
  a log line, a job with no systemd unit. It also says "this finished" with no follow-on.

## Telling the operator without the minutiae

A totem spec takes a notify route, so a job reports to whichever chat it belongs to. The
operator does not read the feed.

```json
{"notify": "telegram:CHAT:THREAD", "notify_when": "done"}
```

`notify_when: done` sends only completion, alert, probe-failure and stale lines.
Set the cron job to `--deliver local` when the spec carries `notify`, or every line arrives
twice. Re-arm with `totem-poll arm NAME --replace` after you edit the spec.
The delivery mode is copied into the cron job at arm time.
A spec edit alone changes nothing.

## Tool surface

Before writing the wrapper itself, load `writing-shell-scripts` and lint the result with
`bash-shape-lint`: a chain script is an unattended script, and the failures that matter
(claim acquired without `--pid`, `while true`, no log redirect) are all static.

The `hermes-jobs` plugin exposes `jobs_queue` (add, list, retry) and `jobs_status`
(one totem's state plus its recent emits, and the queue). Both backends stay usable as
plain CLIs, so a cron wrapper works with no gateway in the path.

Binaries live in `~/.config/hermes/plugins/hermes-jobs/bin/`.
The entries in `~/projects/theseus-ops/tools/` are symlinks, so one source serves both.

## Pitfalls

- **Literal counts in a probe.** A probe that hardcodes `rows=.../20` reports `done` while a
  chained unit still appends. Read the cell list from a file that the chain also writes.
- **`done` from a row threshold.** Require every producer unit to be inactive instead, and
  name them explicitly. A count plus a chained producer is how a totem goes silent forever.
- **Reading `inactive` as success.** A failed unit is also inactive. Grep the job's own
  `DONE` line and count its artifacts before you report a result.
- **Card2 being free does not make it legal.** Respect the claim while a training run holds it.
- **A queued job that cannot satisfy its own preconditions is a no-op.** Root-owned sysfs, a
  missing GPU claim, a binary off PATH: the unit starts, exits 1, and nothing says why. Gate the
  precondition inside the script and exit with a message naming it — or leave the job for the
  human to fire while they are present.
- **Re-arming resets nothing but delivery.** State lives in `~/.local/state/totem/`, so
  `arm --replace` keeps the tick history.
