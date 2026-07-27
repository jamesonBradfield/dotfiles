#!/usr/bin/env bash
set -euo pipefail

# ── scoop-sync.sh ─────────────────────────────────────────────────────────────
# Export/import scoop package manifest for chezmoi tracking.
# The JSON file lives at ~/.config/scoop/scoop-packages.json alongside the
# existing config.json.  scoop import handles dedup — already-installed
# packages are skipped, so "import" is safe to run repeatedly.
#
# Usage:
#   scoop-sync.sh export          → overwrite scoop-packages.json from current state
#   scoop-sync.sh import          → install missing packages from scoop-packages.json
#   scoop-sync.sh status          → show diff between file and current state
# ───────────────────────────────────────────────────────────────────────────────

PACKAGES_FILE="$HOME/.config/scoop/scoop-packages.json"

# ── Usage ──────────────────────────────────────────────────────────────────────
usage() {
    cat <<EOF
Usage: $0 {export|import|status}

  export   Save current scoop state → $PACKAGES_FILE
  import   Install missing packages from $PACKAGES_FILE
  status   Show what's in the file vs what's installed

scoop-packages.json is tracked by chezmoi — run export after adding/removing
packages, then chezmoi re-add + commit.
EOF
    exit 0
}

# ── Helpers ────────────────────────────────────────────────────────────────────
list_installed() {
    # Output one "name version" pair per line from the current scoop state
    scoop list 2>/dev/null | awk 'NR>2 {print $1, $2}'
}

list_from_file() {
    # Output one "name version" pair per line from the saved JSON
    # Uses python because jq isn't guaranteed on Windows
    python3 -c "
import json, sys
with open('$PACKAGES_FILE') as f:
    data = json.load(f)
for app in data.get('apps', []):
    print(app['Name'], app.get('Version',''))
" 2>/dev/null
}

# ── Main ───────────────────────────────────────────────────────────────────────
case "${1:-help}" in
    export)
        echo "→ Exporting scoop packages to $PACKAGES_FILE"
        scoop export > "$PACKAGES_FILE"
        count=$(python3 -c "import json; print(len(json.load(open('$PACKAGES_FILE'))['apps']))" 2>/dev/null || echo "?")
        echo "  $count packages exported."
        echo "  Next: chezmoi re-add ~/.config/scoop/scoop-packages.json && chezmoi cd && git commit"
        ;;

    import)
        if [ ! -f "$PACKAGES_FILE" ]; then
            echo "Error: $PACKAGES_FILE not found — run '$0 export' first on the source machine." >&2
            exit 1
        fi
        echo "→ Importing scoop packages from $PACKAGES_FILE"
        echo "  (already-installed packages are skipped)"
        scoop import "$PACKAGES_FILE"
        ;;

    status)
        if [ ! -f "$PACKAGES_FILE" ]; then
            echo "No saved manifest yet. Run '$0 export' to create one."
            exit 0
        fi
        echo "=== Installed (current) vs Saved ($PACKAGES_FILE) ==="
        echo ""
        # Show added/missing/changed using diff
        tmp_installed=$(mktemp)
        tmp_saved=$(mktemp)
        trap "rm -f $tmp_installed $tmp_saved" EXIT
        list_installed | sort > "$tmp_installed"
        list_from_file | sort > "$tmp_saved"

        added=$(comm -13 "$tmp_saved" "$tmp_installed")
        removed=$(comm -23 "$tmp_saved" "$tmp_installed")

        if [ -n "$added" ]; then
            echo "  + Installed but not in manifest:"
            echo "$added" | sed 's/^/      /'
        fi
        if [ -n "$removed" ]; then
            echo "  - In manifest but not installed:"
            echo "$removed" | sed 's/^/      /'
        fi
        if [ -z "$added" ] && [ -z "$removed" ]; then
            echo "  In sync — no drift."
        fi
        ;;

    help|--help|-h)
        usage
        ;;

    *)
        echo "Unknown command: ${1:-}" >&2
        usage
        ;;
esac
