#!/usr/bin/env bash
# =============================================================================
# Chezmoi run_once_after script — auto-executes on 'chezmoi apply'.
# Installs winget packages + scoop + wezterm-nightly.
# Only runs once; tracked by hash in chezmoistate.
# =============================================================================
set -euo pipefail

GREEN='\033[0;32m'; YELLOW='\033[0;33m'; NC='\033[0m'
info() { echo -e "${GREEN}[+]${NC} $*"; }
warn() { echo -e "${YELLOW}[!]${NC} $*"; }

info "=== Bootstrap: ensure winget in PATH ==="
powershell -NoProfile -Command '[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";" + "$env:LOCALAPPDATA\Microsoft\WindowsApps", "User")'
# Refresh PATH in current session
export PATH="$PATH:$(powershell -NoProfile -Command 'echo $env:LOCALAPPDATA')/Microsoft/WindowsApps"

info "=== Bootstrap: winget packages ==="

winget install --accept-source-agreements --accept-package-agreements \
    Microsoft.WindowsTerminal \
    Git.Git \
    GitHub.cli \
    ajeetdsouza.zoxide \
    Neovim.Neovim \
    OpenJS.NodeJS \
    Python.Python.3.12 \
    Python.Launcher \
    Rustlang.Rustup \
    zig.zig \
    DenoLand.Deno \
    Kitware.CMake \
    Ninja-build.Ninja \
    ezwinports.make \
    BurntSushi.ripgrep.GNU \
    voidtools.Everything \
    Gyan.FFmpeg.Essentials \
    SST.opencode \
    mostlygeek.llama-swap \
    Tailscale.Tailscale \
    Docker.DockerDesktop \
    glzr-io.glazewm \
    Flow-Launcher.Flow-Launcher \
    NSSM.NSSM \
    Google.Chrome.EXE \
    flux.flux \
    2>&1 || warn "Some winget packages failed — review output above."

info "=== Bootstrap: scoop + wezterm-nightly ==="
if ! command -v scoop &>/dev/null; then
    powershell -NoProfile -Command "Set-ExecutionPolicy RemoteSigned -Scope CurrentUser -Force"
    powershell -NoProfile -Command "iwr -useb get.scoop.sh | iex"
fi
scoop bucket add versions 2>/dev/null || true
scoop install wezterm-nightly 2>&1 || warn "scoop install wezterm-nightly failed."

info "=== Bootstrap: winget export ==="
winget export -o "$HOME/.config/winget-packages.json" --accept-source-agreements 2>&1 || true

info "=== Bootstrap complete ==="
