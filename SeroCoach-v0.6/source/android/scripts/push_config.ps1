# Write the hub URL / API settings into Sero Coach on the glasses (DEBUG builds only: ProvisionActivity).
# usage:
#   scripts\push_config.ps1 -Hub http://192.168.1.20:8790 -HubToken <token>   (python sim\server.py --lan prints both)
#   scripts\push_config.ps1 -Hub http://127.0.0.1:8790 -Usb                 (hub over USB: adb reverse tcp:8790 tcp:8790)
#   scripts\push_config.ps1 -Key sk-ant-... [-Base https://api.anthropic.com] [-Model claude-opus-5-5]
#   scripts\push_config.ps1 -PhoneUrl https://192.168.1.30:8791 -PhoneCode ABCD-EFGH-IJKL-MNOP   (shown in the Sero Phone Link app)
#   options: -Brain direct|hub -Air3 auto|on|off -Avatar lifelike|cartoon|canvas -Gaze auto|head|eye_tracker|mock|off -HubToken none (clear) -Onboarded -Serial XYZ
param(
  [string]$Hub = "", [string]$Key = "", [string]$Base = "", [string]$Model = "", [string]$Effort = "",
  [string]$Brain = "", [string]$Air3 = "", [string]$Avatar = "", [string]$Gaze = "", [string]$HubTts = "",
  [string]$HubToken = "", [switch]$Usb, [switch]$Onboarded, [string]$Serial = "",
  [string]$PhoneUrl = "", [string]$PhoneCode = ""
)
$ErrorActionPreference = "Stop"
$Pkg = "com.serobro.coach"
$Adb = (Get-Command adb -ErrorAction SilentlyContinue).Source
if (-not $Adb) { $Adb = "C:\Temp\serocoach_deps\android-sdk\platform-tools\adb.exe" }
$ex = @()
if ($Hub) { $ex += @("--es", "hub_url", $Hub, "--es", "brain", "hub")
  if (-not $Usb -and $Hub -match "127\.0\.0\.1|localhost") { Write-Host "note: 127.0.0.1 is the glasses themselves; it reaches this PC only with adb reverse tcp:8790 tcp:8790 (or pass -Usb)" } }
if ($HubToken) { $ex += @("--es", "hub_token", $HubToken) }
if ($Key) { $ex += @("--es", "api_key", $Key) }
if ($Base) { $ex += @("--es", "api_base", $Base) }
if ($Model) { $ex += @("--es", "model", $Model) }
if ($Effort) { $ex += @("--es", "effort", $Effort) }
if ($Brain) { $ex += @("--es", "brain", $Brain) }
if ($Air3) { $ex += @("--es", "air3", $Air3) }
if ($Avatar) { $ex += @("--es", "avatar", $Avatar) }
if ($Gaze) { $ex += @("--es", "gaze", $Gaze) }
if ($HubTts) { $ex += @("--es", "hub_tts", $HubTts) }
if ($PhoneUrl) { $ex += @("--es", "phone_url", $PhoneUrl) }
if ($PhoneCode) { $ex += @("--es", "phone_code", $PhoneCode) }
if ($Onboarded) { $ex += @("--ez", "onboarded", "true") }
if ($ex.Count -eq 0) { Get-Content $PSCommandPath | Select-Object -First 8; exit 2 }
$s = @(); if ($Serial) { $s = @("-s", $Serial) }
if ($Usb) { & $Adb @s reverse tcp:8790 tcp:8790 | Out-Null; & $Adb @s reverse tcp:80 tcp:80 | Out-Null; Write-Host "adb reverse tcp:8790 tcp:8790 (glasses 127.0.0.1:8790 -> this PC)" }
& $Adb @s shell am start -W -n "$Pkg/.debug.ProvisionActivity" @ex | Out-Null
Start-Sleep -Seconds 1
& $Adb @s logcat -d -s SeroProvision:I | Select-Object -Last 1
