#!/usr/bin/env bash
# Exercise the per-card watcher against throwaway claim files and shadowed systemctl/docker.
set -uo pipefail
W=${1:-/tmp/gpu-claim-watch.v2}
C=/tmp/gpu-claim.v2
T=/tmp/watchtest.$$.claim
export GPU_CLAIM_FILE=$T DFL_CLAIM_FILE=$T GPU_CLAIM_BIN=$C
rm -f "$T"*; : > "$T.exempt"
mkdir -p /tmp/fakebin
cat > /tmp/fakebin/systemctl <<'EOF'
#!/usr/bin/env bash
echo "systemctl $*" >> /tmp/watchtest.actions
case "$*" in
  *is-active*) exit 0 ;;
esac
exit 0
EOF
cat > /tmp/fakebin/docker <<'EOF'
#!/usr/bin/env bash
case "$*" in
  "ps --format {{.Names}}") echo honcho-server-deriver-1 ;;
esac
exit 0
EOF
chmod +x /tmp/fakebin/systemctl /tmp/fakebin/docker
: > /tmp/watchtest.actions
sleep 400 & H=$!
trap 'kill $H 2>/dev/null; rm -f "$T"* /tmp/watchtest.actions; rm -rf /tmp/fakebin' EXIT

run() {  # $1 seconds
  PATH=/tmp/fakebin:$PATH INTERVAL=1 STUB_PORTS=5911 RAM_FLOOR=0 \
    timeout "$1" bash "$W" >>/tmp/watchtest.out 2>&1
}

: > /tmp/watchtest.out
echo "--- case 1: card2 claimed (expect stub + llama-swap/comfyui stop, no deriver stop)"
"$C" acquire --pid $H --card card2 --note t2 >/dev/null
run 4
"$C" release --pid $H >/dev/null
grep -c "stub listening" /tmp/watchtest.out | sed 's/^/  stub starts: /'
grep -c "llama-swap active while card2" /tmp/watchtest.out | sed 's/^/  llamaswap stops: /'
grep -c "honcho deriver up" /tmp/watchtest.out | sed 's/^/  deriver stops: /'

echo "--- case 2: card1 claimed (expect deriver stop, no stub)"
: > /tmp/watchtest.out
"$C" acquire --pid $H --card card1 --note t1 >/dev/null
run 4
"$C" release --pid $H >/dev/null
grep -c "stub listening" /tmp/watchtest.out | sed 's/^/  stub starts: /'
grep -c "honcho deriver up" /tmp/watchtest.out | sed 's/^/  deriver stops: /'
grep -c "llama-swap active while card2" /tmp/watchtest.out | sed 's/^/  llamaswap stops: /'

echo "--- case 3: box-wide claim (expect everything)"
: > /tmp/watchtest.out
"$C" acquire --pid $H --note tall >/dev/null
run 4
"$C" release --pid $H >/dev/null
grep -c "stub listening" /tmp/watchtest.out | sed 's/^/  stub starts: /'
grep -c "honcho deriver up" /tmp/watchtest.out | sed 's/^/  deriver stops: /'

echo "--- case 4: free box (expect no actions, no stub)"
: > /tmp/watchtest.out
run 3
grep -cE "stub listening|deriver up|llama-swap active" /tmp/watchtest.out | sed 's/^/  actions: /'
tail -3 /tmp/watchtest.out | sed 's/^/  /'

echo "--- case 5: VRAM attribution against a claimed card"
sed -n '/^unit_vram()/,/^}$/p' "$W" > /tmp/uv_only.sh
out=$(VRAM_MAX=1048576 bash -c 'source /tmp/uv_only.sh; VRAM_MAX=1048576; CLAIMED_CARDS=card1 unit_vram card1')
if [ -n "$out" ]; then echo "  $out" | sed 's/^/  attributed: /'; else echo "  (nothing over threshold on card1 right now)"; fi
