# Supervision

A script started as a child of the session dies when the session ends, when the
gateway restarts, or when the tool call times out. Three measurement runs were
lost this way before the rule was written.

## Launch shape

```bash
systemd-run --user --unit=NAME --collect \
  --property=WorkingDirectory=/abs/dir \
  --property=StandardOutput=append:/tmp/NAME.log \
  --property=StandardError=append:/tmp/NAME.log \
  /bin/bash /abs/path/script.sh
```

- `--collect` removes the unit after it exits, so `--unit=NAME` can be reused.
- `WorkingDirectory` is required. A unit with no working directory resolves
  relative paths against `$HOME`, which silently breaks `data/x.jsonl` and
  `results/`.
- Append both stdout and stderr to the same file. Without the redirect, output
  goes to the journal and is hard to find later.
- Verify: `systemctl --user is-active NAME`, then `tail -2 /tmp/NAME.log`. A unit
  can be `active` while the script inside already failed its first command.

## Stopping

- Stop the unit by name: `systemctl --user stop NAME`.
- Never `pkill -f <pattern>` and never `kill $(pgrep -f ...)`. The pattern matches
  the shell that issued it, so the command kills itself (exit -15, no output) and
  kills every sibling that shares the string — including the server the running
  measurement depends on.
- If you must kill one process: `ps -eo pid,etime,args`, confirm the pid is the
  process you mean, then `kill <pid>`.

## Long-lived units

`Restart=always` with `RestartSec=N` for watchers. Do not give a watcher
`Restart=always` if it exits 1 on "nothing to do" — it will spin. Make the
watcher exit 0 when idle, or loop internally with a bounded sleep.
