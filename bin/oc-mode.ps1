# OC Mode -- kill background noise, launch only what matters, benchmark, log
# Run as Administrator for full process/service control
# Usage:  .\oc-mode.ps1          (OC mode → Cinebench pipeline → log)
#         .\oc-mode.ps1 -Restore (undo)

param([switch]$Restore)

# === PATHS (edit these to match your installs) ===
$HWInfo    = "C:\Program Files\HWiNFO64\HWiNFO64.exe"
$FanCtrl   = "C:\Program Files (x86)\FanControl\FanControl.exe"
$Cinebench = "C:\Program Files\WindowsApps\MAXONComputerGmbH.Cinebench_2026.1.0.0_x64__rsne5bsk8s7tj\Cinebench.exe"

# === LOG PATHS (written to script directory) ===
$ScriptDir = $PSScriptRoot
$MdLog     = Join-Path $ScriptDir "PBO_Tuning_Log.md"
$CsvLog    = Join-Path $ScriptDir "PBO_Tuning_Log.csv"

# === KEEP ALIVE (process names to NEVER kill) ===
$KeepAlive = @(
    "Idle", "System", "csrss", "wininit", "winlogon", "lsass",
    "smss", "services", "svchost", "spoolsv", "dwm",
    "RuntimeBroker", "ctfmon", "sihost", "audiodg",
    "TextInputHost", "fontdrvhost", "WmiPrvSE", "WUDFHost",
    "Secure System", "Registry", "MemCompression",
    "powershell", "pwsh",              # keep our shell alive
    "FanControl", "HWiNFO64"           # OC tools, launched elsewhere
)

# === NOISE TO KILL ===
$KillNames = @(
    # Browsers
    "chrome", "msedge", "msedgewebview2", "firefox", "brave", "opera",
    # Chat / Comms
    "discord", "slack", "ms-teams", "teams", "WhatsApp", "Telegram", "Signal",
    # Game launchers
    "steam", "SteamService", "Ubisoft", "Origin", "EpicGamesLauncher",
    # Cloud / Sync
    "OneDrive", "Dropbox", "googledrivesync",
    # Creative / Adobe
    "AdobeIPCBroker", "Creative Cloud", "CCXProcess", "Adobe Desktop Service",
    # RGB / peripheral bloat
    "iCue", "Corsair", "LGHUB", "GHelper", "Razer Synapse", "LogiOptions",
    # System Tools
    "ProcessLasso", "ProcessGovernor",
    "Flow.Launcher", "RTSS",
    "zebar", "glazewm",
    "explorer", "Everything",
    # Media
    "spotify", "wallpaper64", "wallpaper32",
    # Docker
    "Docker Desktop", "com.docker.backend", "vmmem",
    # Audio
    "voicemeeter", "voicemeeterpro", "voicemeeter8", "voicemeeterclient",
    "MuseHub",
    # Networking / VPN
    "tailscaled",
    # AMD
    "RadeonSoftware", "AMDRSServ",
    # Misc
    "java", "javaw", "M365Copilot", "Widgets", "SearchHost",
    "WindowsTerminal", "iwec", "opencode"
)

# === SERVICES TO STOP ===
$SvcStopList = @(
    "WSearch", "SysMain", "DiagTrack", "BITS",
    "wuauserv", "MapsBroker", "XblAuthManager", "XboxNetApiSvc",
    "Tailscale"
)

# === WILDCARD KILL (matches partial names -- use with care) ===
$KillWildcards = @(
    "*edge*",       # any stray Edge processes
    "*webview*"     # any stray WebView processes
)

# ===================================================================
# FUNCTIONS
# ===================================================================

function Kill-Noise {
    Write-Host "`n=== KILLING PROCESSES ===" -ForegroundColor Cyan

    # Snapshot all running processes ONCE
    $allProcs = Get-Process
    $killed = 0; $skipped = 0
    $killedNames = [System.Collections.Generic.HashSet[string]]::new()

    # Exact-name kills
    foreach ($target in $KillNames) {
        try {
            $match = $allProcs | Where-Object { $_.ProcessName -eq $target }
            if ($match) {
                # Skip if it's a keep-alive process
                $skip = $false
                foreach ($keep in $KeepAlive) {
                    if ($target -eq $keep) { $skip = $true; break }
                }
                if ($skip) { continue }

                $match | Stop-Process -Force -ErrorAction Stop
                $null = $killedNames.Add($target)
                Write-Host "  KILLED: $target" -ForegroundColor Red
                $killed++
            }
        } catch {
            Write-Host "  FAILED: $target -- $_" -ForegroundColor DarkRed
        }
    }

    # Wildcard kills (catch stragglers not caught by exact-name)
    foreach ($pattern in $KillWildcards) {
        try {
            $matches = $allProcs | Where-Object {
                $_.ProcessName -like $pattern -and -not $killedNames.Contains($_.ProcessName)
            }
            foreach ($m in $matches) {
                # Save name now — dead process objects can lose ProcessName after Stop-Process
                $name = $m.ProcessName
                foreach ($keep in $KeepAlive) {
                    if ($name -eq $keep) { $name = $null; break }
                }
                if (-not $name) { continue }
                Stop-Process -InputObject $m -Force -ErrorAction Stop
                Write-Host "  KILLED: $name (wildcard)" -ForegroundColor Red
                $killed++
            }
        } catch {
            # wildcard misses are expected, don't spam
        }
    }

    Write-Host "  Done. Killed: $killed | Skipped/not found: $($KillNames.Count + $KillWildcards.Count - $killed)" -ForegroundColor Green
}

function Stop-Services {
    Write-Host "`n=== STOPPING SERVICES ===" -ForegroundColor Cyan
    foreach ($svc in $SvcStopList) {
        try {
            $s = Get-Service -Name $svc -ErrorAction Stop
            if ($s.Status -eq 'Running') {
                Stop-Service -Name $svc -Force -ErrorAction Stop
                Set-Service -Name $svc -StartupType Manual -ErrorAction Stop
                Write-Host "  STOPPED: $svc" -ForegroundColor Red
            } else {
                Write-Host "  Already stopped: $svc" -ForegroundColor DarkGray
            }
        } catch {
            Write-Host "  SKIP: $svc (not found or access denied)" -ForegroundColor Yellow
        }
    }
}

function Start-Services {
    Write-Host "`n=== RESTORING SERVICES ===" -ForegroundColor Cyan
    foreach ($svc in $SvcStopList) {
        try {
            Set-Service -Name $svc -StartupType Automatic -ErrorAction Stop
            Start-Service -Name $svc -ErrorAction Stop
            Write-Host "  RESTORED: $svc" -ForegroundColor Green
        } catch {
            Write-Host "  SKIP: $svc -- $_" -ForegroundColor Yellow
        }
    }
}

function Launch-Tools {
    Write-Host "`n=== LAUNCHING OC TOOLS ===" -ForegroundColor Cyan
    if (Test-Path $HWInfo)  {
        Start-Process $HWInfo
        Write-Host "  HWInfo64" -ForegroundColor Green
    } else {
        Write-Host "  HWInfo64 NOT FOUND: $HWInfo" -ForegroundColor Red
    }
    if (Test-Path $FanCtrl) {
        Start-Process $FanCtrl
        Write-Host "  FanControl" -ForegroundColor Green
    } else {
        Write-Host "  FanControl NOT FOUND: $FanCtrl" -ForegroundColor Red
    }
}

# -------------------------------------------------------------------
# HWINFO64 SENSOR SNAPSHOT (shared memory — requires HWInfo running
# with "Shared Memory Support" enabled under Settings → HWiNFO Gadget)
# -------------------------------------------------------------------

function Read-HWInfoSensors {
<#
.SYNOPSIS
    Reads current HWInfo64 sensor values from the Windows shared memory
    mapping and saves a full CSV snapshot. Requires HWInfo64 to be
    running with Shared Memory Support enabled.

.DESCRIPTION
    Uses embedded C# P/Invoke to open the Global\HWiNFO_SENS_SM2 shared
    memory segment, parse the sensor reading struct, and extract CPU
    temperature (max), VRM temperature, CPU Package Power, and memory
    clock data. A full snapshot CSV is saved to HWInfo_Snapshots/.

.OUTPUTS
    PSCustomObject with: CPU_Temp, VRM_Temp, VRM_Flag, CPU_Power, Memory_Clock_MHz,
    SensorCount. Returns $null if shared memory is unavailable.
#>

    # --- Ensure C# P/Invoke class is compiled (once per session) ---
    if (-not ('HWiNFO_SM' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class HWiNFO_SM {
    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern IntPtr OpenFileMapping(
        uint dwDesiredAccess, bool bInheritHandle, string lpName);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern IntPtr MapViewOfFile(
        IntPtr hFileMappingObject, uint dwDesiredAccess,
        uint dwFileOffsetHigh, uint dwFileOffsetLow, uint dwNumberOfBytesToMap);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool UnmapViewOfFile(IntPtr lpBaseAddress);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool CloseHandle(IntPtr hObject);

    public const uint FILE_MAP_READ = 0x0004;
}
'@ -ErrorAction Stop
    }

    # --- Open shared memory ---
    $hMap = [HWiNFO_SM]::OpenFileMapping(
        [HWiNFO_SM]::FILE_MAP_READ, $false, "Global\HWiNFO_SENS_SM2")

    if ($hMap -eq [IntPtr]::Zero) {
        Write-Host "`n  HWInfo shared memory NOT available." -ForegroundColor Yellow
        Write-Host "  Ensure HWInfo64 is running with: Settings -> HWiNFO Gadget -> Shared Memory Support" -ForegroundColor DarkGray
        return $null
    }

    try {
        # Try mapping shared memory — some systems reject MaxValue, fall back to 64MB
        $pView = [HWiNFO_SM]::MapViewOfFile(
            $hMap, [HWiNFO_SM]::FILE_MAP_READ, 0, 0, [UInt32]::MaxValue)
        if ($pView -eq [IntPtr]::Zero) {
            $pView = [HWiNFO_SM]::MapViewOfFile(
                $hMap, [HWiNFO_SM]::FILE_MAP_READ, 0, 0, 67108864)
        }

        if ($pView -eq [IntPtr]::Zero) {
            Write-Host "  HWInfo: MapViewOfFile failed." -ForegroundColor Yellow
            return $null
        }

        try {
            # --- Parse header ---
            $hdr = New-Object byte[] 0x30
            [System.Runtime.InteropServices.Marshal]::Copy($pView, $hdr, 0, $hdr.Length)

            $readingOff  = [BitConverter]::ToUInt32($hdr, 0x20)
            $readingSize = [BitConverter]::ToUInt32($hdr, 0x24)
            $readingCnt  = [BitConverter]::ToUInt32($hdr, 0x28)

            if ($readingCnt -eq 0) {
                Write-Host "  HWInfo: no sensor readings available." -ForegroundColor Yellow
                return $null
            }

            # --- Iterate readings ---
            $readings  = @()
            $cpuTemp   = $null
            $vrmTemp   = $null
            $vrmFlag   = $null
            $cpuPower  = $null
            $memClock  = $null

            for ($i = 0; $i -lt $readingCnt; $i++) {
                $offset = [int]($readingOff + $i * $readingSize)
                $rBytes = New-Object byte[] $readingSize
                [System.Runtime.InteropServices.Marshal]::Copy(
                    [IntPtr]::Add($pView, $offset), $rBytes, 0, $rBytes.Length)

                $label  = [System.Text.Encoding]::UTF8.GetString($rBytes, 0x0C, 128).TrimEnd("`0")
                $unit   = [System.Text.Encoding]::UTF8.GetString($rBytes, 0x10C, 16).TrimEnd("`0")
                $val    = [BitConverter]::ToDouble($rBytes, 0x11C)
                $valMin = [BitConverter]::ToDouble($rBytes, 0x124)
                $valMax = [BitConverter]::ToDouble($rBytes, 0x12C)
                $valAvg = [BitConverter]::ToDouble($rBytes, 0x134)
                $sIdx   = [BitConverter]::ToUInt32($rBytes, 0x04)

                # Sanity-check first readable label for struct alignment
                if ($i -eq 0) {
                    if ($label -match '^[\x20-\x7E]{2,}') {
                        # label looks valid — struct offsets likely correct
                    } else {
                        Write-Host "  HWInfo: first sensor label appears garbled ('$label')" -ForegroundColor Yellow
                        Write-Host "  The shared-memory struct layout may have changed." -ForegroundColor DarkGray
                        Write-Host "  Sensor data may be corrupted; continuing anyway." -ForegroundColor DarkGray
                    }
                }

                if ([string]::IsNullOrWhiteSpace($label)) { continue }

                $readings += [PSCustomObject]@{
                    SensorIndex = $sIdx
                    Label       = $label
                    Value       = [Math]::Round($val, 2)
                    Unit        = $unit
                    Min         = [Math]::Round($valMin, 2)
                    Max         = [Math]::Round($valMax, 2)
                    Avg         = [Math]::Round($valAvg, 2)
                }

                # --- Extract key sensors ---
                # CPU temperature: match "CPU" + (Tctl|Tdie|Package) but NOT "Power"
                if (-not $cpuTemp -and $label -match 'CPU.*(Tctl|Tdie|Package)(?!.*Power)') {
                    $cpuTemp = [Math]::Round($valMax, 1)
                }

                # VRM temperature (analog sensor)
                if (-not $vrmTemp -and $label -match 'VRM.*(?:Temp|Temperature)|VR\s*VCC.*(?:Temp|Temperature)') {
                    $vrmTemp = [Math]::Round($valMax, 1)
                }

                # VRM thermal flag (digital yes/no — boards without analog VRM temp)
                if (-not $vrmFlag -and $label -match 'VRM\s*(?:HOT|Thermal|Alert|Warning)|(?:Thermal Throttling|PROCHOT).*VR') {
                    $vrmFlag = if ($valMax -gt 0) { "YES" } else { "no" }
                }

                # CPU Package Power
                if (-not $cpuPower -and $label -match 'CPU Package Power') {
                    $cpuPower = [Math]::Round($valMax, 1)
                }

                # Memory clock (DRAM frequency in MHz)
                # Note: DRAM timings (CAS, tRCD, tRP, tRAS) are static DIMM
                # configuration data, not exposed via HWInfo sensor API.
                if (-not $memClock -and $label -match 'Memory Clock') {
                    $memClock = [Math]::Round($val, 0)
                }
            }

            # --- Save full CSV snapshot ---
            $snapDir = Join-Path $ScriptDir "HWInfo_Snapshots"
            if (-not (Test-Path $snapDir)) {
                New-Item -ItemType Directory -Path $snapDir -Force | Out-Null
            }
            $ts = Get-Date -Format "yyyyMMdd_HHmmss"
            $snapFile = Join-Path $snapDir "hwinfo_$ts.csv"
            $readings | Export-Csv -Path $snapFile -NoTypeInformation -Encoding UTF8

            Write-Host "`n  HWInfo snapshot: $($readings.Count) sensors -> $snapFile" -ForegroundColor Green
            if ($cpuTemp)  { Write-Host "    CPU Temp (max): $cpuTemp $([char]0x00B0)C"  -ForegroundColor DarkGray }
            if ($vrmTemp)  { Write-Host "    VRM Temp (max): $vrmTemp $([char]0x00B0)C"  -ForegroundColor DarkGray }
            if ($vrmFlag)  {
                $color = if ($vrmFlag -eq 'YES') { 'Red' } else { 'DarkGray' }
                Write-Host "    VRM Thermal Flag: $vrmFlag" -ForegroundColor $color
            }
            if ($cpuPower) { Write-Host "    CPU Power (max): $cpuPower W"  -ForegroundColor DarkGray }
            if ($memClock) { Write-Host "    Memory Clock:    $memClock MHz" -ForegroundColor DarkGray }

            return [PSCustomObject]@{
                CPU_Temp         = if ($cpuTemp)  { [string]$cpuTemp  } else { $null }
                VRM_Temp         = if ($vrmTemp)  { [string]$vrmTemp  } else { $null }
                VRM_Flag         = if ($vrmFlag)  { $vrmFlag          } else { $null }
                CPU_Power        = if ($cpuPower) { [string]$cpuPower } else { $null }
                Memory_Clock_MHz = if ($memClock) { [string]$memClock } else { $null }
                SensorCount      = $readings.Count
                SnapshotFile     = $snapFile
            }

        } finally {
            [HWiNFO_SM]::UnmapViewOfFile($pView) | Out-Null
        }
    } catch {
        Write-Host "  HWInfo read error: $_" -ForegroundColor Red
        return $null
    } finally {
        [HWiNFO_SM]::CloseHandle($hMap) | Out-Null
    }
}

# -------------------------------------------------------------------
# CINEBENCH PIPELINE (new -- replaces old Launch-Cinebench)
# -------------------------------------------------------------------

function Invoke-CinebenchBenchmark {
<#
.SYNOPSIS
    Launches Cinebench multi-core benchmark via CLI, polls stdout for
    the final score, and returns it as an integer string.

.DESCRIPTION
    Runs Cinebench.exe with g_CinebenchCpuXTest=true to auto-trigger
    the multi-core CPU test. Stdout is redirected to a temp file and
    polled every 5 seconds for a line prefixed with "CB". The integer
    following "CB" is extracted as the score. Cinebench is killed
    after the score is captured or after a 15-minute timeout.

.OUTPUTS
    String. The parsed CB score, or $null if not found.
#>
    Write-Host "`n=== CINEBENCH MULTI-CORE BENCHMARK ===" -ForegroundColor Cyan

    # Resolve Cinebench path (try configured path, then auto-detect)
    if (-not (Test-Path $Cinebench)) {
        Write-Host "  Configured path not found. Searching via Appx..." -ForegroundColor Yellow
        $pkg = Get-AppxPackage *Cinebench* -ErrorAction SilentlyContinue
        if ($pkg -and $pkg.InstallLocation) {
            $candidate = Join-Path $pkg.InstallLocation "Cinebench.exe"
            if (Test-Path $candidate) {
                $script:Cinebench = $candidate
                Write-Host "  Found: $Cinebench" -ForegroundColor Green
            }
        }
    }

    if (-not (Test-Path $Cinebench)) {
        Write-Host "  Cinebench NOT FOUND. Skipping benchmark." -ForegroundColor Red
        Write-Host "  Try: Get-AppxPackage *Cinebench* | Select InstallLocation" -ForegroundColor Yellow
        return $null
    }

    Write-Host "  Executable: $Cinebench" -ForegroundColor DarkGray

    $tempFile = Join-Path $env:TEMP "cinebench_stdout_$(Get-Random).txt"
    Remove-Item $tempFile -Force -ErrorAction SilentlyContinue

    Write-Host "  Launching with g_CinebenchCpuXTest=true ..." -ForegroundColor Yellow
    Write-Host "  (benchmark auto-starts; script polls for score)" -ForegroundColor DarkGray

    try {
        $proc = Start-Process -FilePath $Cinebench `
            -ArgumentList "g_CinebenchCpuXTest=true" `
            -PassThru `
            -RedirectStandardOutput $tempFile `
            -ErrorAction Stop

        $score   = $null
        $timeout = 900   # 15 minutes
        $elapsed = 0
        $tick    = 5     # poll interval (seconds)
        $lastReport = 0

        while ($elapsed -lt $timeout) {
            Start-Sleep -Seconds $tick
            $elapsed += $tick

            # Progress heartbeat every 30s so user knows we're alive
            if ($elapsed - $lastReport -ge 30) {
                Write-Host "  Polling... ($([Math]::Floor($elapsed/60))m elapsed)" -ForegroundColor DarkGray
                $lastReport = $elapsed
            }

            if (Test-Path $tempFile) {
                $content = Get-Content $tempFile -Raw -ErrorAction SilentlyContinue
                # Cinebench score line is prefixed with "CB" followed by the score
                # Format: "CB 5956" or "CB  5,956" (commas in locale-formatted output)
                if ($content -match '(?m)^CB\s*(\d[\d,]*)') {
                    $score = $matches[1] -replace ',', ''
                    # Validate: real Cinebench scores are > 100, not version strings
                    if ([int]$score -gt 100) {
                        Write-Host "`n  >>> Score detected: $score <<<" -ForegroundColor Green
                        break
                    }
                }
            }

            # Early bailout: if bench is clearly done (3+ min) and no score, offer manual entry
            if ($elapsed -ge 180 -and -not $score -and (Test-Path $tempFile)) {
                $trailer = Get-Content $tempFile -Tail 10 -ErrorAction SilentlyContinue
                if ($trailer -join "`n" -match 'rendering.*finished|benchmark.*complete|CB|pts') {
                    Write-Host "`n  Benchmark appears done but score not auto-detected." -ForegroundColor Yellow
                    $manual = Read-Host "  Type score manually (or Enter to keep polling)"
                    if ($manual) { $score = $manual.Trim(); break }
                }
            }

            if ($proc.HasExited) {
                # If Cinebench exited in under 30s, it probably crashed or didn't start
                if ($elapsed -lt 30 -and -not $score) {
                    Write-Host "`n  Cinebench exited immediately (no benchmark run)." -ForegroundColor Red
                    if (Test-Path $tempFile) {
                        Write-Host "  STDOUT dump:" -ForegroundColor DarkGray
                        Get-Content $tempFile | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
                    }
                    $manual = Read-Host "  Type score manually (or Enter to skip)"
                    if ($manual) { $score = $manual.Trim() }
                    break
                }
                Write-Host "  Cinebench process exited." -ForegroundColor DarkGray
                # Read one last time in case output was buffered
                if (Test-Path $tempFile) {
                    $content = Get-Content $tempFile -Raw -ErrorAction SilentlyContinue
                    if ($content -match '(?m)^CB\s*(\d[\d,]*)') {
                        $score = $matches[1] -replace ',', ''
                        if ([int]$score -gt 100) {
                            Write-Host "  >>> Score detected (post-exit): $score <<<" -ForegroundColor Green
                        }
                    }
                }
                break
            }
        }

        if (-not $score -and $elapsed -ge $timeout) {
            Write-Host "  TIMEOUT: No score detected after $timeout seconds." -ForegroundColor Red
        }

        # Kill Cinebench if still running
        if (-not $proc.HasExited) {
            $proc.Kill()
            Write-Host "  Cinebench terminated." -ForegroundColor DarkGray
        }

    } catch {
        Write-Host "  ERROR launching Cinebench: $_" -ForegroundColor Red
    } finally {
        Remove-Item $tempFile -Force -ErrorAction SilentlyContinue
    }

    return $score
}

function Prompt-TuningParams {
<#
.SYNOPSIS
    Prompts the user for manual PBO tuning parameters via Read-Host.

.OUTPUTS
    PSCustomObject with: CurveOptimizer, PPT, TDC, EDC, PeakTemp
#>
    Write-Host "`n=== PBO TUNING PARAMETERS ===" -ForegroundColor Cyan
    Write-Host "  (press Enter to skip any field)" -ForegroundColor DarkGray

    $co     = Read-Host "  Curve Optimizer Offset (e.g. -15, Per-Core: -10/-15/-20)"
    $scalar = Read-Host "  Scalar (e.g. 1x, 2x, 5x, 10x)"
    $ppt    = Read-Host "  PPT limit (W)"
    $tdc    = Read-Host "  TDC limit (A)"
    $edc    = Read-Host "  EDC limit (A)"
    $temp   = Read-Host "  Peak CPU Temp ($([char]0x00B0)C)"

    return [PSCustomObject]@{
        CurveOptimizer = if ($co)     { $co.Trim() }     else { "-" }
        Scalar         = if ($scalar) { $scalar.Trim() } else { "-" }
        PPT             = if ($ppt)    { $ppt.Trim() }    else { "-" }
        TDC             = if ($tdc)    { $tdc.Trim() }    else { "-" }
        EDC             = if ($edc)    { $edc.Trim() }    else { "-" }
        PeakTemp        = if ($temp)   { $temp.Trim() }   else { "-" }
    }
}

function Write-TuningLog {
<#
.SYNOPSIS
    Appends a single row to both PBO_Tuning_Log.md (Markdown table)
    and PBO_Tuning_Log.csv in the script directory. Writes headers
    automatically on first write.
#>
    param(
        [Parameter(Mandatory)]
        [string]$Score,

        [Parameter(Mandatory)]
        [PSCustomObject]$Params,

        [string]$HWiNFO_CPU_Temp,
        [string]$HWiNFO_VRM_Temp
    )

    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $co  = $Params.CurveOptimizer
    $sc  = $Params.Scalar
    $ppt = $Params.PPT
    $tdc = $Params.TDC
    $edc = $Params.EDC
    $tmp = $Params.PeakTemp
    $hct = if ($HWiNFO_CPU_Temp) { $HWiNFO_CPU_Temp } else { "-" }
    $hvt = if ($HWiNFO_VRM_Temp) { $HWiNFO_VRM_Temp } else { "-" }

    # --- Markdown log ---
    $mdHeader = @"
# PBO Tuning Log

| Timestamp | Score | Curve Optimizer | Scalar | PPT (W) | TDC (A) | EDC (A) | Peak Temp ($([char]0x00B0)C) | HWiNFO CPU Temp ($([char]0x00B0)C) | HWiNFO VRM Temp ($([char]0x00B0)C) |
|-----------|-------|-----------------|--------|---------|---------|---------|-----------------|----------------------|----------------------|
"@
    if (-not (Test-Path $MdLog)) {
        $mdHeader | Out-File $MdLog -Encoding UTF8
    } else {
        # Check if existing log has the current schema (v2 with HWInfo columns)
        $existingThird = Get-Content $MdLog -TotalCount 3 | Select-Object -Last 1
        if ($existingThird -notmatch 'HWiNFO CPU Temp') {
            Write-Host "  WARNING: $MdLog has old-format header (missing HWInfo columns)." -ForegroundColor Red
            Write-Host "  Delete or rename it for correct column alignment. Data still appended." -ForegroundColor Yellow
        }
    }
    "| $timestamp | $Score | $co | $sc | $ppt | $tdc | $edc | $tmp | $hct | $hvt |" | Out-File $MdLog -Append -Encoding UTF8

    # --- CSV log ---
    $csvHeader = "Timestamp,Score,CurveOptimizer,Scalar,PPT,TDC,EDC,PeakTemp,HWiNFO_CPU_Temp,HWiNFO_VRM_Temp"
    if (-not (Test-Path $CsvLog)) {
        $csvHeader | Out-File $CsvLog -Encoding UTF8
    } else {
        $existingFirst = Get-Content $CsvLog -TotalCount 1
        if ($existingFirst -notmatch 'HWiNFO_CPU_Temp') {
            Write-Host "  WARNING: $CsvLog has old-format header (missing HWInfo columns)." -ForegroundColor Red
            Write-Host "  Delete or rename it for correct CSV parsing. Data still appended." -ForegroundColor Yellow
        }
    }
    "`"$timestamp`",`"$Score`",`"$co`",`"$sc`",`"$ppt`",`"$tdc`",`"$edc`",`"$tmp`",`"$hct`",`"$hvt`"" | Out-File $CsvLog -Append -Encoding UTF8

    Write-Host "`n  Logged to:" -ForegroundColor Green
    Write-Host "    $MdLog" -ForegroundColor DarkGray
    Write-Host "    $CsvLog" -ForegroundColor DarkGray
}

function Restore-Normal {
    Write-Host "`n=== RESTORING NORMAL MODE ===" -ForegroundColor Yellow
    Start-Services
    Start-Process explorer
    Write-Host "Done. Reboot recommended for full cleanup." -ForegroundColor Green
}

# ===================================================================
# MAIN
# ===================================================================

# Admin check — auto-elevate if not running as administrator
if (-NOT ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")) {
    $myPath = $PSCommandPath
    $myArgs = if ($Restore) { "-Restore" } else { "" }
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$myPath`" $myArgs"
    exit 0
}

if ($Restore) {
    Restore-Normal
    Read-Host "`nPress Enter to exit"
    exit 0
}

Write-Host "`n========================================" -ForegroundColor Magenta
Write-Host "            OC MODE" -ForegroundColor Magenta
Write-Host "========================================" -ForegroundColor Magenta

# --- Kill window managers immediately to release workspace focus ---
Get-Process "glazewm","zebar" -ErrorAction SilentlyContinue | Stop-Process -Force
Write-Host "  Window managers released." -ForegroundColor DarkGray

# --- 3-minute grace period before cleansing ---
$delaySeconds = 180
Write-Host "`n  Grace period: $($delaySeconds / 60) minutes before killing processes..." -ForegroundColor Cyan
for ($i = $delaySeconds; $i -gt 0; $i -= 10) {
    $min = [Math]::Floor($i / 60)
    $sec = $i % 60
    Write-Host "  $($min)m $($sec)s remaining..." -ForegroundColor DarkGray
    Start-Sleep -Seconds 10
}
Write-Host "  Starting cleanup now.`n" -ForegroundColor Yellow

# --- Phase 1: Cleanse (services first so Tailscale stops before tailscaled kill) ---
Stop-Services
Kill-Noise

# --- Steal focus back to this window ---
& {
    $sig = '[DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow();' +
           '[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);'
    Add-Type -Name Fg -Namespace Win -MemberDefinition $sig -ErrorAction SilentlyContinue
    $hwnd = [Win.Fg]::GetConsoleWindow()
    if ($hwnd -ne [IntPtr]::Zero) { [Win.Fg]::SetForegroundWindow($hwnd) | Out-Null }
}

# --- Phase 2: Launch monitoring tools ---
Launch-Tools

# --- Phase 3: Cinebench benchmark ---
$score = Invoke-CinebenchBenchmark

if (-not $score) {
    Write-Host "`n  WARNING: No score captured." -ForegroundColor Yellow
    $manualScore = Read-Host "  Type score manually (or Enter to skip)"
    if ($manualScore) { $score = $manualScore.Trim() }
}

# --- Phase 4: HWInfo sensor snapshot ---
$sensorData = Read-HWInfoSensors

# --- Phase 5: Collect PBO parameters ---
if ($score) {
    $params = Prompt-TuningParams
    $hct = if ($sensorData -and $sensorData.CPU_Temp) { $sensorData.CPU_Temp } else { $null }
    $hvt = if ($sensorData -and $sensorData.VRM_Temp) { $sensorData.VRM_Temp } else { $null }
    Write-TuningLog -Score $score -Params $params -HWiNFO_CPU_Temp $hct -HWiNFO_VRM_Temp $hvt
} else {
    Write-Host "`n  Skipping log -- no score available." -ForegroundColor Yellow
}

Write-Host "`n========================================" -ForegroundColor Magenta
Write-Host "  OC Mode Complete" -ForegroundColor Green
Write-Host "  To restore: .\oc-mode.ps1 -Restore" -ForegroundColor Yellow
Write-Host "  (Reboot also undoes service changes)" -ForegroundColor DarkGray
Write-Host "========================================`n" -ForegroundColor Magenta

Read-Host "Press Enter to close this window"
