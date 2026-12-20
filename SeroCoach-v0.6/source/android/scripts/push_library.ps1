# Copy the reference books imported on the PC (python sim\knowledge.py add book.pdf) onto the glasses / phone, so Direct mode can
# answer from them offline (Hub mode already uses the PC's library). DEBUG builds only (run-as).
# usage: scripts\push_library.ps1 [-Data ..\sim\data] [-Serial XYZ]
param([string]$Data = "", [string]$Serial = "")
$ErrorActionPreference = "Stop"
$Pkg = "com.serobro.coach"
$Adb = (Get-Command adb -ErrorAction SilentlyContinue).Source
if (-not $Adb) { $Adb = "C:\Temp\serocoach_deps\android-sdk\platform-tools\adb.exe" }
if (-not $Data) { $Data = Join-Path $PSScriptRoot "..\..\sim\data" }
$Kn = Join-Path $Data "knowledge"
if (-not (Test-Path $Kn)) { Write-Host "No books in $Kn. Import one first: python sim\knowledge.py add book.pdf"; exit 2 }
$s = @(); if ($Serial) { $s = @("-s", $Serial) }
foreach ($b in Get-ChildItem $Kn -Directory) {
  & $Adb @s shell run-as $Pkg mkdir -p "files/knowledge/$($b.Name)" | Out-Null
  foreach ($f in @("meta.json", "chunks.jsonl")) {
    $src = Join-Path $b.FullName $f
    & $Adb @s push $src "/data/local/tmp/sero_$f" | Out-Null
    & $Adb @s shell "run-as $Pkg cp /data/local/tmp/sero_$f files/knowledge/$($b.Name)/$f && rm /data/local/tmp/sero_$f"
  }
  Write-Host "pushed $($b.Name)"
}
Write-Host "Restart Sero Coach on the device to load the books."
