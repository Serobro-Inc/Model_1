# Live log of Sero Coach on the glasses.  usage: scripts\logcat_sero.ps1 [-InputOnly] [-Thermal] [-Serial XYZ]
param([switch]$InputOnly, [switch]$Thermal, [string]$Serial = "")
$Pkg = "com.serobro.coach"
$Adb = (Get-Command adb -ErrorAction SilentlyContinue).Source
if (-not $Adb) { $Adb = "C:\Temp\serocoach_deps\android-sdk\platform-tools\adb.exe" }
$s = @(); if ($Serial) { $s = @("-s", $Serial) }
if ($InputOnly) { & $Adb @s logcat -v time -s SeroInput:I; exit }
if ($Thermal) {
  while ($true) {
    Write-Host "--- $(Get-Date -Format T)"
    & $Adb @s shell dumpsys thermalservice | Select-String -Pattern "Thermal Status|mValue|Temperature\{" | Select-Object -First 12
    & $Adb @s shell dumpsys battery | Select-String -Pattern "level|temperature|status|powered"
    Start-Sleep -Seconds 10
  }
}
$appPid = (& $Adb @s shell pidof $Pkg).Trim()
if (-not $appPid) { Write-Host "$Pkg not running"; exit 1 }
& $Adb @s logcat -v time --pid=$appPid
