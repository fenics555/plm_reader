@echo off
rem START_PLM.bat - one-click launcher (V243). No console window: pythonw runs the helper.
rem Helper checks ports 8767 (plm_http) and 8765 (agent vitrine), starts missing services
rem in background, reads token from login.json via POST /login and opens the default browser
rem with ?token= autologin. Put a shortcut of this file on the Desktop.
cd /d "%~dp0"
where pythonw >nul 2>nul
if %ERRORLEVEL%==0 (
  start "" pythonw "%~dp0plm_launcher.py"
) else (
  start "" python "%~dp0plm_launcher.py"
)
