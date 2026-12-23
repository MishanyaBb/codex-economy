@echo off
setlocal
python.exe -I -B -X utf8 "%~dp0codex_meter.py" %*
set "meter_rc=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %meter_rc%
