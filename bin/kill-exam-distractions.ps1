# kill-exam-distractions.ps1
# Gracefully close all processes listed in ~\.exam-close-list.txt
# Run populate-exam-processes.ps1 first to build the list.
# Usage: .\kill-exam-distractions.ps1
#        .\kill-exam-distractions.ps1 -List "custom-list.txt"

param([string]$List = "$env:USERPROFILE\.exam-close-list.txt")

# === NEVER KILL (system-critical) ===
$NeverKill = @(
    "Idle", "System", "csrss", "wininit", "winlogon", "lsass",
    "smss", "services", "svchost", "spoolsv", "dwm",
    "RuntimeBroker", "ctfmon", "sihost", "audiodg",
    "TextInputHost", "fontdrvhost", "WmiPrvSE", "WUDFHost",
    "Secure System", "Registry", "MemCompression",
    "powershell", "pwsh", "conhost", "cmd", "WindowsTerminal"
)

# ===================================================================
# FUNCTIONS
# ===================================================================

function Close-ProcessGracefully {
    param([System.Diagnostics.Process]$Process, [string]$Name)

    try {
        # Attempt 1: Graceful close via WM_CLOSE (gives apps a chance to save)
        if ($Process.MainWindowHandle -ne [IntPtr]::Zero) {
            $Process.CloseMainWindow() | Out-Null
        }

        # Wait up to 2 seconds for graceful shutdown
        $Process.WaitForExit(2000) | Out-Null

        if (-not $Process.HasExited) {
            # Attempt 2: Force kill
            $Process.Kill()
            $Process.WaitForExit(3000) | Out-Null
            if (-not $Process.HasExited) {
                Write-Host "  FORCE: $Name (PID $($Process.Id))" -ForegroundColor Red
            } else {
                Write-Host "  FORCE: $Name (PID $($Process.Id))" -ForegroundColor DarkRed
            }
        } else {
            Write-Host "  CLOSED: $Name (PID $($Process.Id))" -ForegroundColor Green
        }
    } catch {
        # Process may have exited between check and kill -- not an error
        Write-Host "  GONE: $Name (already exited)" -ForegroundColor DarkGray
    }
}

# ===================================================================
# MAIN
# ===================================================================

Write-Host "`n========================================" -ForegroundColor Magenta
Write-Host "  EXAM MODE -- Killing Distractions" -ForegroundColor Magenta
Write-Host "========================================`n" -ForegroundColor Magenta

# Load the kill list
if (-not (Test-Path $List)) {
    Write-Host "ERROR: Kill list not found: $List" -ForegroundColor Red
    Write-Host "Run populate-exam-processes.ps1 first to build it." -ForegroundColor Yellow
    exit 1
}

$targets = Get-Content $List | Where-Object { $_ -match '\S' } | ForEach-Object { $_.Trim() }

if ($targets.Count -eq 0) {
    Write-Host "Kill list is empty. Nothing to close." -ForegroundColor Yellow
    exit 0
}

Write-Host "Targets ($($targets.Count)): $($targets -join ', ')" -ForegroundColor Cyan
Write-Host ""

# Confirm before proceeding
$confirm = Read-Host "Close these processes? (Y/n)"
if ($confirm -eq 'n') {
    Write-Host "Aborted." -ForegroundColor Yellow
    exit 0
}

# Snapshot all running processes ONCE
$allProcs = Get-Process
$closed = 0
$skipped = 0

foreach ($target in $targets) {
    # Safety: skip system-critical processes even if listed
    if ($NeverKill -contains $target) {
        Write-Host "  SKIP: $target (system-critical)" -ForegroundColor DarkYellow
        $skipped++
        continue
    }

    $matches = $allProcs | Where-Object { $_.ProcessName -eq $target }

    if (-not $matches) {
        Write-Host "  NONE: $target (not running)" -ForegroundColor DarkGray
        continue
    }

    foreach ($proc in $matches) {
        Close-ProcessGracefully -Process $proc -Name $target
        $closed++
    }
}

Write-Host "`n========================================" -ForegroundColor Magenta
Write-Host "  Done. Closed: $closed | Skipped: $skipped" -ForegroundColor Green
Write-Host "  Good luck on the exam!" -ForegroundColor Cyan
Write-Host "========================================`n" -ForegroundColor Magenta
