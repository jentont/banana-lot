@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe python -m venv .venv
if errorlevel 1 goto end
.venv\Scripts\python.exe -m pip install -q -r requirements.txt
if errorlevel 1 goto end
.venv\Scripts\python.exe bot.py
:end
pause
