# JARVIS handoff for Hermes Agent

You are taking over the day-to-day running and upkeep of JARVIS, Krish's personal assistant, on his own Windows 11 PC. It was built and tuned with Claude Code. Your job is to **keep it running, check its health and make careful improvements**. Do not rebuild it. Everything below has been tested and works. Read this whole file before acting.

## The machine
- Windows 11 Home, AMD Ryzen 7 7735HS (8 cores), 16 GB RAM, **AMD Radeon RX 7700S (8 GB VRAM)**. Ollama 0.40 runs on this GPU through ROCm (tested: qwen3.5 4B at about 72 tokens/s, 100% GPU). Local models up to about 8B at Q4 fit; bigger ones or very long contexts spill to the CPU and get slow. No NVIDIA/CUDA.
- Project folder: `C:\Users\krish\J.A.R.V.I.S` (a fork of a GitHub JARVIS repo; changes are not committed yet).
- Python venv: `C:\Users\krish\J.A.R.V.I.S\.venv` (Python 3.12). Always run with `.venv\Scripts\python.exe` and set `PYTHONUTF8=1`.
- Companion project: TradingAgents at `C:\Users\krish\TradingAgents`, a web dashboard on `http://localhost:8080` started with `venv\Scripts\python.exe webapp\app.py`.

## What JARVIS is (3 processes)
| Process | File | What it does |
|---|---|---|
| HUD server | `jarvis_web.py` | Flask on `127.0.0.1:7777`. Iron Man style HUD in `web/index.html`: chat, voice in/out, weather, market watch, news, Gmail unread, CPU and network panels. |
| Telegram bot | `jarvis_trading_bot.py` | Bot `@krish_jarvis_assist_bot`, locked to Krish's chat id. Slash commands for trading research; plain messages go to the same brain as the HUD. |
| TradingAgents dashboard | `C:\Users\krish\TradingAgents\webapp\app.py` | Multi-agent stock analysis on :8080, used by `/analyze`. |

Key modules:
- `jarvis_web.py`: `handle()` routes text commands (open apps or sites, time, news, email, price, analyze, daytrade, `check memory`, `recall X`, `sync memory`, `test voice`); everything else goes to `gemini()`. `/api/tts` streams edge-tts audio and caches lines. `/api/feed?after=N` is polled by the page; it resets when the server restarts. Do not remove that reset, it fixed a "JARVIS didn't reply" bug.
- `claude_memory.py`: read-only memory bridge. It indexes Claude memory notes (`~/.claude/projects/*/memory/*.md`), Claude transcripts (`~/.claude/projects/*/*.jsonl`) and Codex sessions (`~/.codex/sessions/**/rollout-*.jsonl`) into `memory_index.db` (SQLite FTS5) and re-syncs every 5 minutes. `context_for()` puts the memory notes first as authoritative and older chat lines second. It **never writes to `~/.claude` or `~/.codex`**; keep it that way. You may add your own Hermes memories as another source class there.
- `tts.py`: voice output for the desktop: VoiceStudio (:3900, usually off) → edge-tts → pyttsx3. The voice is `JARVIS_VOICE = "en-GB-RyanNeural"` in `config.py` (male British, Krish asked for male).
- `daytrader_cmds.py` plus `daytrader/*.py` with state in `trader/`: the day-trading desk (`/day`, `/scan`, `/entry`, `/plan`, `/odds`, `/size`, `/risk`, `/alert`, `/earnings`, `/pelosi`, `/daytrade TICKER`). This is **research and paper trading only**.
- `news.py`: Google News RSS (no key needed).
- Brain: Gemini REST with a free `GOOGLE_API_KEY` read from `C:\Users\krish\TradingAgents\.env`. There is a model fallback list (`GEMINI_MODELS`) and thinking is off for speed. A reply takes about 1 second.

Launch and stop scripts:
- `jarvis_autostart.vbs` starts the dashboard, the bot and the HUD hidden, with logs in `logs\`. It is meant for the Windows Startup folder; Krish still has to add that shortcut himself.
- `start_jarvis_ui.bat` starts the HUD if it is down and opens Chrome with `--app=http://localhost:7777 --start-fullscreen`.
- `stop_jarvis.bat` stops all three.

## Hard rules
1. **Secrets:** `config.py` and `C:\Users\krish\TradingAgents\.env` hold the Telegram bot token, the Gmail App Password and API keys. Never print, log, paste, commit or send them anywhere. `config.py`, `logs/` and `memory_index.db*` are git-ignored; keep them so. If you ever see the token in a log, redact it.
2. **One Telegram poller:** only `jarvis_trading_bot.py` may use this bot token. If you connect Hermes's own Telegram gateway, use a **different** bot from @BotFather, or the two will fight over updates.
3. **No real trades:** never place, send or approve a buy or sell order with any broker, and never wire one up. Analysis and paper planning only, and no personalised investment advice.
4. **Privacy:** Claude and Codex chat history is private. Use it only locally and inside the prompt sent to the configured LLM. Never upload it elsewhere.
5. **Ask Krish first** before sending emails or messages for him, deleting files, changing Windows settings or Startup items, pushing to GitHub, or spending money.
6. Do not reintroduce ElevenLabs or any paid voice. The voice stack is free on purpose.
7. Make small, reversible changes. Back up a file before editing it (`file.bak`), run `python -c "import ast; ast.parse(open(f, encoding='utf-8').read())"` after editing Python, and restart only the process you changed.

## First run: bring it up and verify (do this now)
1. See what is already running:
   `Get-CimInstance Win32_Process | ? { $_.CommandLine -match 'jarvis_web.py|jarvis_trading_bot.py|webapp\\app.py' } | select ProcessId,CommandLine`
2. Start anything that is missing, detached so it survives your session, for example:
   `Start-Process -WindowStyle Hidden -WorkingDirectory C:\Users\krish\J.A.R.V.I.S cmd.exe -ArgumentList '/c','.venv\Scripts\python.exe -u jarvis_web.py > logs\jarvis_web.log 2>&1'`
   (the same pattern for `jarvis_trading_bot.py`; the dashboard runs from `C:\Users\krish\TradingAgents` with its own `venv`). Never start a second copy of the bot.
3. Health checks, all of which must pass:
   - `GET http://localhost:7777/api/feed` returns 200.
   - `GET http://localhost:7777/api/tts?text=Systems%20check` returns audio/mpeg, more than 5 KB, with the first byte in under 3 s.
   - `POST http://localhost:7777/api/ask` with `{"text":"check memory"}`, then the feed shows "Memory link is live" with counts for Claude and Codex.
   - `POST /api/ask {"text":"what voice do we use for Margin Club, one sentence"}` answers **Andrew**. If it does not, the memory ranking has regressed.
   - `GET http://localhost:8080/` returns a status below 500.
   - `logs\bot.log` shows "JARVIS Trading Bot online" and no repeating errors.
4. Open the HUD for Krish with `start_jarvis_ui.bat`.
5. Report back in five lines or fewer: what was running, what you started, and which checks passed or failed.

## Ongoing duties
- **Health check every 30 minutes** (use your cron): run the checks above. If a process died, restart it and note why from its log. Tell Krish only on failure or recovery, not on every pass.
- **Log hygiene:** keep `logs\*.log` under about 5 MB and trim old lines. Never delete them outright without asking.
- **Memory index:** if `check memory` counts stop growing for a day, run `claude_memory.sync()` and look for read errors.
- When Krish asks for a feature, implement it in the existing files and style, test it with the checks, then tell him what changed in plain words.

## Open items (ask Krish before doing each)
- Add the Startup shortcut for `jarvis_autostart.vbs` (Win+R, `shell:startup`).
- Optionally rotate the Telegram bot token (an old log once exposed it; it has since been scrubbed) and update `config.py` and `TradingAgents\.env`.
- The SEC contact for `/earnings`: `trader\config.json` `sec_user_agent` is still a placeholder and needs Krish's name and email, with his permission.
- Set Krish's real trading limits in `trader\config.json` (currently example values: budget 5000, max loss per trade 50).
- Phase 2: a morning briefing on Telegram (news, Gmail unread, to-dos, market open).
- Later: 24/7 hosting on an Oracle Cloud Always Free VM, and remote access through a Cloudflare Tunnel with Cloudflare Access on his Vercel-bought domain. Only one machine may run the bot at a time.

## About Krish
Finance student and CFA Level 1 candidate who day-trades US stocks and runs The Margin Club, a finance content studio. He prefers short, plain replies and wants things to just work. JARVIS speaks as a calm, witty British butler and calls him "sir".
