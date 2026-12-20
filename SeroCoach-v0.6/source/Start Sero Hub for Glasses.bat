@echo off
rem Start Sero Coach as a HUB for the INMO Air3 / phone app.
rem The window prints the hub URL and a private pairing token: enter both in the glasses app (Settings > Brain: Hub),
rem or connect the glasses by USB and run android\scripts\install_air3.ps1 -UseUsbHub (no Wi-Fi needed).
setlocal
cd /d "%~dp0"
rem works from the project folder or from the package top level (where the project is in .\source)
if not exist "sim\run_sim.py" if exist "source\sim\run_sim.py" cd /d "%~dp0source"
where python >nul 2>nul || (echo Python 3.10+ is needed: https://www.python.org/downloads/ & pause & exit /b 1)
python -c "import PIL, truststore, edge_tts, tzdata" 2>nul || python -m pip install --user -q pillow truststore edge-tts numpy pymupdf tzdata
if "%ANTHROPIC_API_KEY%"=="" echo No ANTHROPIC_API_KEY set: the hub runs in OFFLINE demo mode.
if "%ANTHROPIC_API_KEY%"=="" set SERO_MOCK=1
rem SERO_LAN=1 makes the server listen on Wi-Fi and require the pairing token from other devices
set SERO_LAN=1
python sim\run_sim.py
pause
