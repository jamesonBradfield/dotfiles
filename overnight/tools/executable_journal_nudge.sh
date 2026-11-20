#!/usr/bin/env bash
# Persistent nudge for the daily Solomon's-paradox journal entry.
# Escalates until the day's file is actually filled in.
#
#   stage 1  (+0:00)  the prompt itself, right after the file is created
#   stage 2  (+1:30)  still blank -> desktop + telegram
#   stage 3  (+3:30)  still blank -> both, more pointed
#   stage 4  (+6:30)  still blank -> both, final call
#
# Usage: journal-nudge [stage]      # stage = 2, 3 or 4
set -uo pipefail

DIR="${JOURNAL_DIR:-$HOME/journal}"
NAME="${JOURNAL_NAME:-Jameson Bradfield}"
STAGE="${1:-2}"
TODAY="$(date +%F)"
FILE="$DIR/$TODAY.md"

# Filled in = either the day's file has all three blanks replaced with real
# words, or it was marked done (e.g. saved from the web viewer, which writes
# the .done marker itself so nudges stop immediately).
is_blank() {
    local f="$1"
    [ -f "$f" ] || return 0
    [ -f "${f%.md}.done" ] && return 1
    # If none of the three blanks remain untouched, the entry counts as done.
    if grep -qE '^\*\*.+\*\* wants +[^_[:space:]]' "$f" \
    && grep -qE '^but +[^_[:space:]]' "$f" \
    && grep -qE '^so they should +[^_[:space:]]' "$f"; then
        return 1   # not blank -> done
    fi
    return 0       # blank -> keep nudging
}

notify_desktop() {
    local title="$1" body="$2"
    notify-send -u critical -t 60000 "$title" "$body" 2>/dev/null || true
}

telegram() {
    local body="$1"
    command -v hermes >/dev/null 2>&1 || return 0
    # No LLM, no agent loop; reuses the gateway's stored Telegram credentials.
    timeout 60 hermes send -t telegram "$body" >/dev/null 2>&1 || true
}

case "$STAGE" in
  2)
    msg="Journal still blank.

**$NAME** wants ____________
but ____________ is stopping them,
so they should ____________

Three blanks. One line each. ~$DIR/$TODAY.md"
    notify_desktop "Journal — still blank" "$msg"
    telegram "$msg"
    ;;
  3)
    msg="Still blank. Same frame, $NAME:

**$NAME** wants ____________
but ____________ is stopping them,
so they should ____________

If you genuinely don't know, write 'don't know yet' — that's a real answer
and it breaks the freeze. Fill: $DIR/$TODAY.md"
    notify_desktop "Journal — 2nd nudge" "$msg"
    telegram "$msg"
    ;;
  4)
    msg="Last nudge. If it's still blank tomorrow, say so and I'll stop.

**$NAME** wants ____________
but ____________ is stopping them,
so they should ____________

$DIR/$TODAY.md"
    notify_desktop "Journal — final nudge" "$msg"
    telegram "$msg"
    ;;
  *)
    echo "usage: journal-nudge [2|3|4]" >&2; exit 2;;
esac

exit 0