#!/usr/bin/env bash
# gpu-claim-watch — enforces the GPU claim per card, and on host memory.
#
# The claim is per card (see overnight/tools/gpu-claim). This watcher reads which
# cards are claimed and enforces only those cards' lanes:
#
#   card2 claimed (the display / Vulkan lane)
#     - llama-swap and comfyui are stopped (llama-swap gets /unload first, otherwise
#       its preload stanza grabs Vulkan0 on every restart);
#     - a stub answers every request on the model-lane ports with HTTP 503 and a JSON
#       error naming the claim, so anything that tries to load a model gets a refusal
#       instead of a hang and instead of 12 GB of weights.
#   card1 claimed (the HIP / training lane)
#     - the honcho deriver container is stopped.
#   box-wide claim (`all`)
#     - everything above.
#
# Memory is enforced by card, not by blanket veto: a service is stopped only when it
# holds VRAM on a *claimed* card above VRAM_MAX_KIB, or when free host RAM falls under
# RAM_FLOOR and it is the largest non-exempt service. A card2 teacher load therefore
# no longer dies because a card1 training job holds a claim.
#
# When a card's claim clears, its stub is killed and nothing is restarted
# automatically: the services are yours to start, so a finished measurement never
# silently reloads a model.
#
# Reads the same lock as overnight/tools/gpu-claim. Logs transitions only.

set -uo pipefail

SYSFS=${DFL_SYSFS_ROOT:-/sys}
RUNDIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
LOCK=${DFL_CLAIM_FILE:-${GPU_CLAIM_FILE:-$RUNDIR/gpu-busy.claim}}
CLAIM=${GPU_CLAIM_BIN:-/home/jamesontb/overnight/tools/gpu-claim}
COMPOSE_DIR=/home/jamesontb/honcho-server
INTERVAL=${INTERVAL:-10}
MONO_MAX=${MONO_MAX:-3221225472}          # 3 GiB host RAM
VRAM_MAX=${VRAM_MAX:-1048576}             # 1 GiB VRAM on a claimed card
RAM_FLOOR=${RAM_FLOOR:-0}                 # 0 = disabled; MiB of MemAvailable
STUB_PORTS=${STUB_PORTS:-8080 5829}
EXEMPT_FILE="${LOCK}.exempt"
STUB_PID=''
tick=0

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }

# ---------------------------------------------------------------- card bookkeeping
claimed_cards() {   # prints "all" or a space-separated card list; empty when free
  local out
  out=$("$CLAIM" cards 2>&1 | head -1)
  case "$out" in free) echo '' ;; *) echo "$out" ;; esac
}

claimed_has() {     # $1 card name -> 0 if that card is claimed (directly or box-wide)
  case "${CLAIMED:-}" in '') return 1 ;; all) return 0 ;; esac
  case " ${CLAIMED//,/ } " in *" $1 "*) return 0 ;; esac
  return 1
}

pdev_of_card() {    # card2 -> 0000:0a:00.0
  readlink -f "$SYSFS/class/drm/$1/device" 2>/dev/null | xargs -r basename
}

# ---------------------------------------------------------------- claim stub (card2)
stub_start() {
  [ -n "$STUB_PID" ] && return 0
  command -v python3 >/dev/null 2>&1 || { log "no python3, stub disabled"; return 0; }
  local note ports="$STUB_PORTS"
  note=$("$CLAIM" status 2>&1 | head -1)
  STUB_PORT_LIST="$ports" STUB_NOTE="$note" python3 - <<'PY' >/dev/null 2>&1 &
import json, os, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
note = os.environ.get("STUB_NOTE", "held")
body = json.dumps({"error": {"message": "GPU claimed (%s) — refusing to load a model"
                             % note, "type": "gpu_claimed", "code": 503}}).encode()
class H(BaseHTTPRequestHandler):
    def _r(self):
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_GET = do_POST = do_PUT = _r
    def log_message(self, *a): pass
def serve(port):
    try:
        HTTPServer(("127.0.0.1", port), H).serve_forever()
    except OSError:
        pass
for p in [int(x) for x in os.environ.get("STUB_PORT_LIST", "8080").split()]:
    threading.Thread(target=serve, args=(p,), daemon=True).start()
threading.Event().wait()
PY
  STUB_PID=$!
  log "claim stub listening on $ports (pid $STUB_PID)"
}

stub_stop() {
  [ -n "$STUB_PID" ] || return 0
  kill "$STUB_PID" 2>/dev/null && log "claim stub stopped"
  STUB_PID=''
}

cleanup() { stub_stop; }
trap cleanup EXIT

# ---------------------------------------------------------------- ownership
owner_units() {   # every claim holder's unit name, one per line
  local pid
  "$CLAIM" status 2>&1 | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | while read -r pid; do
    [ -n "$pid" ] || continue
    tr '/' '\n' < "/proc/$pid/cgroup" 2>/dev/null | grep -oE '[^/]+\.service' | tail -1
  done | sort -u
}

is_exempt() {     # $1 unit -> 0 if part of the owning job
  local u=$1 own x
  for own in $(owner_units); do [ "$u" = "$own" ] && return 0; done
  while read -r x; do [ -n "$x" ] && [ "$u" = "$x" ] && return 0; done < "$EXEMPT_FILE" 2>/dev/null
  return 1
}

# ---------------------------------------------------------------- memory guard
unit_vram() {     # prints "unit<TAB>card<TAB>MiB" per (unit, claimed card) over threshold
  local claimed="$1"
  CLAIMED_CARDS="$claimed" VRAM_MAX_KIB="$VRAM_MAX" SYSFS_ROOT="${SYSFS:-/sys}" python3 - <<'PY' 2>/dev/null
import glob, os, re, sys
claimed = set((os.environ.get("CLAIMED_CARDS") or "").split())
cap = int(os.environ.get("VRAM_MAX_KIB") or "1048576")
root = os.environ.get("SYSFS_ROOT") or "/sys"
if not claimed:
    sys.exit(0)
pdev2card = {}
for d in glob.glob(os.path.join(root, "class/drm/card[0-9]*")):
    name = os.path.basename(d)
    if not re.fullmatch(r"card\d+", name):
        continue
    try:
        pdev = os.path.basename(os.path.realpath(os.path.join(d, "device")))
    except OSError:
        continue
    pdev2card[pdev] = name
acc = {}
for fd in glob.glob("/proc/[0-9]*/fdinfo/[0-9]*"):
    try:
        with open(fd) as fh:
            txt = fh.read()
    except OSError:
        continue
    m = re.search(r"drm-memory-vram:\s+(\d+) KiB", txt)
    if not m:
        continue
    p = re.search(r"drm-pdev:\s+(\S+)", txt)
    if not p:
        continue
    card = pdev2card.get(p.group(1))
    if card not in claimed:
        continue
    pid = fd.split("/")[2]
    try:
        cg = open("/proc/%s/cgroup" % pid).read()
    except OSError:
        continue
    units = re.findall(r"([^/]+\.service)", cg)
    if not units:
        continue
    key = (units[-1], card)
    acc[key] = acc.get(key, 0) + int(m.group(1))
for (unit, card), kib in sorted(acc.items()):
    if kib > cap:
        print("%s\t%s\t%d" % (unit, card, kib // 1024))
PY
}

largest_service() {   # biggest non-exempt user service by RSS, if over MONO_MAX
  local u cur
  for u in $(systemctl --user list-units --type=service --state=running --no-legend 2>/dev/null | awk '{print $1}'); do
    case "$u" in gpu-claim-watch.service|hermes*.service) continue ;; esac
    is_exempt "$u" && continue
    cur=$(systemctl --user show -p MemoryCurrent --value "$u" 2>/dev/null)
    case "$cur" in ''|*[!0-9]*) continue ;; esac
    [ "$cur" -gt "$MONO_MAX" ] && printf '%s\t%s\n' "$cur" "$u"
  done | sort -rn | head -1
}

memory_guard() {
  local claimed; claimed=$(claimed_cards)
  [ -n "$claimed" ] || return 0

  # 1. VRAM on a claimed card is the hard rule.
  local unit card mib
  if [ "$claimed" != all ]; then
    while IFS=$'\t' read -r unit card mib; do
      [ -n "${unit:-}" ] || continue
      is_exempt "$unit" && continue
      log "$unit holds ${mib} MiB on claimed $card — stopping"
      systemctl --user stop "$unit" 2>/dev/null
      log "$unit stopped"
    done <<<"$(unit_vram "$claimed")"
  fi

  # 2. Host RAM floor, only when configured and actually breached.
  if [ "${RAM_FLOOR:-0}" -gt 0 ]; then
    local avail; avail=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo 2>/dev/null)
    case "$avail" in ''|*[!0-9]*) avail=999999 ;; esac
    if [ "$avail" -lt "$RAM_FLOOR" ]; then
      local big; big=$(largest_service)
      if [ -n "$big" ]; then
        local bytes=${big%%$'\t'*} u=${big##*$'\t'}
        log "MemAvailable ${avail} MiB < ${RAM_FLOOR} MiB; largest non-exempt service $u ($((bytes/1048576)) MiB) — stopping"
        systemctl --user stop "$u" 2>/dev/null
      fi
    fi
  fi
}

# ---------------------------------------------------------------- main loop
last_state=''

while :; do
  claimed=$(claimed_cards)
  CLAIMED=$claimed
  if [ -n "$claimed" ]; then state="held:$claimed"; else state=free; fi

  if [ "$state" != "$last_state" ]; then
    if [ "$state" = free ]; then
      log "claim free"
    else
      log "claim $state ($("$CLAIM" status 2>&1 | tr '\n' '; ' | sed 's/; $//'))"
    fi
    last_state=$state
  fi

  if [ -n "$claimed" ]; then
    # card2 lane: display / Vulkan
    if claimed_has card2; then
      for u in llama-swap comfyui; do
        systemctl --user is-active --quiet "$u" || continue
        log "$u active while card2 claimed — stopping"
        if [ "$u" = llama-swap ]; then
          curl -s -m 5 http://localhost:8080/unload >/dev/null 2>&1 || true
          sleep 2
        fi
        systemctl --user stop "$u"
        log "$u stopped"
      done
      stub_start
    else
      stub_stop
    fi
    # card1 lane: HIP / training
    if claimed_has card1; then
      if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'honcho-server-deriver-1'; then
        log "honcho deriver up while card1 claimed — stopping"
        ( cd "$COMPOSE_DIR" && docker compose stop deriver >/dev/null 2>&1 )
        log "deriver stopped"
      fi
    fi
    tick=$((tick+1))
    [ $((tick % 6)) -eq 0 ] && memory_guard
  fi

  sleep "$INTERVAL"
done
