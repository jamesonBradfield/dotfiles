# Bounded waits

Every wait needs three things: a cap, a sleep, and an abort that names the
condition it gave up on.

```bash
n=0
for i in $(seq 1 720); do                      # 720 * 5s = 1 h
    n=$(wc -l < "$OUT" 2>/dev/null || echo 0)
    [ "$n" -ge 413 ] && "$CLAIM" status >/dev/null 2>&1 && break
    sleep 5
done
[ "$n" -ge 413 ] || { echo "ABORT: rows=$n, condition never met"; exit 4; }
```

## Rules

- `while true; do ... sleep; done` is banned in a script that runs unattended. It
  has no failure exit, so a dead dependency looks identical to a slow one, and the
  unit stays `active` forever while nothing happens.
- Always print the final observed value with the abort, not just the word ABORT.
  `rows=312` says what to fix; `condition not met` does not.
- Never wait on a process by name pattern. Wait on an artifact (row count, exit
  file, port answering) or on the unit state.
- Sleep 5 for polling that lasts minutes; sleep 30+ for hours-long waits. A 1 s
  poll in a 3-hour wait burns CPU for nothing.

## Waiting on another unit

```bash
for i in $(seq 1 240); do
    systemctl --user is-active --quiet other-unit || break
    sleep 15
done
```

`inactive` does not mean success. For any job that produces results, wait for the
result file or the job's own DONE line, then count artifacts before starting the
next step.
