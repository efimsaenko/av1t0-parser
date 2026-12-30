@echo off
cd /d "%~dp0"
python -I -X utf8 setup.py
if errorlevel 1 echo Setup failed. Check Python 3.11+ and Codex.
pause
