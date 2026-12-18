@echo off
setlocal
cd /d "%~dp0"

if not exist ".env" goto setup_required
if not exist ".venv\Scripts\python.exe" goto setup_required

echo Starting the portfolio website...
echo Open http://127.0.0.1:5000 in your browser.
echo Keep this window open while using the website.
echo.
".venv\Scripts\python.exe" app.py
if errorlevel 1 echo The website stopped with an error.
pause
exit /b 0

:setup_required
echo Run setup.bat first to install the packages and create settings.
pause
exit /b 1
