# enable-ics.ps1 — enable Windows Internet Connection Sharing via HNetCfg COM
# PowerShell HNetCfg.HNetShare COM API — no GUI needed.
#
# Usage (must run ELEVATED — see SKILL.md for the UAC launch pattern):
#   powershell -NoProfile -ExecutionPolicy Bypass -File enable-ics.ps1
#     -PublicName 'Ethernet' -PrivateName 'Ethernet 2' -Log C:\Users\me\enable-ics.log
#
# Semantics: EnableSharing(0) marks the connection as the PUBLIC (internet) side;
# EnableSharing(1) makes the connection the PRIVATE side — Windows then sets it to
# 192.168.137.1/24, starts the ICS DHCP allocator (192.168.137.2-254), NAT, and DNS.
# Sharing must be DISABLED on both connections first or EnableSharing throws.
param(
    [string]$PublicName  = 'Ethernet',
    [string]$PrivateName = 'Ethernet 2',
    [string]$Log         = "$env:TEMP\enable-ics.log"
)
$ErrorActionPreference = 'Continue'
function Log([string]$msg) { $msg | Out-File $Log -Append -Encoding utf8 }

"=== ICS enable $(Get-Date -Format s) ===" | Out-File $Log -Encoding utf8
try {
    $mgr = New-Object -ComObject HNetCfg.HNetShare
    $conns = $mgr.EnumEveryConnection
    $public = $null; $private = $null
    foreach ($c in $conns) {
        $p = $mgr.NetConnectionProps($c)
        Log ("found: " + $p.Name)
        if ($p.Name -eq $PublicName)  { $public = $c }
        if ($p.Name -eq $PrivateName) { $private = $c }
    }
    if (-not $public)  { Log "ERROR: public adapter '$PublicName' not found"; exit 1 }
    if (-not $private) { Log "ERROR: private adapter '$PrivateName' not found"; exit 1 }

    foreach ($c in @($public, $private)) {
        try { $mgr.INetSharingConfigurationForINetConnection($c).DisableSharing() | Out-Null; Log "disabled existing sharing" }
        catch { Log ("disable skipped: " + $_.Exception.Message) }
    }

    $mgr.INetSharingConfigurationForINetConnection($public).EnableSharing(0)  | Out-Null
    Log "public sharing enabled"
    $mgr.INetSharingConfigurationForINetConnection($private).EnableSharing(1) | Out-Null
    Log "private sharing enabled"

    Start-Sleep -Seconds 3
    Get-NetIPAddress -InterfaceAlias $PrivateName -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Format-Table InterfaceAlias,IPAddress,PrefixLength | Out-File $Log -Append -Encoding utf8
    Log ("SharedAccess service: " + (Get-Service SharedAccess).Status)
    Log "done"
} catch {
    Log ("FATAL: " + $_.Exception.ToString())
    exit 1
}
