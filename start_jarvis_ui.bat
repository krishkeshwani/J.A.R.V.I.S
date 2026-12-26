@echo off
REM JARVIS HUD: starts the local server (if not already running) and opens it full screen in Chrome.
cd /d C:\Users\krish\J.A.R.V.I.S
if not exist logs mkdir logs
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://localhost:7777/api/feed | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
  start "" /min cmd /c ".venv\Scripts\python.exe -u jarvis_web.py > logs\jarvis_web.log 2>&1"
  timeout /t 4 /nobreak >nul
)
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --app=http://localhost:7777 --start-fullscreen
