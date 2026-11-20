#!/usr/bin/env bash
# selftest for per-card gpu-claim. Uses a throwaway claim file; never touches the live one.
set -uo pipefail
C=${1:-/tmp/gpu-claim.v2}
T=/tmp/claimtest.$$.claim
export GPU_CLAIM_FILE=$T
rm -f "$T" "$T.mutex" "$T".tmp.*
pass=0; fail=0
ok()   { pass=$((pass+1)); printf 'ok   %s\n' "$1"; }
bad()  { fail=$((fail+1)); printf 'FAIL %s (rc=%s out=%s)\n' "$1" "${2:-?}" "${3:-}"; }
chk()  { local want=$1; shift; local name=$1; shift; local out rc; out=$("$@" 2>&1); rc=$?; [ "$rc" = "$want" ] && ok "$name" || bad "$name" "$rc" "$out"; }

# two long-lived holders
sleep 300 & H1=$!
sleep 300 & H2=$!
sleep 300 & H3=$!
trap 'kill $H1 $H2 $H3 2>/dev/null; rm -f "$T"*' EXIT

out=$("$C" status); [ "$out" = free ] && ok "status free" || bad "status free" 0 "$out"

"$C" acquire --pid $H1 --card card1 --note h1 >/dev/null || bad "h1 card1" $? ""
"$C" acquire --pid $H2 --card card2 --note h2 >/dev/null || bad "h2 card2" $? ""

out=$("$C" cards); rc=$?
[ "$out" = "card1 card2" ] && [ $rc = 3 ] && ok "cards = card1 card2" || bad "cards list" $rc "$out"

chk 3 "second card1 holder refused"   "$C" acquire --pid $H3 --card card1 --note h3
chk 3 "box-wide refused while split"  "$C" acquire --pid $H3 --note h3
chk 0 "same pid same card idempotent" "$C" acquire --pid $H1 --card card1 --note h1
chk 3 "widen own card1 -> all blocked by card2? (allowed: own narrow/widen)" "$C" acquire --pid $H1 --card card1,card2

"$C" release --pid $H1 >/dev/null || bad "release h1" $? ""
out=$("$C" cards); [ "$out" = "card2" ] && ok "cards = card2 after release" || bad "cards after release" 3 "$out"

chk 3 "box-wide still refused (card2 held)" "$C" acquire --pid $H1
"$C" release --pid $H2 >/dev/null
out=$("$C" status); [ "$out" = free ] && ok "free after both released" || bad "free after release" 0 "$out"

"$C" acquire --pid $H1 >/dev/null || bad "box-wide acquire" $? ""
chk 3 "card claim refused while box held" "$C" acquire --pid $H2 --card card2
chk 0 "own box -> card1 narrow"           "$C" acquire --pid $H1 --card card1 --note h1n
out=$("$C" cards); [ "$out" = "card1" ] && ok "narrowed to card1" || bad "narrow" 3 "$out"
chk 0 "own card1 -> box widen"            "$C" acquire --pid $H1
out=$("$C" cards); [ "$out" = all ] && ok "widened to all" || bad "widen" 3 "$out"
"$C" release --pid $H1 >/dev/null

# stale owner: kill a holder without releasing, next operation must prune it
"$C" acquire --pid $H3 --card card1 >/dev/null
kill $H3 2>/dev/null; wait $H3 2>/dev/null
out=$("$C" status); [ "$out" = free ] && ok "dead owner pruned" || bad "stale prune" 0 "$out"

# concurrency: two disjoint card claims in parallel both succeed
( "$C" with --card card1 --note a true ) & p1=$!
( "$C" with --card card2 --note b true ) & p2=$!
wait $p1; r1=$?; wait $p2; r2=$?
[ $r1 = 0 ] && [ $r2 = 0 ] && ok "parallel disjoint card claims" || bad "parallel disjoint" "$r1/$r2" ""
out=$("$C" status); [ "$out" = free ] && ok "trap released both" || bad "trap release" 0 "$out"

# with --if-free must skip (rc 0) when the card is held
"$C" acquire --pid $H1 --card card1 >/dev/null
out=$("$C" if-free --card card1 -- echo ran); rc=$?
[ $rc = 0 ] && case "$out" in skipped*) ok "if-free skips" ;; *) bad "if-free skip text" $rc "$out" ;; esac
out=$("$C" with --card card1 -- echo ran 2>&1); rc=$?
[ $rc = 3 ] && case "$out" in *refused*|*held*) ok "with exits 3 when held" ;; *) bad "with held text" $rc "$out" ;; esac
"$C" release --pid $H1 >/dev/null

# usage errors
chk 4 "unknown card rejected" "$C" acquire --card card9
chk 4 "unknown command rejected" "$C" bogus

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" = 0 ]
