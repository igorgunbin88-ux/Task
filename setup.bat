@echo off
setlocal
cd /d "%~dp0"

echo ========================================
echo Portfolio setup
echo ========================================
echo.

where py >nul 2>nul
if not errorlevel 1 goto launcher_found
where python >nul 2>nul
if not errorlevel 1 goto python_found
goto no_python

:launcher_found
set "PY_CMD=py -3"
goto create_venv

:python_found
set "PY_CMD=python"

:create_venv
if exist ".venv\Scripts\python.exe" goto install_packages
%PY_CMD% -m venv .venv
if errorlevel 1 goto venv_failed

:install_packages
".venv\Scripts\python.exe" --version
if errorlevel 1 goto venv_failed
".venv\Scripts\python.exe" create_env.py
if errorlevel 1 goto settings_failed
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto install_failed
".venv\Scripts\python.exe" -m pip install -r requirements-local.txt
if errorlevel 1 goto install_failed

echo.
echo Setup completed successfully.
echo Start the website with run.bat.
pause
exit /b 0

:no_python
echo Python 3.11 or newer was not found.
echo Install Python and enable the Add Python to PATH option.
pause
exit /b 1

:venv_failed
echo Could not create or start the virtual environment.
echo Check your Python installation and try again.
pause
exit /b 1

:settings_failed
echo Could not create the local settings file.
pause
exit /b 1

:install_failed
echo Could not install the required packages.
echo Check your internet connection and try again.
pause
exit /b 1
