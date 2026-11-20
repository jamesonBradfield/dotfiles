# Self-verification

A script that reports success without checking anything is the most expensive
kind, because the next decision is built on it.

## Before launch

- `bash -n script.sh` — parse check. Seconds, catches the class of error that
  otherwise appears after 40 minutes of waiting.
- `bash-shape-lint script.sh` — checks the four rules in the parent skill.

## Inside the script

- Exit codes carry meaning. Reserve distinct codes: `1` usage, `2` missing input,
  `3` claim, `4` wait timeout, `7` resource busy. A reader can then diagnose from
  the log line alone.
- Verify each side effect: after writing a file, `[ -s "$OUT" ] || exit 5`; after
  starting a server, poll its port until it answers, and abort if it never does.
- Do not pipe through `head` or `tail` in a way that hides an exit code. `cmd | head`
  reports `head`'s status. For a real verdict, run the command, capture `$?`,
  then display.
- Large outputs go to a file under a real filesystem with room (`/mnt/...`), never
  `/tmp` if the file may exceed a few hundred MB. `/tmp` is tmpfs, so a large
  write consumes RAM and can be killed by oomd mid-run.

## After launch

1. `systemctl --user is-active NAME` — `active`.
2. `tail -3 /tmp/NAME.log` — a line that means progress, not just a startup banner.
3. Re-read the artifact after a few minutes: a row count that advances, or a file
   whose mtime changed. A row counter that froze at zero is the classic silent
   failure.

## Claiming completion

Never report a job as done from `exit 0` alone. Grep the log for the job's own
DONE/SUMMARY line, then count the output artifacts, then state both numbers.
