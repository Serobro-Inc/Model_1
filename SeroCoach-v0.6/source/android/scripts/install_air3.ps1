# Install Sero Coach on an INMO Air3 (or any Android device) over adb, grant permissions, launch.
# usage:  powershell -ExecutionPolicy Bypass -File scripts\install_air3.ps1 [-Apk path] [-Serial XYZ] [-Phone] [-NoLaunch] [-UseUsbHub]
#   -UseUsbHub: adb reverse tcp:8790 tcp:8790 + push hub URL http://127.0.0.1:8790 (Hub brain over USB, debug builds)
# Default APK: app\build\outputs\apk\air3\debug\app-air3-debug.apk  (build: gradle assembleAir3Debug)
param(
  [string]$Apk = "",
  [string]$Serial = "",
  [switch]$Phone,
  [switch]$NoLaunch,
  [switch]$UseUsbHub
)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$Pkg = "com.serobro.coach"
$Flavor = if ($Phone) { "phone" } else { "air3" }
if (-not $Apk) { $Apk = "app\build\outputs\apk\$Flavor\debug\app-$Flavor-debug.apk" }

$Adb = (Get-Command adb -ErrorAction SilentlyContinue).Source
if (-not $Adb) {
  foreach ($c in @("$env:ANDROID_HOME\platform-tools\adb.exe", "C:\Temp\serocoach_deps\android-sdk\platform-tools\adb.exe")) {
    if (Test-Path $c) { $Adb = $c; break }
  }
}
if (-not $Adb) { throw "adb not found (install platform-tools or set ANDROID_HOME)" }
function A { param([Parameter(ValueFromRemainingArguments = $true)][string[]]$a)
  if ($Serial) { & $Adb -s $Serial @a } else { & $Adb @a } }

if (-not (Test-Path $Apk)) { throw "APK not found: $Apk (build it first)" }

Write-Host "== devices"
& $Adb devices -l
$devs = (& $Adb devices) | Select-Object -Skip 1 | Where-Object { $_ -match "\tdevice$" }
if (-not $Serial -and @($devs).Count -ne 1) {
  throw "Need exactly one authorised device (found $(@($devs).Count)). Use -Serial. 'unauthorized' = accept the USB debugging prompt on the glasses."
}
$model = (A shell getprop ro.product.model).Trim()
$sdk = (A shell getprop ro.build.version.sdk).Trim()
$abi = (A shell getprop ro.product.cpu.abi).Trim()
Write-Host "== device: $model (API $sdk, $abi)"
if ($model -ne "IMA301") { Write-Host "   note: not an INMO Air3 (IMA301); installing anyway" }
if ($Flavor -eq "air3" -and $abi -ne "arm64-v8a") { throw "the air3 APK is arm64-v8a only; use -Phone for $abi" }

$mb = [math]::Round((Get-Item $Apk).Length / 1MB, 1)
Write-Host "== install $mb MB $Apk"
A install -r -g $Apk
if ($LASTEXITCODE -ne 0) { A install -r $Apk; if ($LASTEXITCODE -ne 0) { throw "install failed" } }

Write-Host "== permissions"
foreach ($p in @("RECORD_AUDIO", "CAMERA", "POST_NOTIFICATIONS", "BLUETOOTH_CONNECT", "BLUETOOTH_SCAN", "ACTIVITY_RECOGNITION", "BODY_SENSORS")) {
  A shell pm grant $Pkg "android.permission.$p" 2>$null
  if ($LASTEXITCODE -eq 0) { Write-Host "   granted $p" } else { Write-Host "   (skip $p)" }
}
A shell appops set $Pkg SYSTEM_ALERT_WINDOW allow
Write-Host "   appops SYSTEM_ALERT_WINDOW allow"
A shell appops set $Pkg SCHEDULE_EXACT_ALARM allow 2>$null
Write-Host "   appops SCHEDULE_EXACT_ALARM allow (reminders on time)"
A shell dumpsys deviceidle whitelist "+$Pkg" | Out-Null

if ($UseUsbHub) {
  Write-Host "== USB hub"
  A reverse tcp:8790 tcp:8790 | Out-Null
  A reverse tcp:80 tcp:80 | Out-Null   # live mentor stream signalling (Pixel Streaming on the PC)
  Write-Host "   adb reverse tcp:8790 tcp:8790 (glasses 127.0.0.1:8790 -> this PC; re-run after replugging)"
  A shell am start -W -n "$Pkg/.debug.ProvisionActivity" --es hub_url http://127.0.0.1:8790 --es brain hub | Out-Null
  if ($LASTEXITCODE -eq 0) { Write-Host "   hub URL http://127.0.0.1:8790, brain = hub (start the hub on this PC: python sim\server.py)" }
  else { Write-Host "   (provisioning needs a debug build; set the hub URL in Settings)" }
}

if (-not $NoLaunch) {
  Write-Host "== launch"
  A shell am start -n "$Pkg/.ui.MainActivity" | Out-Null
  Write-Host "   Setup UI opened. Open 'Sero HUD' from the launcher (or: adb shell am start -n $Pkg/.hud.GlassesHudActivity)."
}
if ($UseUsbHub) { Write-Host "done." }
else { Write-Host "done. Next: scripts\push_config.ps1 -Hub http://<pc-ip>:8790 -HubToken <token>   (or -UseUsbHub here, or -Key sk-... for Direct mode)" }
