@echo off
rem Add a PDF book to Sero Coach's reference library (read on this PC only; used for quick page-cited answers).
rem Drag a PDF onto this file, or double-click and paste the path.
setlocal
cd /d "%~dp0"
if not exist "sim\knowledge.py" if exist "source\sim\knowledge.py" cd /d "%~dp0source"
where python >nul 2>nul || (echo Python 3.10+ is needed: https://www.python.org/downloads/ & pause & exit /b 1)
set "BOOK=%~1"
if "%BOOK%"=="" set /p BOOK=Path of the PDF book: 
if "%BOOK%"=="" exit /b 1
python -c "import fitz" 2>nul || python -m pip install --user -q pymupdf
python sim\knowledge.py add "%BOOK:"=%"
echo.
echo Done. Restart Sero Coach (or it picks the book up on the next start). Manage books in More ^> Settings ^> Answers ^& reference books.
pause
