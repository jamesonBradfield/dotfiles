# chezmoi run_once_install-hermes.ps1
# Provisions Hermes Agent CLI (not Desktop) on Windows.
# SkipSetup: user runs `hermes setup` manually after.
# HERMES_HOME is set automatically by the installer.

$ErrorActionPreference = "Stop"

$HermesBin = "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\hermes.exe"

# Guard: skip if already installed and functional
if (Test-Path $HermesBin) {
    Write-Host "[chezmoi] hermes already installed at $HermesBin — skipping."
    exit 0
}

Write-Host "[chezmoi] Installing Hermes Agent CLI..."

# Official install script with -SkipSetup (no interactive wizard)
$installScript = irm https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.ps1
& ([scriptblock]::Create($installScript)) -SkipSetup

if (Test-Path $HermesBin) {
    Write-Host "[chezmoi] Hermes Agent CLI installed successfully."
    Write-Host "[chezmoi] Run 'hermes setup' to configure your provider and model."
} else {
    Write-Error "[chezmoi] Hermes installation appears to have failed — $HermesBin not found."
    exit 1
}
