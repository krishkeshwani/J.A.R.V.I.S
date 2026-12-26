"""JARVIS Trading Bot — a Telegram interface to your TradingAgents desk.

This is JARVIS's phase-2 Telegram bot. It talks to the TradingAgents dashboard
over HTTP, so the dashboard must be running (start_dashboard.bat).

Setup:
  1) config.py needs TELEGRAM_BOT_TOKEN (from @BotFather). Easiest:
     run  C:\\Users\\krish\\TradingAgents\\set_telegram.py
  2) Start the dashboard, then run this bot:
       .venv\\Scripts\\python.exe jarvis_trading_bot.py
  3) Message your bot:  /start

Commands:
  /analyze TICKER [YYYY-MM-DD]   run the AI desk (e.g. /analyze AAPL)
  /compare A B                   quick fundamentals head-to-head
  /price TICKER                  latest price + key stats
  /help
"""
import threading
import time

import requests

import daytrader_cmds

try:
    from config import TELEGRAM_BOT_TOKEN
except Exception:
    TELEGRAM_BOT_TOKEN = ""
try:
    from config import TELEGRAM_CHAT_ID
except Exception:
    TELEGRAM_CHAT_ID = ""
try:
    from config import TRADINGAGENTS_API
except Exception:
    TRADINGAGENTS_API = "http://localhost:8080"

API = TRADINGAGENTS_API.rstrip("/")
BASE = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"

HELP = (
    "🤖 *JARVIS Trading Bot*\n\n"
    "/analyze TICKER [date] — run the full AI desk\n"
    "   e.g. `/analyze AAPL`  or  `/analyze RELIANCE.NS 2026-10-01`\n"
    "/compare A B — fundamentals head-to-head\n"
    "   e.g. `/compare NVDA AMD`\n"
    "/price TICKER — latest price + key stats\n"
    "/help — this message\n\n"
    "_Research/simulation only — not financial advice._"
)
EMO = {"BUY": "🟢", "SELL": "🔴", "HOLD": "🟡"}


_fails = 0


def tg(method, **params):
    global _fails
    try:
        r = requests.post(f"{BASE}/{method}", json=params, timeout=65).json()
        if _fails:
            print(time.strftime("%H:%M:%S"), "telegram reachable again after", _fails, "failures")
        _fails = 0
        return r
    except Exception as exc:  # noqa: BLE001
        _fails += 1
        if _fails in (1, 5) or _fails % 50 == 0:  # don't flood the log during a network outage
            print(time.strftime("%H:%M:%S"), f"tg error #{_fails}:",
                  str(exc).replace(TELEGRAM_BOT_TOKEN, "<token>")[:160])  # never log the token
        time.sleep(min(60, 2 * _fails))  # back off: 2s, 4s ... up to 1 min
        return {}


def send(chat_id, text):
    tg("sendMessage", chat_id=chat_id, text=text,
       parse_mode="Markdown", disable_web_page_preview=True)


def send_plain(chat_id, text):
    """Send tool output as plain text, split under Telegram's 4096-char limit."""
    text = text or "(empty)"
    while text:
        chunk, text = text[:3900], text[3900:]
        tg("sendMessage", chat_id=chat_id, text=chunk, disable_web_page_preview=True)


def money(v):
    if v is None:
        return "—"
    a = abs(v)
    if a >= 1e12: return f"${v/1e12:.2f}T"
    if a >= 1e9:  return f"${v/1e9:.2f}B"
    if a >= 1e6:  return f"${v/1e6:.2f}M"
    return f"${v:.0f}"


def do_analyze(chat_id, args):
    if not args:
        return send(chat_id, "Usage: `/analyze TICKER [YYYY-MM-DD]`")
    ticker = args[0].upper()
    payload = {"ticker": ticker, "analysts": ["market", "fundamentals"], "depth": 1}
    if len(args) > 1:
        payload["date"] = args[1]
    send(chat_id, f"🔎 Analyzing *{ticker}*… this takes a few minutes.")
    try:
        r = requests.post(f"{API}/api/analyze", json=payload, timeout=30).json()
    except Exception:
        return send(chat_id, "⚠️ Can't reach the dashboard. Is it running?")
    if r.get("error"):
        return send(chat_id, "⚠️ " + r["error"])
    job = r["job_id"]
    last_stage = None
    for _ in range(150):  # up to ~25 min
        time.sleep(10)
        try:
            st = requests.get(f"{API}/api/job/{job}", timeout=30).json()
        except Exception:
            continue
        if st.get("stage") and st["stage"] != last_stage:
            last_stage = st["stage"]
            send(chat_id, f"⏳ {ticker}: {last_stage}…")
        if st.get("status") == "done":
            res = st["result"]
            final = (res["reports"].get("final") or "").strip()
            snippet = final[:900] + ("…" if len(final) > 900 else "")
            emoji = EMO.get(res["decision"], "⚪")
            return send(chat_id,
                        f"{emoji} *{res['ticker']} — {res['decision']}*\n"
                        f"{res.get('company') or ''}\n"
                        f"{res['date']} · {len(res['analysts'])} analysts\n\n{snippet}")
        if st.get("status") == "error":
            return send(chat_id, "⚠️ Analysis failed: " + (st.get("error") or "")[:200])
    send(chat_id, "⏳ Still running — check the dashboard.")


def do_price(chat_id, args):
    if not args:
        return send(chat_id, "Usage: `/price TICKER`")
    t = args[0].upper()
    try:
        d = requests.get(f"{API}/api/price/{t}", timeout=30).json()
    except Exception:
        return send(chat_id, "⚠️ Can't reach the dashboard.")
    s = d.get("stats") or {}
    if s.get("last") is None:
        return send(chat_id, f"No data for {t}.")
    cur = d.get("currency") or ""
    chg = s.get("day_chg_pct")
    arrow = "🟢▲" if (chg or 0) >= 0 else "🔴▼"
    send(chat_id,
         f"*{t}* — {d.get('name') or ''}\n"
         f"Last: *{s['last']} {cur}*  {arrow} {chg}%\n"
         f"52w: {s.get('w52_low')} – {s.get('w52_high')}\n"
         f"Mkt cap: {money(s.get('market_cap'))}  ·  P/E: {s.get('pe') and round(s['pe'],1)}\n"
         f"Beta: {s.get('beta')}")


def do_compare(chat_id, args):
    if len(args) < 2:
        return send(chat_id, "Usage: `/compare A B`  e.g. `/compare NVDA AMD`")
    a, b = args[0].upper(), args[1].upper()
    try:
        d = requests.get(f"{API}/api/compare", params={"a": a, "b": b}, timeout=40).json()
    except Exception:
        return send(chat_id, "⚠️ Can't reach the dashboard.")
    A, B = d.get("a", {}), d.get("b", {})
    if A.get("error") or B.get("error") or not A.get("series") or not B.get("series"):
        return send(chat_id, "No data for one of those tickers.")
    sa, sb = A["stats"], B["stats"]
    rows = [
        ("1Y return", f"{A.get('ret_1y')}%", f"{B.get('ret_1y')}%"),
        ("Price", sa.get("price"), sb.get("price")),
        ("Mkt cap", money(sa.get("market_cap")), money(sb.get("market_cap"))),
        ("P/E", sa.get("pe") and round(sa["pe"], 1), sb.get("pe") and round(sb["pe"], 1)),
        ("PEG", sa.get("peg"), sb.get("peg")),
        ("Beta", sa.get("beta"), sb.get("beta")),
    ]
    lines = [f"⚖️ *{a}* vs *{b}*", ""]
    lines += [f"{lbl}: {va}  |  {vb}" for lbl, va, vb in rows]
    send(chat_id, "\n".join(lines))


def handle(update):
    msg = update.get("message") or update.get("edited_message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    text = (msg.get("text") or "").strip()
    if not chat_id or not text:
        return
    if TELEGRAM_CHAT_ID and str(chat_id) != str(TELEGRAM_CHAT_ID):
        return send(chat_id, "This is a private bot.")
    parts = text.split()
    cmd = parts[0].lower().lstrip("/").split("@")[0]
    args = parts[1:]
    if cmd in ("start", "help"):
        send(chat_id, HELP + f"\n\n_Your chat id:_ `{chat_id}`\n"
                              "(Put this as TELEGRAM\\_CHAT\\_ID for dashboard alerts.)")
    elif cmd == "analyze":
        threading.Thread(target=do_analyze, args=(chat_id, args), daemon=True).start()
    elif cmd == "compare":
        threading.Thread(target=do_compare, args=(chat_id, args), daemon=True).start()
    elif cmd == "price":
        do_price(chat_id, args)
    elif daytrader_cmds.handle(cmd, args, lambda t: send_plain(chat_id, t)):
        pass
    elif not text.startswith("/"):
        threading.Thread(target=do_chat, args=(chat_id, text), daemon=True).start()
    else:
        send(chat_id, "Unknown command. Try /help or /day")


def do_chat(chat_id, text):
    """Plain messages go to the same brain as the HUD (Gemini + Claude/Codex memory)."""
    try:
        import jarvis_web  # lazy: loaded on the first chat message
        send_plain(chat_id, jarvis_web.gemini(text))
    except Exception as exc:  # noqa: BLE001
        send_plain(chat_id, "My language core hit an error: " + str(exc)[:200])


def main():
    if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN.startswith("your"):
        print("No TELEGRAM_BOT_TOKEN in config.py.")
        print("Run  C:\\Users\\krish\\TradingAgents\\set_telegram.py  first.")
        return
    me = tg("getMe")
    if not me.get("ok"):
        print("Bad token? getMe failed:", me)
        return
    print(f"JARVIS Trading Bot online as @{me['result'].get('username')}. Talk to it on Telegram.")
    print(f"Talking to dashboard at {API}")
    if TELEGRAM_CHAT_ID:
        threading.Thread(target=daytrader_cmds.alert_loop,
                         args=(lambda t: send_plain(TELEGRAM_CHAT_ID, t),), daemon=True).start()
        print("Price alerts will ring on Telegram.")
    offset = None
    while True:
        try:
            resp = tg("getUpdates", offset=offset, timeout=30)
            for u in resp.get("result", []):
                offset = u["update_id"] + 1
                handle(u)
        except Exception as exc:
            print("loop error:", exc)
            time.sleep(5)


if __name__ == "__main__":
    main()
