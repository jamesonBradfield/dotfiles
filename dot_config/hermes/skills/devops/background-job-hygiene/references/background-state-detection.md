# Reading the state of background jobs (do not trust pgrep in your own shell)

## The trap

`pgrep -f '[m]y-script'` run from the agent shell reported **no match for a script that was
provably still running** (`process_manage` showed it alive with 9 minutes uptime). The same trick
worked for other scripts (`quant-experiment.sh` showed up fine), so it fails silently and
inconsistently. A wrong status read cascades: it makes you announce results that do not exist, or
start a second GPU job on top of the first.

**Rule:** for anything started with `terminal(background=true)`, read state with
`process_manage(action='poll'|'log', session_id=...)`. Use `pgrep`/`ps` only for processes you did
not start (or as a second opinion), and treat a "not running" verdict as unknown, not as stopped.

## Self-match kills

`pkill -f 'port 8101'` matches **the shell that is issuing it**, because that shell's own command
line contains the string. Symptom: the command exits `-15` (SIGTERM) while killing nothing useful -
happened three times in one session, twice with a `pgrep -f` kill loop.

Safer order of preference:
1. Kill by PID (`kill -9 <pid>`) collected from a `process_manage` poll or from the launch output.
2. Bracket the pattern so it cannot match itself: `pkill -f 'port 81[0]1'`.
3. `pkill -x <exact-name>` for real binaries (safe, matches name only) - but note a wrapper/launcher
   may keep a different name, and a server ignoring SIGTERM needs `-9`.

## Sequencing GPU work

Do not chain GPU phases with pgrep-based wait loops. A wait on `while pgrep -x llama-bench` can fall
through in the gap between two cells of a bench loop and overlap two model loads on one card. Write a
single script that runs the phases in order, or gate phases on an explicit marker file / port check.

## Absence of evidence needs a VALIDATED meter

Three "nothing is happening" verdicts in one session were artifacts of the meter, not the system:

- a flat file mtime AND a flat record count in a store - the writer committed once per document, so
  both stayed flat for the entire duration of a long unit of work while CPU/GPU sat pinned;
- `strings <binary> | grep <feature>` returning 0 - the path was a ~14 KB wrapper ELF and the
  implementation (and the string) lived in a shared library that `ldd` reveals;
- a status endpoint reporting all zeros - the filter compared UPPERCASE names against a lowercase
  enum, so it matched nothing and read as "0 pending, 0 failed" finished.

Rule: before reporting a stall, a dead feature, or an empty queue, prove the meter CAN move. Sample a
counter you know grows (a log line whose number advances, a request counter on a busy server), print
RAW values or a `Counter` of them rather than asserting a name list, and confirm the artifact you are
reading is the one being executed/written (`ldd`, `readlink -f`, the process's own log, `mtime` of the
file the algorithm actually writes). A negative verdict from an unvalidated meter is not evidence - it
is one more thing to check. Corollary: when a slow job LOOKS wedged, pick the meter tied to the unit
of work that actually commits (`Chunk X of N` progress lines, per-request counters), not the totals.
