@echo off
setlocal
python.exe -I -B -X utf8 "%~dp0check-unity-economy.py"
set "result=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %result%
