---
name: totem-poll
description: "Use for silent totems: watch a detached job, or debug one."
version: 1.3.0
author: Wintermute
license: MIT
metadata:
  hermes:
    tags: [monitoring, cron, systemd, observability]
    related_skills: [detached-long-jobs, hermes-kanban-board-ops]
---

# totem-poll — hear the transitions, not the ticks

A **totem** is a named stack of stages: `wait-card2 → generate → train → merge → probe →
complete`. One **tick** (a Hermes cron tick, `--no-agent`) runs one shell probe, hashes the
values into a **signature**, and emits exactly one line — or nothing.

It speaks for five reasons: the signature moved, an alert regex matched new text, the probe began failing, a done regex matched, or the current stage reached N **idle** ticks (`--stale-ticks`).
Everything else is silence.

Silence is the normal state. Silence is also what a hang looks like. Making those two
distinguishable is the whole job.

## Workflow

1. **Pick the source.** Prefer the declarative flags: they read a file, a log, or a
   systemd unit directly, so nothing needs shell quoting. Use `--probe` only when the value
   needs real logic. Prove whichever you pick: run it twice by hand, expect the same bytes,
   exit 0, under 2 seconds, no writes. A value that changes here is the defect that
   disables staleness later.

2. **Init the totem.**

   ```bash
   totem-poll init NAME \
     --unit NAME.service \
     --stage-from-log /tmp/NAME.log \
     --count-lines data/NAME.jsonl \
     --log /tmp/NAME.log --vram card2 \
     --emit 'NAME[{stage} {_stage_n}/{_stage_m}] rows={rows}/{rows_total}{warn?}' \
     --stack wait,generate,train,probe,complete \
     --alerts 'ABORT:|unit=inactive|exit=[1-9]' \
     --done '(?m)^done=1$' \
     --stale-ticks 3 --noise card2 \
     --interval 20m --repeat 36 --deliver origin
   ```

   `--probe 'bash ~/.config/hermes/scripts/NAME_probe.sh'` replaces the source flags when
   the value needs real logic. Both paths take the same `--emit`, and `--dry-run` prints the
   spec without writing it.

   A probe is an unattended script, so it inherits every way unattended scripts fail.
   Load `writing-shell-scripts` before writing one, and run
   `bash-shape-lint ~/.config/hermes/scripts/NAME_probe.sh` before arming. The three
   defects that make a totem lie: a claim acquired without `--pid` (self-releases, so
   two jobs share the card), `while true` with no failure exit (a dead dependency reads
   as a slow one), and a value derived from log text that can latch on an old line.

   Done when `totem-poll status NAME` shows a non-zero `stale_at=`, and every value that
   drifts without meaning progress appears in `--noise`.

3. **Test.** `totem-poll test NAME` must print `PASS` with four lines: first tick emits,
   second is silent, forced emits, injected idle emits `STALE`. Then zero `idle` in
   `~/.local/state/totem/NAME.json` — the stale injection sets it to the limit.

4. **Arm and verify delivery.** `totem-poll arm NAME` writes the wrapper and creates
   `totem:NAME`. Done when `hermes cron runs <job_id>` shows `ok` **and** the gateway log
   holds `delivered to telegram:<chat> … message_id=<n>` for the emitting tick. The job id
   lands in the spec.

5. **Read on demand.** `totem-poll stage NAME` prints `<stage> N/M left=L
   idle_ticks=<n>/<N>`; `totem-poll status` prints state, ticks, `stale_at`, recent emits.

6. **Retire.** `totem-poll disarm NAME`. Spec and state stay for inspection.

## The three silences

- **Quiet** — signature moved within the last N ticks, unit active. Healthy. Say nothing.
- **Stale** — `idle ≥ N`, unit active. The stage is hung or blocked; one `STALE` line was
  already sent, and no second line follows by design. Read `totem-poll stage` for the live
  count, then look at the stage, not the totem.
- **Dead** — the watched unit is not active. The probe's fault key fires once and the totem
  reports it as `warn=unit=inactive`.

Every totem carries the inactive-unit branch *and* a stale budget. With both, silence means
"progress since the last line" and nothing else. Without the fault branch, a dead chain
reports as calm; without the budget, a hung one does too.

## Sources

Flat flags, no shell: `--unit U[:KEY]` (`systemctl --user is-active`), `--stage-file PATH`,
`--stage-from-log PATH[:REGEX]` (default `stage[=: ]+(\w+)`, newest match wins),
`--count-lines PATH[:KEY[:N]]` (default key `rows`, bucket 25), `--log PATH[:N]` (last 200
lines, feeds `--alerts` and `--done` only), `--vram card2`.

Two rules make them predictable: a `--log` line never becomes a field, so log text cannot
move the totem; and `--probe` output wins over a source on the same key, so a custom
override stays possible without rewriting the spec.

A unit that finishes reads `inactive`. Always pair `--unit` with `--done` on the chain's
completion marker, or the normal exit arrives as a fault.

Give a 4B worker a **filled** command to copy, not a flag list. Measured on
Sharp-Spark-X2.6-4B: 6/10 samples returned nothing (budget spent in the thinking block), and
all 3 that closed reproduced the shape of the example in the brief — two pasted the literal
placeholder word from the usage line. `--emit` now rejects `{{` and a template with no
`{key}`; `--deliver` accepts only `origin`, `local`, `telegram`.

## Probe contract

- `stage=<name>` drives the stack position and renders as `N/M`. Derive it from the chain's
  own log markers, newest match wins.
- **Bucket counters in the probe, sized from the measured rate.** The signature is exact,
  so `rows=137` emits while `rows=$((rows / 100 * 100))` emits once per 100. Compute the
  bucket from rows per minute, not from the total: wallfix kept ~1.1 rows/min, so a 25-bucket
  flipped every ~23 min and fired nearly every 20-min tick; 100 flips every ~90 min.
- **Feed the signature only values that mean progress.** A drifting value (VRAM, uptime,
  free space) makes every tick look changed, pins `idle` at 0, and silently disables
  `--stale-ticks`. Bucket it to coarse units and add the key to `--noise` so it renders in
  the line but cannot trigger. Card2 VRAM is the canonical case: whole GiB in the probe,
  `--noise card2` in the spec.
- **Emit a fault key from real text**: `ABORT:`, `exit=[1-9]`, `rc=[1-9]`, `Traceback`,
  `unit=inactive`. Quote the string from the log or the unit file. Note `exit=0` never
  matches `exit=[1-9]`, while `exit=143` (SIGTERM) does — that one is a real kill, so let it
  fire.
- **`--done` matches the chain's own completion marker, anchored** (`(?m)^done=1$`).
  Unanchored, old log text matches again after the run ends and the totem re-alerts.
- **Units live in the value** (`card2=4GiB`), so `{key?}` can delete the whole `name={key?}`
  atom when the field is absent. A *required* key that goes missing renders `?` and is named
  at the end of the line, so a broken probe is loud.
- Fast (≤2 s) and read-only: probes run on the cron tick, often while the watched job owns
  the GPU.

## Choose N from the artifact

`N × interval` sits above the longest legitimate quiet stretch inside one stage and below
the time you accept losing. Measure both from the run: wallfix's merge writes one file in
~12 min, training and the probe buckets print every few minutes, so 3 × 20 min = one hour
too quiet = a fault, not a slow stage.

If a stage can legitimately be silent longer, emit a progress counter for it (rows written,
bytes fetched) instead of raising N.

## Act, not just report

A totem observed the world and wrote a line. Nothing started when it said `DONE`, so every
chain stopped at its own finish line and waited for a human. Specs now take two fields:

```json
"notify": "telegram:-1001234567890:17585",
"notify_when": "done"
"on_done": "nextup add SAME 'command' --note 'why' --needs card2"
```

`notify` takes anything `hermes send -t` takes: `telegram`, `discord`, `signal`,
`platform:chat_id`, `platform:chat_id:thread_id`, `platform:#channel`, `bot-chat[:profile]`.
A totem can therefore report to whichever chat the work belongs to.
That includes a chat the operator never reads.
`notify_when` is `done` by default: completion, alert and probe-failure lines only.
The value `all` sends every emitted line.

`on_done` runs once, at the tick where `done` first matches, guarded by `on_done_fired` in
state so a forced tick cannot re-fire it. Use it whenever the trigger is the totem's own
done condition (a row count, a log line, a job with no systemd unit). When the trigger is
simply "unit X exited", let `nextup` wait on the unit directly — no totem needed.

Keep the cron job's own `--deliver` on `local` (with `--failure-deliver origin`) when
the spec carries `notify`, or the operator gets every line twice.

## Denominators and done-conditions

Two ways a totem goes silent while work continues:

- **Literal cell counts.** A probe that hardcodes `10 cells` or `rows=.../10` freezes at the
  old total when a chain grows. It then reports `complete` while a later unit still appends.
  Keep the list in one file that the chain also writes (`results/bench/cells.txt`).
  Read that file in the probe. Treat a row count above the total as a warning
  (`unknown-cells`), and never clamp it away.
- **`done` from a row threshold.** `done=1` when `rows >= N` fires while a chained unit keeps
  adding cells. Require every producer unit to be inactive instead, and name them explicitly
  (`bench-matrix-b bench-chain4 bench-chain3`). A hardcoded count plus a chained producer is
  the combination that yields "the totem stopped querying me".

`totem-poll test NAME` now runs from a blank state and restores the live state afterwards,
so it can prove tick-1 emission mid-run. Before that fix it failed on any totem whose state
was already current.

## Traps

- **A drifting key is the first suspect** when `idle` never leaves 0 while a stage visibly
  stalls. Check the signature before doubting N.
- **A test with the probe run by hand in between** rewrites the state file, so the "silent
  second tick" proves nothing. Clear state, run `test`, touch nothing else.
- **Any printed character is delivered**, including a stray `echo` or a shell error.
- **`init --force` drops the saved job id**, so `disarm` first; otherwise two live jobs poll
  the same totem.
- **`--repeat` must outlast the run** (36 × 20m = 12 h). A totem that exhausts its repeat
  goes quiet without saying so.
- **The wrapper is generated.** Change the probe, then re-arm; hand-editing
  `totem-<name>.sh` is overwritten.
- **Repair the probe, not the chain.** A totem never needs the watched job restarted to
  clear a false alarm.
- **A warning that can only fire once per stage is a warning for the first hour.** On
  2026-11-17 a dead stage alerted at 21:31, re-stated at 22:34, then stayed silent for 26
  consecutive ticks (8h36m) because `stale_stage` latched. Set `--stale-repeat N` and let the
  warning re-arm every N idle ticks (3 × 20m = one hour). Silence must never read as health.
- **Print wall-clock, not tick counts.** `STALE 26 idle ticks` looks mild; `(~8h40m no
  change)` does not. The renderer derives it from `interval`.
- **Latched `warn=` values lie after a fix.** A probe that greps the whole log for
  `exit=[1-9]` keeps reporting a failure the chain already recovered from. Report the LAST
  exit line only, and re-check it every tick.
- **Pin the unit name loosely.** A chain resumed under a new unit (`wallfix-night2`) leaves a
  pinned `systemctl is-active wallfix-night` reporting `unit=inactive` while the job is
  running. Match `wallfix-night*`.

## Reference implementation

`totem:wallfix` — `~/.config/totem/wallfix.json`, probe
`~/.config/hermes/scripts/wallfix_probe.sh`. Nine stages, rows and probe rows bucketed by
100, VRAM in whole GiB marked as noise, `--stale-ticks 3 --stale-repeat 3`. Runbook:
`87-totem-poll.md`; failure analysis: `88-wallfix-ceiling.md`.
