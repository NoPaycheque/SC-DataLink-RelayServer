@echo off
REM SC DataLink relay on Windows. Needs Python 3.8+ (https://www.python.org/downloads/ - tick "Add python.exe to PATH").
REM Keep this window open while your group plays; close it (or press Ctrl+C) to stop the relay.
REM Extra commands work too:  run-relay-windows.bat new-group   /   list   /   close-group DL-XXXX-...
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 datalink_relay.py %*
) else (
  python datalink_relay.py %*
)
pause
