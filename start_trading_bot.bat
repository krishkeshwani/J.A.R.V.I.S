@echo off
REM JARVIS Trading Bot (Telegram). Double-click to run.
REM Needs: TELEGRAM_BOT_TOKEN in config.py, and the TradingAgents dashboard running.
cd /d C:\Users\krish\J.A.R.V.I.S
echo Starting JARVIS Trading Bot...
echo (Make sure the TradingAgents dashboard is running first.)
echo Press Ctrl+C to stop.
echo.
.venv\Scripts\python.exe jarvis_trading_bot.py
pause
