# populate-exam-processes.ps1
# Scan running user-facing processes and build a close-list for exam mode.
# Output: ~\.exam-close-list.txt (one process name per line)
# Usage: .\populate-exam-processes.ps1          (interactive picker)
#        .\populate-exam-processes.ps1 -All     (capture ALL user processes)

param([switch]$All)

# === OUTPUT FILE ===
$CloseListFile = "$env:USERPROFILE\.exam-close-list.txt"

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
# MAIN
# ===================================================================

Write-Host "`n========================================" -ForegroundColor Magenta
Write-Host "  EXAM MODE -- Process Configurator" -ForegroundColor Magenta
Write-Host "========================================`n" -ForegroundColor Magenta

# Snapshot all processes with window titles (user-facing apps)
$allProcs = Get-Process | Where-Object {
    ($_.MainWindowTitle -ne "") -and ($NeverKill -notcontains $_.ProcessName)
} | Sort-Object ProcessName

if ($allProcs.Count -eq 0) {
    Write-Host "No user-facing processes detected. Nothing to configure." -ForegroundColor Yellow
    exit 0
}

# Build display list
$procList = @()
$i = 1
foreach ($p in $allProcs) {
    $title = $p.MainWindowTitle
    if ($title.Length -gt 70) { $title = $title.Substring(0, 67) + "..." }
    $procList += [PSCustomObject]@{
        Num   = $i
        Name  = $p.ProcessName
        Title = $title
        Id    = $p.Id
    }
    $i++
}

# Display
Write-Host "Running user-facing processes:`n" -ForegroundColor Cyan
$procList | Format-Table -Property Num, Name, Title -AutoSize
Write-Host "Total: $($procList.Count) processes`n" -ForegroundColor DarkGray

if ($All) {
    Write-Host "[-All] flag set -- capturing ALL processes." -ForegroundColor Green
    $procList | ForEach-Object { $_.Name } | Sort-Object -Unique | Set-Content -Path $CloseListFile
    Write-Host "Saved $($procList.Count) process names to $CloseListFile" -ForegroundColor Green
    Write-Host "Edit this file to remove any you want to keep." -ForegroundColor Yellow
    exit 0
}

# Interactive selection
Write-Host "Select processes to close:" -ForegroundColor Yellow
Write-Host "  Comma-separated numbers:  1,3,5,7" -ForegroundColor DarkGray
Write-Host "  Range:                    1-5" -ForegroundColor DarkGray
Write-Host "  All:                      a or all" -ForegroundColor DarkGray
Write-Host "  Cancel:                   q or empty`n" -ForegroundColor DarkGray

$userInput = Read-Host "Selection"
if ([string]::IsNullOrWhiteSpace($userInput) -or $userInput -eq 'q') {
    Write-Host "Cancelled." -ForegroundColor Yellow
    exit 0
}

$selected = @()

if ($userInput -eq 'a' -or $userInput -eq 'all') {
    $selected = $procList
} else {
    $tokens = $userInput -split ',' | ForEach-Object { $_.Trim() }
    foreach ($token in $tokens) {
        if ($token -match '^(\d+)-(\d+)$') {
            $start = [int]$Matches[1]
            $end   = [int]$Matches[2]
            if ($start -lt 1) { $start = 1 }
            if ($end -gt $procList.Count) { $end = $procList.Count }
            for ($n = $start; $n -le $end; $n++) {
                $selected += $procList | Where-Object { $_.Num -eq $n }
            }
        } elseif ($token -match '^\d+$') {
            $n = [int]$token
            if ($n -ge 1 -and $n -le $procList.Count) {
                $selected += $procList | Where-Object { $_.Num -eq $n }
            }
        }
    }
}

if ($selected.Count -eq 0) {
    Write-Host "No valid selections. Cancelled." -ForegroundColor Yellow
    exit 0
}

# Show what was selected
Write-Host "`nSelected to close:" -ForegroundColor Green
$selected | ForEach-Object { Write-Host ("  [{0}] {1} -- {2}" -f $_.Num, $_.Name, $_.Title) -ForegroundColor White }

$confirm = Read-Host "`nSave this list? (y/N)"
if ($confirm -ne 'y') {
    Write-Host "Cancelled." -ForegroundColor Yellow
    exit 0
}

# Save unique process names
$selected | ForEach-Object { $_.Name } | Sort-Object -Unique | Set-Content -Path $CloseListFile
Write-Host "`nSaved $($selected.Count) process entries to $CloseListFile" -ForegroundColor Green
Write-Host "Run kill-exam-distractions.ps1 to close them." -ForegroundColor Cyan
Write-Host "Edit $CloseListFile to add/remove processes." -ForegroundColor DarkGray
