try {
    Add-Type -AssemblyName System.Windows.Forms
    $screens = [System.Windows.Forms.Screen]::AllScreens
    if ($screens.Count -eq 0) { Write-Output "NO ACTIVE SCREENS" }
    foreach ($s in $screens) {
        Write-Output ("{0} | {1} | primary={2}" -f $s.DeviceName, $s.Bounds, $s.Primary)
    }
} catch {
    Write-Output ("ERROR: " + $_.Exception.Message)
}
