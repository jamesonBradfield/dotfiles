# =============================================================================
# Chezmoi run_once_after script (PowerShell) — auto-executes on 'chezmoi apply'.
# Installs winget packages + scoop + wezterm-nightly.
# Only runs once; tracked by hash in chezmoistate.
# =============================================================================
$ErrorActionPreference = "Continue"

function info($msg)  { Write-Host "[+] $msg" -ForegroundColor Green }
function warn($msg)  { Write-Host "[!] $msg" -ForegroundColor Yellow }

# Ensure winget is findable (WindowsApps may be missing from PATH)
$WindowsApps = "$env:LOCALAPPDATA\Microsoft\WindowsApps"
if ($env:PATH -notlike "*$WindowsApps*") {
    info "Adding WindowsApps to user PATH..."
    [Environment]::SetEnvironmentVariable(
        "Path",
        [Environment]::GetEnvironmentVariable("Path", "User") + ";$WindowsApps",
        "User"
    )
    $env:PATH = "$env:PATH;$WindowsApps"
}

# ---------------------------------------------------------------------------
# Winget packages (deduped — no GnuWin32.Make, no wez.wezterm)
# ---------------------------------------------------------------------------
info "Installing winget packages..."

$packages = @(
    "Microsoft.WindowsTerminal"
    "Git.Git"
    "GitHub.cli"
    "ajeetdsouza.zoxide"
    "Neovim.Neovim"
    "OpenJS.NodeJS"
    "Python.Python.3.12"
    "Python.Launcher"
    "Rustlang.Rustup"
    "zig.zig"
    "DenoLand.Deno"
    "Kitware.CMake"
    "Ninja-build.Ninja"
    "ezwinports.make"
    "BurntSushi.ripgrep.GNU"
    "voidtools.Everything"
    "Gyan.FFmpeg.Essentials"
    "SST.opencode"
    "mostlygeek.llama-swap"
    "Tailscale.Tailscale"
    "Docker.DockerDesktop"
    "glzr-io.glazewm"
    "Flow-Launcher.Flow-Launcher"
    "NSSM.NSSM"
    "Google.Chrome.EXE"
    "flux.flux"
)

foreach ($pkg in $packages) {
    info "  winget install $pkg"
    winget install --accept-source-agreements --accept-package-agreements $pkg 2>&1
    if ($LASTEXITCODE -ne 0) {
        warn "  winget install $pkg FAILED (continuing)"
    }
}

# ---------------------------------------------------------------------------
# Scoop + wezterm-nightly
# ---------------------------------------------------------------------------
info "Installing scoop + wezterm-nightly..."
if (-not (Get-Command scoop -ErrorAction SilentlyContinue)) {
    Set-ExecutionPolicy RemoteSigned -Scope CurrentUser -Force
    iwr -useb get.scoop.sh | iex
}
scoop bucket add versions 2>&1 | Out-Null
scoop install wezterm-nightly 2>&1
if ($LASTEXITCODE -ne 0) { warn "scoop install wezterm-nightly failed." }

# ---------------------------------------------------------------------------
# Winget export
# ---------------------------------------------------------------------------
info "Regenerating winget package list..."
$configDir = "$env:USERPROFILE\.config"
if (-not (Test-Path $configDir)) { New-Item -ItemType Directory -Path $configDir -Force | Out-Null }
winget export -o "$configDir\winget-packages.json" --accept-source-agreements 2>&1 | Out-Null

info "Bootstrap complete."
