# frozen_check.ps1 — drop-in Windows "is it frozen?" diagnostic.
# Run: powershell -NoProfile -ExecutionPolicy Bypass -File frozen_check.ps1
# Sections: non-responding processes, game/editor/llama processes, top CPU, GPU.

$ErrorActionPreference = 'SilentlyContinue'

"=== NON-RESPONDING PROCESSES ==="
$nr = Get-Process | Where-Object { -not $_.Responding }
if ($nr) {
    $nr | Select-Object Name, Id, CPU, @{n='WS_MB';e={[math]::Round($_.WorkingSet64/1MB)}} | Format-Table -AutoSize
} else {
    "none"
}

"=== GAME / EDITOR / LLAMA PROCESSES ==="
Get-Process | Where-Object { $_.Name -match 'godot|Godot|llama|blender|unreal|Unity|painter|GIMP' } |
    Select-Object Name, Id, CPU, @{n='WS_MB';e={[math]::Round($_.WorkingSet64/1MB)}}, Responding | Format-Table -AutoSize

"=== TOP CPU PROCESSES ==="
Get-Process | Sort-Object CPU -Descending | Select-Object -First 12 Name, Id, CPU, @{n='WS_MB';e={[math]::Round($_.WorkingSet64/1MB)}}, Responding | Format-Table -AutoSize

"=== GPU UTILIZATION (active engines only) ==="
$c = Get-Counter '\GPU Engine(*)\Utilization Percentage' -SampleInterval 1 -MaxSamples 2
$c.CounterSamples | Where-Object { $_.CookedValue -gt 1 } |
    Select-Object @{n='Instance';e={$_.InstanceName}}, CookedValue | Format-Table -AutoSize

"=== GPU MEMORY ==="
$m = Get-Counter '\GPU Adapter Memory(*)\Dedicated Usage' -SampleInterval 1 -MaxSamples 1
$m.CounterSamples | Select-Object @{n='Instance';e={$_.InstanceName}}, @{n='Used_GB';e={[math]::Round($_.CookedValue/1GB,2)}} | Format-Table -AutoSize
