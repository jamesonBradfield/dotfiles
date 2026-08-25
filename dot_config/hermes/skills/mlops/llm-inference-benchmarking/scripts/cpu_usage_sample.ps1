param([int]$Seconds = 30)
# Sample % Processor Time of a named process for N seconds.
# Semantics: 100 = one logical core fully busy; N*100 = all N logical cores busy.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File cpu_usage_sample.ps1 40
#        (run while the target process is doing work; adjust $name below)
$name = 'oxibonsai*'   # wildcard OK; e.g. 'llama-server*'
$samples = @()
$deadline = (Get-Date).AddSeconds($Seconds)
while ((Get-Date) -lt $deadline) {
  $c = Get-Counter ('\Process(' + $name + ')\% Processor Time') -ErrorAction SilentlyContinue
  if ($c) { $samples += [math]::Round($c.CounterSamples[0].CookedValue, 1) }
  Start-Sleep -Milliseconds 1500
}
if ($samples.Count -eq 0) { Write-Host "NO_SAMPLES - process never seen"; exit }
$max = ($samples | Measure-Object -Maximum).Maximum
$avg = ($samples | Measure-Object -Average).Average
Write-Host ("samples: " + $samples.Count)
Write-Host ("avg % Processor Time (all cores): " + [math]::Round($avg, 1))
Write-Host ("max % Processor Time: " + [math]::Round($max, 1))
Write-Host ("avg per-core % (divide by logical core count): " + [math]::Round($avg / [Environment]::ProcessorCount, 1))
