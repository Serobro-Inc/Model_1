# Builds the mentors one editor run at a time (a scripted MetaHuman build leaks editor memory, so the editor restarts in between).
# Closes the editor's start-up "Warning" box (outdated VC++ runtime) with a background WM_CLOSE (no keyboard/focus), so runs work unattended.
#   powershell -File mh_run.ps1 [-Script mh_export.py] titan vex granite ember rime
param([string]$Script = "mh_build.py", [Parameter(ValueFromRemainingArguments = $true)][string[]]$Mentors)
$root = 'C:\Temp\serocoach_v06\Sero Coach v0.6'
$editor = 'C:\Program Files\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe'
$proj = "$root\models\unreal\SeroMentors\SeroMentors.uproject"
$scriptPath = "C:/Temp/serocoach_v06/Sero Coach v0.6/source/tools/heroforge/metahuman/$Script"
Add-Type @"
using System; using System.Runtime.InteropServices;
public class W { [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l); }
"@
Add-Type -AssemblyName System.Windows.Forms
foreach ($m in $Mentors) {
  $env:SERO_MENTOR = $m; $env:SERO_QUIT = '1'; $env:SERO_SCRIPT = $scriptPath   # run by the project's Content/Python/init_unreal.py
  "$(Get-Date -f HH:mm) start $m"
  $p = Start-Process $editor -ArgumentList "`"$proj`"", '-nosplash', "-log=mh_${m}_ue.log" -PassThru
  $t0 = Get-Date
  while (-not $p.HasExited) {
    Start-Sleep 5
    $w = Get-Process -Id $p.Id -ErrorAction SilentlyContinue
    if ($w -and $w.MainWindowTitle -eq 'Warning') { [W]::PostMessage($w.MainWindowHandle, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null; "  closed warning (background)" }
    if (((Get-Date) - $t0).TotalMinutes -gt 75) { "  timeout, killing"; Stop-Process -Id $p.Id -Force; break }
  }
  "$(Get-Date -f HH:mm) end $m"
  Get-Content "$root\models\unreal\SeroMentors\Saved\$($Script -replace '\.py$', '')_$m.log" -Tail 12
}

