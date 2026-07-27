#!/usr/bin/env bash
set -euo pipefail

# ── Defaults ───────────────────────────────────────────────────────────────────
JOBS=32
PROFILE_SECONDS=30
FEATURES="profiling"
BUILD_MODE="debug"
DO_PROFILE=false
USE_TIMEOUT=true
LAUNCH_EDITOR=true
EDITOR_FORCED=false
KILL_GODOT=true
SCENE=""
GODOT_PASSTHROUGH=""

# ── Usage ──────────────────────────────────────────────────────────────────────
usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Flags (values):
  -j, --jobs <N>            Cargo build parallel jobs         (default: $JOBS)
  -t, --profile-time <N>    Tracy capture duration in seconds  (default: $PROFILE_SECONDS)
  -f, --features <FEATURES> Cargo --features string           (default: "$FEATURES")
  -s, --scene <NAME>        Godot scene to run                (default: "$SCENE")

Build control:
  -r, --release             Build with --release
  -d, --debug               Build without --release            (default)

Passthrough:
  -p, --passthrough <ARGS>  Extra arguments forwarded to godot

Behavioral flags:
  -n, --no-profile          Build only, skip all Godot
  -T, --no-timeout          Run Godot without timeout wrapper
  -K, --no-kill             Don't kill existing Godot before launching
  -e, --editor              Launch Godot editor (overrides --scene, default)
  -h, --help                Show this help and exit

Examples:
  $0                                    # debug build + launch editor
  $0 -n                                 # debug build only, no Godot
  $0 -s main.tscn                       # debug build + run scene
  $0 -s main.tscn -t 10                 # debug build + 10s profile + run scene
  $0 -r -s main.tscn -p "--headless"    # release build + run scene headless
EOF
    exit 0
}

# ── Parse flags ────────────────────────────────────────────────────────────────
OPTS="j:t:f:s:r d p: n T K e h"
LONGOPTS="jobs:,profile-time:,features:,scene:,release,debug,passthrough:,no-profile,no-timeout,no-kill,editor,help"

PARSED=$(getopt -o "$OPTS" -l "$LONGOPTS" -n "$0" -- "$@") || exit 1
eval set -- "$PARSED"

while true; do
    case "$1" in
        -j|--jobs)           JOBS="$2";            shift 2 ;;
        -t|--profile-time)   PROFILE_SECONDS="$2";  shift 2 ;;
        -f|--features)       FEATURES="$2";        shift 2 ;;
        -s|--scene)          SCENE="$2";           shift 2 ;;
        -r|--release)        BUILD_MODE="release"; shift   ;;
        -d|--debug)          BUILD_MODE="debug";   shift   ;;
        -p|--passthrough)    GODOT_PASSTHROUGH="$2"; shift 2 ;;
        -n|--no-profile)     DO_PROFILE=false
                              LAUNCH_EDITOR=false;  shift   ;;
        -T|--no-timeout)     USE_TIMEOUT=false;     shift   ;;
        -K|--no-kill)        KILL_GODOT=false;      shift   ;;
        -e|--editor)         LAUNCH_EDITOR=true
                              EDITOR_FORCED=true;   shift   ;;
        -h|--help)           usage ;;
        --) shift; break ;;
        *) echo "Internal error: unhandled option: $1" >&2; exit 1 ;;
    esac
done

# ── Post-parse: scene implies run mode (unless editor explicitly forced) ─────
if [ -n "$SCENE" ] && ! $EDITOR_FORCED; then
    LAUNCH_EDITOR=false
fi

# ── Resolve paths relative to CWD (run from project root) ─────────────────────
PROJECT_ROOT="$(pwd)"
RUST_DIR="$PROJECT_ROOT/.rust"

# ── 1. Build ─────────────────────────────────────────────────────────────────
echo "=== Build (mode=$BUILD_MODE, features=$FEATURES, jobs=$JOBS) ==="
cd "$RUST_DIR"

BUILD_FLAGS=()
if [ "$BUILD_MODE" = "release" ]; then
    BUILD_FLAGS+=("--release")
fi
if [ -n "$FEATURES" ]; then
    BUILD_FLAGS+=("--features" "$FEATURES")
fi

cargo build "${BUILD_FLAGS[@]}" -j "$JOBS"

# ── 2. Godot: skip / editor / run ────────────────────────────────────────────
if ! $DO_PROFILE && ! $LAUNCH_EDITOR && [ -z "$SCENE" ]; then
    echo "=== Skipping Godot (build only) ==="
    echo "Build complete."
    exit 0
fi

# ── Kill stale Godot before launching ───────────────────────────────────────
if $KILL_GODOT; then
    echo "=== Killing existing Godot ==="
    powershell -Command "Get-Process | Where-Object { \$_.MainWindowTitle -like '*Godot Engine*' } | Stop-Process -Force" 2>/dev/null || true
    sleep 1
fi

if $LAUNCH_EDITOR; then
    echo "=== Launching Godot editor (detached) ==="
    godot --path "$PROJECT_ROOT" --editor $GODOT_PASSTHROUGH >/dev/null 2>&1 &
    disown
    exit 0
fi

# Require a scene to run
if [ -z "$SCENE" ]; then
    echo "Error: no scene specified (use -s <scene>)" >&2
    exit 1
fi

# ── 5a. Tracy capture (if profiling) ─────────────────────────────────────────
if $DO_PROFILE; then
    TRACE_DIR="$PROJECT_ROOT/traces"
    mkdir -p "$TRACE_DIR"
    TIMESTAMP=$(date +%Y%m%d_%H%M%S)
    TRACE_FILE="$TRACE_DIR/trace_${TIMESTAMP}.tracy"
    CSV_FILE="$TRACE_DIR/trace_${TIMESTAMP}.csv"

    echo "=== Tracy capture (${PROFILE_SECONDS}s, output: $TRACE_FILE) ==="
    tracy-capture -f -o "$TRACE_FILE" &
    CAPTURE_PID=$!
    sleep 1
fi

# ── 5b. Run Godot ────────────────────────────────────────────────────────────
GODOT_CMD="godot --path \"$PROJECT_ROOT\" --scene \"$SCENE\" $GODOT_PASSTHROUGH"

if $DO_PROFILE && $USE_TIMEOUT; then
    echo "Running Godot (${PROFILE_SECONDS}s timeout)..."
    timeout ${PROFILE_SECONDS}s bash -c "$GODOT_CMD" || true
elif $DO_PROFILE && ! $USE_TIMEOUT; then
    echo "Running Godot (no timeout)..."
    bash -c "$GODOT_CMD" || true
else
    echo "Running Godot (detached)..."
    bash -c "$GODOT_CMD" >/dev/null 2>&1 &
    disown
fi

# ── 5c. Finalize Tracy ──────────────────────────────────────────────────────
if $DO_PROFILE; then
    echo "Waiting for Tracy capture to finalize..."
    wait $CAPTURE_PID

    echo "Exporting CSV..."
    tracy-csvexport "$TRACE_FILE" > "$CSV_FILE"
    echo "Trace: $TRACE_FILE"
    echo "CSV:   $CSV_FILE"
fi

echo "Build complete."
