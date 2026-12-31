@echo off
cd /d "%~dp0"
if exist "runtime\python.exe" (
  "runtime\python.exe" -I -X utf8 setup.py
) else (
  python -I -X utf8 setup.py
)
if errorlevel 1 echo Setup failed. Verify the archive and Codex installation.
pause
