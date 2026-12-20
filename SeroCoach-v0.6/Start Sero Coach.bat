@echo off
rem One-click start for the Sero Coach desktop simulator (Windows).
rem Checks Python and the Python packages, installs missing ones for this user, then opens the glasses view.
setlocal
cd /d "%~dp0"
rem works from the project folder or from the package top level (where the project is in .\source)
if not exist "sim\run_sim.py" if exist "source\sim\run_sim.py" cd /d "%~dp0source"
where python >nul 2>nul || (echo Python 3.10+ is needed: https://www.python.org/downloads/ & pause & exit /b 1)
python -c "import PIL, truststore, edge_tts, litert_lm, tzdata" 2>nul || (
  echo Installing Python packages: pillow truststore edge-tts numpy pymupdf litert-lm tzdata ...
  python -m pip install --user -q pillow truststore edge-tts numpy pymupdf litert-lm tzdata
)
if "%ANTHROPIC_API_KEY%"=="" (
  echo.
  echo No ANTHROPIC_API_KEY found: using the FREE on-device AI - Gemma 3n from the models folder - on this PC.
  echo Set the key as a Windows user environment variable to get real answers and internet search.
  echo.
  python sim\run_sim.py
) else (
  python sim\run_sim.py
)
