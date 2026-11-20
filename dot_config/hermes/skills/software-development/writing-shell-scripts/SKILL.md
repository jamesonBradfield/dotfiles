---
name: writing-shell-scripts
description: Use when writing a bash script that runs unattended.
version: 1.0.0
author: Wintermute
license: MIT
tags: [bash, systemd, scripts, automation, safety]
metadata:
  hermes:
    tags: [bash, systemd, scripts, automation, safety]
    related_skills: [background-chains, detached-long-jobs, gpu-claim]
---

# Shell scripts that run without you

## When to Use

Load this skill when a script will run with no human watching it: a chain, a
launch unit, a probe wrapper, a bench harness, a queue item.

## The four rules

Every unattended script fails in one of four places. Check all four before
launching; each has a reference file with the exact shape.

1. **Supervision.** The script must outlive the shell that started it. Launch
   under `systemd-run --user`, never `nohup` or a session child.
   → `references/process-supervision.md`
2. **Exclusion.** If it uses a shared resource (GPU, port, lockfile), it must
   take the claim and then *verify the claim is held*. An acquire that only
   looks successful excludes nothing.
   → `references/claims-and-locks.md`
3. **Termination.** Every wait needs an iteration cap, a sleep, and an abort that
   names the condition. A `while true` that polls is a hang waiting for a reboot.
   → `references/bounded-waits.md`
4. **Self-verification.** `bash -n` before launch, redirect output to a file, and
   exit with a code that means what it says.
   → `references/self-verification.md`

## Order of work

Write the script, then `bash -n` it, then run `bash-shape-lint <file>`, then
launch it under a named unit, then confirm the unit is `active` and the log has a
first line. A launch you did not confirm is a launch that may have died instantly.

## Before you invent a shape

Look for a script that already does the same job in the same tree (`ls` the
scratch dir, grep the repo for the unit name). Copying a proven shape beats
composing a new one, and it is the only reliable way to inherit the fixes that
were expensive to find.
