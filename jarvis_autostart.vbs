' Starts the TradingAgents dashboard, the JARVIS Telegram bot and the JARVIS HUD (localhost:7777) hidden (no windows).
' Put a shortcut to this file in your Startup folder (Win+R -> shell:startup) to run it at login.
' Logs: C:\Users\krish\J.A.R.V.I.S\logs\   Stop them: stop_jarvis.bat
Set sh = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
If Not fs.FolderExists("C:\Users\krish\J.A.R.V.I.S\logs") Then fs.CreateFolder "C:\Users\krish\J.A.R.V.I.S\logs"
sh.Environment("PROCESS")("PYTHONUTF8") = "1"
sh.Environment("PROCESS")("PYTHONIOENCODING") = "utf-8"
sh.Environment("PROCESS")("TRADINGAGENTS_LLM_MAX_RETRIES") = "8"
sh.Run "cmd /c cd /d C:\Users\krish\TradingAgents && venv\Scripts\python.exe webapp\app.py > C:\Users\krish\J.A.R.V.I.S\logs\dashboard.log 2>&1", 0, False
WScript.Sleep 8000
sh.Run "cmd /c cd /d C:\Users\krish\J.A.R.V.I.S && .venv\Scripts\python.exe -u jarvis_trading_bot.py > C:\Users\krish\J.A.R.V.I.S\logs\bot.log 2>&1", 0, False
sh.Run "cmd /c cd /d C:\Users\krish\J.A.R.V.I.S && .venv\Scripts\python.exe -u jarvis_web.py > C:\Users\krish\J.A.R.V.I.S\logs\jarvis_web.log 2>&1", 0, False
