# Copy the free on-device AI models (.litertlm) onto the INMO Air3 glasses / phone, so Sero answers offline, free and without limits.
# Both Gemma 3n E2B (main) and Qwen 2.5 1.5B (second opinion when Gemma declines a question) are copied when present.
# usage: scripts\push_model.ps1 [-Model C:\path\model.litertlm] [-Dir folder] [-Serial XYZ]
#   Default: every .litertlm up to 4 GB in the package's "models" folder, else in your Downloads folder (and its subfolders).
# Models land in the app's private storage (files/models) on DEBUG builds (run-as), else in /sdcard/Download where the app also looks.
param([string]$Model = "", [string]$Dir = "", [string]$Serial = "")
$ErrorActionPreference = "Stop"
$Pkg = "com.serobro.coach"
$Adb = (Get-Command adb -ErrorAction SilentlyContinue).Source
if (-not $Adb) {
  foreach ($c in @((Join-Path $PSScriptRoot "..\..\..\deps\android-sdk\platform-tools\adb.exe"), "C:\Temp\serocoach_deps\android-sdk\platform-tools\adb.exe")) {
    if (Test-Path $c) { $Adb = $c; break }
  }
}
$files = @()
if ($Model) { $files = @(Get-Item $Model) }
else {
  $dirs = @()
  if ($Dir) { $dirs += $Dir }
  $dirs += (Join-Path $PSScriptRoot "..\..\..\models")          # package layout: <pkg>\models next to source\
  $dirs += (Join-Path $env:USERPROFILE "Downloads")
  foreach ($d in $dirs) {
    if (-not (Test-Path $d)) { continue }
    $files = @(Get-ChildItem $d -Filter *.litertlm -Recurse -Depth 1 -ErrorAction SilentlyContinue | Where-Object { $_.Length -le 4GB } |
               Sort-Object Name -Unique | Sort-Object Length -Descending)
    if ($files.Count) { break }
  }
}
if (-not $files.Count) { Write-Host "No .litertlm model found (models folder or Downloads). Pass -Model <path>."; exit 2 }
$s = @(); if ($Serial) { $s = @("-s", $Serial) }
foreach ($f in $files) {
  $name = $f.Name
  Write-Host "Pushing $name ($([math]::Round($f.Length / 1GB, 2)) GB) - a few minutes over USB..."
  & $Adb @s push $f.FullName "/data/local/tmp/$name"
  $ok = & $Adb @s shell "run-as $Pkg mkdir -p files/models && run-as $Pkg cp /data/local/tmp/$name files/models/$name && echo OK" 2>$null
  if ($ok -match "OK") {
    & $Adb @s shell rm "/data/local/tmp/$name" | Out-Null
    Write-Host "  installed into the app (files/models/$name)"
  } else {
    & $Adb @s shell mv "/data/local/tmp/$name" "/sdcard/Download/$name"
    Write-Host "  copied to /sdcard/Download/$name (release build: allow 'Files and media' for Sero if it asks)"
  }
}
Write-Host "Restart Sero Coach. The biggest model answers first; if it declines a question, the next one is asked."
Write-Host "Settings > Brain: Auto uses them whenever Claude is unavailable; 'Free on-device only' always uses them."
