@echo off
REM Stops the background JARVIS Telegram bot and the TradingAgents dashboard.
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'jarvis_trading_bot.py|jarvis_web.py|webapp\\app.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo JARVIS bot, HUD and dashboard stopped.
pause
