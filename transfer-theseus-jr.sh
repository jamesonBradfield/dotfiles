#!/usr/bin/env bash
# =============================================================================
# theseus-1 → theseus-jr one-shot transfer
# Run this ON theseus-jr after both machines are on Tailscale.
# theseus-1: 100.93.86.1 (SSH on port 2222)
# =============================================================================
set -euo pipefail

THESEUS_1="theseus-1.tail48cc99.ts.net"
SSH_PORT="2222"
SRC_USER="mcraf"
SRC_HOME="/c/Users/${SRC_USER}"
ME="${USERNAME:-mcraf}"
MY_HOME="/c/Users/${ME}"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[0;33m'; NC='\033[0m'
info()  { echo -e "${GREEN}[+]${NC} $*"; }
warn()  { echo -e "${YELLOW}[!]${NC} $*"; }
err()   { echo -e "${RED}[x]${NC} $*"; exit 1; }

# ---------------------------------------------------------------------------
# Prerequisites
# ---------------------------------------------------------------------------
info "Checking Tailscale..."
tailscale status >/dev/null 2>&1 || err "Tailscale not running. Install and connect first."
info "Tailscale is up."

info "Checking SSH to theseus-1 (port $SSH_PORT)..."
ssh -o ConnectTimeout=5 -o BatchMode=yes -p "$SSH_PORT" "${SRC_USER}@${THESEUS_1}" "echo ok" >/dev/null 2>&1 || {
    warn "Cannot SSH to theseus-1 yet."
    warn "On theseus-1, add this machine's pubkey:"
    warn "  type ~/.ssh/id_ed25519.pub | ssh ${SRC_USER}@${THESEUS_1} -p ${SSH_PORT} 'cat >> ~/.ssh/authorized_keys'"
    warn "Then re-run this script."
    exit 1
}
info "SSH to theseus-1 works."

# ---------------------------------------------------------------------------
# 1. Winget packages (deduped — no GnuWin32.Make, no wez.wezterm)
# ---------------------------------------------------------------------------
info "Installing winget packages..."

WINGET_PACKAGES=(
    # -- Shell & terminal --
    "Microsoft.WindowsTerminal"
    "Git.Git"
    "GitHub.cli"
    "ajeetdsouza.zoxide"

    # -- Editors --
    "Neovim.Neovim"

    # -- Languages & toolchains --
    "OpenJS.NodeJS"
    "Python.Python.3.12"
    "Python.Launcher"
    "Rustlang.Rustup"
    "zig.zig"
    "DenoLand.Deno"
    "Kitware.CMake"
    "Ninja-build.Ninja"
    "ezwinports.make"               # NOT GnuWin32.Make (ancient, 3.81)

    # -- Search & files --
    "BurntSushi.ripgrep.GNU"
    "voidtools.Everything"
    "Gyan.FFmpeg.Essentials"

    # -- AI / LLM --
    "SST.opencode"
    "mostlygeek.llama-swap"

    # -- Networking --
    "Tailscale.Tailscale"

    # -- Docker --
    "Docker.DockerDesktop"

    # -- Window manager --
    "glzr-io.glazewm"
    "Flow-Launcher.Flow-Launcher"

    # -- Service management --
    "NSSM.NSSM"

    # -- Browsers --
    "Google.Chrome.EXE"

    # -- Display / screen --
    "flux.flux"

    # -- Visual Studio (skip on a craptop — comment out if too heavy) --
    # "Microsoft.VisualStudio.Community"

    # -- Media & creative (skip on craptop — comment out) --
    # "BlenderFoundation.Blender"
    # "GodotEngine.GodotEngine"
    # "OBSProject.OBSStudio"
    # "Graphviz.Graphviz"
    # "Audacity.Audacity"
    # "calibre.calibre"

    # -- Gaming (skip on craptop) --
    # "Valve.Steam"
    # "Stormix.DeadlockModManager"
    # "Overwolf.CurseForge"
    # "NexusMods.Vortex"
    # "CloudImperiumGames.RSILauncher"
    # "Guru3D.RTSS"
    # "Rem0o.FanControl"
    # "Unigine.SuperpositionBenchmark"
    # "CXWorld.CapFrameX"
    # "Futuremark.FuturemarkSystemInfo"
    # "CPUID.CPU-Z"
    # "Plex.Plex"
    # "Plex.Plexamp"
    # "ClassicOldSong.Apollo"
    # "ShaulEizikovich.vJoyDeviceDriver"
    # "ViGEm.ViGEmBus"
    # "Nefarius.HidHide"
    # "namazso.PawnIO"
    # "AntibodySoftware.WizTree"
    # "ppe.osu"
    # "Meazure.GuardianBrowser"
)

for pkg in "${WINGET_PACKAGES[@]}"; do
    info "  winget install $pkg"
    winget install --accept-source-agreements --accept-package-agreements "$pkg" 2>&1 || \
        warn "  winget install $pkg FAILED — continuing"
done

# ---------------------------------------------------------------------------
# 2. Scoop + wezterm-nightly
# ---------------------------------------------------------------------------
info "Installing scoop..."
if ! command -v scoop &>/dev/null; then
    powershell -NoProfile -Command "Set-ExecutionPolicy RemoteSigned -Scope CurrentUser -Force"
    powershell -NoProfile -Command "iwr -useb get.scoop.sh | iex"
fi

info "Adding scoop 'versions' bucket (for wezterm-nightly)..."
scoop bucket add versions 2>/dev/null || true

info "Installing wezterm-nightly via scoop..."
scoop install wezterm-nightly

# ---------------------------------------------------------------------------
# 3. Transfer SSH keys FIRST (needed for chezmoi clone)
# ---------------------------------------------------------------------------
info "Transferring SSH keys..."
mkdir -p "${MY_HOME}/.ssh"
scp -P "$SSH_PORT" "${SRC_USER}@${THESEUS_1}:${SRC_HOME}/.ssh/id_ed25519"     "${MY_HOME}/.ssh/"
scp -P "$SSH_PORT" "${SRC_USER}@${THESEUS_1}:${SRC_HOME}/.ssh/id_ed25519.pub" "${MY_HOME}/.ssh/"
scp -P "$SSH_PORT" "${SRC_USER}@${THESEUS_1}:${SRC_HOME}/.ssh/config"         "${MY_HOME}/.ssh/"
scp -P "$SSH_PORT" "${SRC_USER}@${THESEUS_1}:${SRC_HOME}/.ssh/known_hosts"    "${MY_HOME}/.ssh/"

# Fix Windows ACLs — SSH is picky about key file permissions
info "Fixing SSH key permissions..."
icacls "${MY_HOME}/.ssh/id_ed25519"     /inheritance:r /grant:r "${ME}:(R)"         2>/dev/null
icacls "${MY_HOME}/.ssh/id_ed25519.pub" /inheritance:r /grant:r "${ME}:(R)"         2>/dev/null
icacls "${MY_HOME}/.ssh/config"         /inheritance:r /grant:r "${ME}:(R)"         2>/dev/null
icacls "${MY_HOME}/.ssh"                /inheritance:r /grant:r "${ME}:(OI)(CI)(F)" 2>/dev/null
info "SSH keys done."

# ---------------------------------------------------------------------------
# 4. Chezmoi dotfiles (from Tailscale remote)
#    Covers: wezterm, gh, nvim, opencode, scoop, .gitconfig
# ---------------------------------------------------------------------------
info "Installing chezmoi..."
winget install --accept-source-agreements twpayne.chezmoi 2>&1 || \
    scoop install chezmoi 2>&1 || \
    warn "Could not install chezmoi — install manually and re-run from here"

CHEZMOI_REMOTE="ssh://${SRC_USER}@${THESEUS_1}:${SSH_PORT}/jamesonBradfield/dotfiles.git"

info "Initializing chezmoi from Tailscale remote..."
chezmoi init --apply "${CHEZMOI_REMOTE}" 2>&1 || {
    warn "chezmoi init failed."
    warn "The remote expects: ${CHEZMOI_REMOTE}"
    warn "Verify the repo path on theseus-1 and re-run: chezmoi init --apply <url>"
}

info "chezmoi applied: wezterm, gh, nvim, opencode, scoop, .gitconfig ✓"

# ---------------------------------------------------------------------------
# 5. Regenerate winget export
# ---------------------------------------------------------------------------
info "Regenerating winget package list..."
mkdir -p "${MY_HOME}/.config"
winget export -o "${MY_HOME}/.config/winget-packages.json" --accept-source-agreements 2>&1 || \
    warn "winget export failed — run manually later"

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo ""
echo "============================================"
echo " Transfer complete."
echo ""
echo " All configs managed by chezmoi:"
echo "   ~/.config/wezterm/wezterm.lua"
echo "   ~/.config/gh/config.yml, hosts.yml"
echo "   ~/.config/opencode/opencode.jsonc"
echo "   ~/.config/nvim/"
echo "   ~/.config/scoop/config.json"
echo "   ~/.gitconfig"
echo ""
echo " Manual steps remaining:"
echo "   1. Set up Visual Studio (if needed):"
echo "      winget install Microsoft.VisualStudio.Community"
echo "   2. OpenCode: run 'opencode' to install node deps"
echo "   3. Verify chezmoi:"
echo "      chezmoi diff"
echo "   4. Regenerate winget export:"
echo "      winget export -o ~/.config/winget-packages.json"
echo "============================================"
