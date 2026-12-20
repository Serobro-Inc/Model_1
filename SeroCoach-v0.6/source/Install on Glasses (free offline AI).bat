@echo off
rem Installs Sero Coach on the INMO Air3 (USB debugging on, cable plugged in) and copies the free on-device AI models to it.
rem Models: the package's models folder (Gemma 3n E2B + Qwen 2.5 1.5B), else the .litertlm files in your Downloads folder.
setlocal
cd /d "%~dp0"
set "ROOT=%~dp0"
if exist "source\android\scripts\push_model.ps1" (set "SCR=source\android\scripts") else (set "SCR=android\scripts")
set "APK="
for %%f in (apk\SeroCoach-*-INMO-Air3.apk) do set "APK=%%f"
if "%APK%"=="" if exist "android\app\build\outputs\apk\air3\debug\app-air3-debug.apk" set "APK=android\app\build\outputs\apk\air3\debug\app-air3-debug.apk"
set "ADB=adb"
where adb >nul 2>nul || set "ADB=%ROOT%deps\android-sdk\platform-tools\adb.exe"
if not exist "%ADB%" if not "%ADB%"=="adb" set "ADB=C:\Temp\serocoach_deps\android-sdk\platform-tools\adb.exe"
echo Looking for the glasses...
"%ADB%" wait-for-device
echo Installing %APK% ...
"%ADB%" install -r -g "%APK%" || (echo Install failed. Is USB debugging on and the cable plugged in? & pause & exit /b 1)
echo Copying the free AI models (Gemma 3.7 GB + Qwen 1.6 GB, about 5-10 minutes over USB)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCR%\push_model.ps1"
echo.
echo Done. Open Sero Coach on the glasses. Settings ^> Brain: "Auto" uses Claude when online and the free model offline;
echo "Free on-device only" always uses the free model (unlimited, no internet, no cost).
pause
