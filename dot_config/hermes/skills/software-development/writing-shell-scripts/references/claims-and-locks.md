# Claims and locks

A claim that is not actually held excludes nothing, and the failure is silent:
the tool exits 0, the log says nothing, and two jobs land on the same GPU.

## The rule

Acquire, then **prove** the claim is held, then proceed.

```bash
CLAIM=~/projects/theseus-ops/tools/gpu-claim
REALPID=$$                      # or the pid of the long-lived process
"$CLAIM" acquire --card card2 --note my-job --pid "$REALPID" || exit 3
"$CLAIM" status | grep -q "my-job" || { echo "claim did not stick"; exit 3; }
trap '"$CLAIM" release --pid "$REALPID" 2>/dev/null' EXIT
```

## Why `--pid` is mandatory

Claim tools that default the owner to the invoking process record a pid that
exits as soon as the command returns. The next `status` call then sees a dead
owner, treats the claim as stale, and reports the resource free. Everything
downstream trusts that report.

Measured 2026-11-19: a watcher acquired card2 without `--pid`, `status` said
free one second later, a bench cell and a probe both started servers, and the
card hit 12.27 GiB of 12.27 GiB usable. One of them would have failed.

## Waiting for a claim

Poll with a cap, and fail loudly:

```bash
for i in $(seq 1 360); do
    "$CLAIM" acquire --card card2 --note my-job --pid "$REALPID" && break
    sleep 5
done
"$CLAIM" status | grep -q "my-job" || { echo "ABORT: card never freed"; exit 3; }
```

## Also check the resource itself

A claim says "no other claimant". It does not say the memory is free. After
acquiring, read the device and abort if it is above the threshold:

```bash
used=$(cat /sys/class/drm/card2/device/mem_info_vram_used)
[ "$used" -lt 2500000000 ] || { echo "ABORT: card2 at $((used/1048576)) MiB"; exit 7; }
```

Unique exit codes per abort reason (`exit 3` claim, `exit 7` busy) make the log
readable without guessing which condition fired.
