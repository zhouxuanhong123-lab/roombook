@echo off
setlocal
cd /d "%~dp0"
if exist "venv\Scripts\python.exe" goto run
py -3.12 -m venv venv
if errorlevel 1 goto pythonmissing
:run
"venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
"venv\Scripts\python.exe" start.py --open
if errorlevel 1 goto failed
exit /b 0
:pythonmissing
echo Please install Python 3.12 for Windows, including the Python Launcher.
:failed
pause
exit /b 1

