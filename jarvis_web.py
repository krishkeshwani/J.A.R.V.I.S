"""JARVIS HUD: local web interface.  Run:  .venv\\Scripts\\python.exe jarvis_web.py
Then open http://localhost:7777  (start_jarvis_ui.bat opens it full screen).

Brain   : Gemini (free key read from C:\\Users\\krish\\TradingAgents\\.env, never copied)
Voice   : browser speech recognition in, edge-tts / VoiceStudio out (tts.py)
Commands: every Telegram /command works here too (day-trading desk, /analyze, /price ...)
Local only: binds to 127.0.0.1.
"""
import claude_memory
import asyncio
import datetime as dt
import email.header
import imaplib
import io
import itertools
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import webbrowser

import psutil
import requests
from flask import Flask, Response, jsonify, request, send_from_directory

import daytrader_cmds
import tts
from news import get_headlines

try:
    import config
except Exception:  # noqa: BLE001
    config = None

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
PORT = int(getattr(config, "JARVIS_UI_PORT", 7777))
DASHBOARD = getattr(config, "TRADINGAGENTS_API", "http://localhost:8080").rstrip("/")
WATCHLIST = getattr(config, "JARVIS_WATCHLIST", ["SPY", "QQQ", "AAPL", "NVDA", "TSLA", "MSFT"])
TA_ENV = r"C:\Users\krish\TradingAgents\.env"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

app = Flask(__name__, static_folder=None)


# ------------------------------------------------------------------ helpers
_cache = {}


def cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        val = fn()
    except Exception as exc:  # noqa: BLE001
        val = hit[1] if hit else {"error": str(exc)[:160]}
    _cache[key] = (time.time(), val)
    return val


def env_value(path, key):
    try:
        for line in open(path, encoding="utf-8"):
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return ""


GEMINI_KEY = os.environ.get("GOOGLE_API_KEY") or env_value(TA_ENV, "GOOGLE_API_KEY")
GEMINI_MODEL = env_value(TA_ENV, "TRADINGAGENTS_QUICK_THINK_LLM") or "gemini-3.1-flash-lite"

# --------------------------------------------------------------------- feed
_feed, _feed_lock, _ids = [], threading.Lock(), itertools.count(1)


def post(role, text, speak=False):
    with _feed_lock:
        _feed.append({"id": next(_ids), "role": role, "text": str(text), "speak": speak,
                      "t": dt.datetime.now().strftime("%H:%M")})
        del _feed[:-300]


# ------------------------------------------------------------------- panels
_net = {"t": time.time(), "io": psutil.net_io_counters()}
_cpu = {"total": 0.0, "cores": []}


def _cpu_sampler():
    """psutil needs a real measuring window; sample once a second in the background."""
    while True:
        per = psutil.cpu_percent(interval=1, percpu=True)
        _cpu.update(total=round(sum(per) / max(1, len(per)), 1), cores=per)


threading.Thread(target=_cpu_sampler, daemon=True).start()


def system():
    now = time.time()
    io_ = psutil.net_io_counters()
    span = max(0.5, now - _net["t"])
    down = (io_.bytes_recv - _net["io"].bytes_recv) / span
    up = (io_.bytes_sent - _net["io"].bytes_sent) / span
    _net.update(t=now, io=io_)
    bat = psutil.sensors_battery()
    disk = psutil.disk_usage(os.path.splitdrive(ROOT)[0] + "\\")
    return {
        "cpu": _cpu["total"],
        "cores": _cpu["cores"][:16],
        "ram": psutil.virtual_memory().percent,
        "disk": disk.percent, "disk_free_gb": round(disk.free / 1e9, 1), "disk_total_gb": round(disk.total / 1e9),
        "battery": round(bat.percent) if bat else None, "plugged": bool(bat and bat.power_plugged),
        "uptime_s": int(now - psutil.boot_time()),
        "down_kbs": round(down / 1024, 1), "up_kbs": round(up / 1024, 1),
        "procs": len(psutil.pids()),
    }


def nyse():
    _, out = daytrader_cmds.run("alerts.py", "clock", timeout=20)
    line = out.splitlines()[0] if out else ""
    return {"text": line, "open": "OPEN" in line and "CLOSED" not in line}


def weather():
    j = requests.get("https://wttr.in/?format=j1", headers=UA, timeout=8).json()
    c = j["current_condition"][0]
    area = (j.get("nearest_area") or [{}])[0]
    city = ((area.get("areaName") or [{}])[0].get("value", ""))
    days = [{"date": d["date"], "max": d["maxtempC"], "min": d["mintempC"],
             "desc": d["hourly"][4]["weatherDesc"][0]["value"]} for d in j.get("weather", [])[:3]]
    return {"temp_c": c["temp_C"], "feels_c": c["FeelsLikeC"], "desc": c["weatherDesc"][0]["value"],
            "humidity": c["humidity"], "wind_kmh": c["windspeedKmph"], "city": city, "days": days}


def quotes():
    out = []
    for s in WATCHLIST:
        try:
            m = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=1d&interval=5m",
                             headers=UA, timeout=6).json()["chart"]["result"][0]
            meta = m["meta"]
            last, prev = meta.get("regularMarketPrice"), meta.get("chartPreviousClose") or meta.get("previousClose")
            closes = [c for c in (m.get("indicators", {}).get("quote", [{}])[0].get("close") or []) if c]
            out.append({"sym": s, "last": last, "chg": round((last - prev) / prev * 100, 2) if last and prev else None,
                        "spark": [round(c, 2) for c in closes[-40:]]})
        except Exception:  # noqa: BLE001
            out.append({"sym": s, "last": None, "chg": None, "spark": []})
    return out


def _dec(h):
    try:
        return str(email.header.make_header(email.header.decode_header(h or ""))).strip()
    except Exception:  # noqa: BLE001
        return h or ""


def gmail():
    user = getattr(config, "EMAIL_ADDRESS", "")
    pw = getattr(config, "EMAIL_APP_PASSWORD", "")
    if not user or not pw or "your" in pw:
        return {"error": "Gmail not configured"}
    im = imaplib.IMAP4_SSL("imap.gmail.com", timeout=15)
    try:
        im.login(user, pw)
        im.select("INBOX", readonly=True)
        _, d = im.search(None, "UNSEEN")
        ids = d[0].split()
        latest = []
        # newest unread in the primary inbox first (skip promos/social if Gmail exposes the category)
        for mid in reversed(ids[-6:]):
            _, msg = im.fetch(mid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
            raw = msg[0][1].decode("utf-8", "replace")
            frm = re.search(r"(?im)^From:\s*(.*)$", raw)
            sub = re.search(r"(?im)^Subject:\s*(.*)$", raw)
            name = _dec(frm.group(1) if frm else "")
            name = re.sub(r"\s*<.*?>", "", name).strip('" ') or name
            latest.append({"from": name[:40], "subject": _dec(sub.group(1) if sub else "")[:90]})
        return {"unread": len(ids), "latest": latest}
    finally:
        try:
            im.logout()
        except Exception:  # noqa: BLE001
            pass


def alerts_list():
    _, out = daytrader_cmds.run("alerts.py", "list", timeout=20)
    return out


def dashboard_up():
    try:
        return requests.get(DASHBOARD + "/", timeout=2).status_code < 500
    except Exception:  # noqa: BLE001
        return False


# -------------------------------------------------------------------- brain
SYSTEM = (
    "You are JARVIS, Krish's personal AI assistant running on his Windows PC. "
    "Krish is a finance student (CFA Level 1 candidate) who day-trades US stocks and runs a finance "
    "content studio called The Margin Club. Speak like a calm, witty British butler-engineer: address him "
    "as 'sir' occasionally, be concise (1-4 sentences unless asked for detail), no markdown tables. "
    "Replies are read aloud, so avoid symbols and long lists. Never give personalised investment advice; "
    "frame trading talk as research. Useful commands he can type: /day (trading desk), /daytrade TICKER, "
    "/scan, /news TICKER, /earnings TICKER, /analyze TICKER, /price TICKER, /quote TICKER."
)
_history = []


GEMINI_MODELS = [m for m in dict.fromkeys([GEMINI_MODEL, "gemini-3.5-flash-lite", "gemini-flash-lite-latest",
                                             "gemini-2.5-flash-lite", "gemini-flash-latest", "gemini-2.5-flash"]) if m]


def gemini(text, context=""):
    try:
        mem = claude_memory.context_for(text)
    except Exception:  # noqa: BLE001
        mem = ""
    if not GEMINI_KEY:
        return "My language core is offline, sir. Add a GOOGLE_API_KEY to the TradingAgents .env file."
    msgs = _history[-12:] + [{"role": "user", "parts": [{"text": (context + "\n\n" if context else "") + text}]}]
    err = ""
    for model in GEMINI_MODELS:  # free tier: if one model is busy or rate-limited, fall through to the next
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              params={"key": GEMINI_KEY}, timeout=60, json={
                                  "systemInstruction": {"parts": [{"text": SYSTEM + ("\n\nUse the memory below only when relevant; it is background about Krish and earlier chats with Claude.\n" + mem if mem else "")}]},
                                  "contents": msgs,
                                  "generationConfig": {"temperature": 0.6, "maxOutputTokens": 400,
                                                       "thinkingConfig": {"thinkingBudget": 0}}})
            j = r.json()
        except Exception as exc:  # noqa: BLE001
            err = str(exc)
            continue
        if "candidates" not in j:
            err = str(j.get("error", {}).get("message", ""))
            continue
        reply = "".join(p.get("text", "") for p in j["candidates"][0]["content"].get("parts", [])).strip()
        _history.extend([{"role": "user", "parts": [{"text": text}]}, {"role": "model", "parts": [{"text": reply}]}])
        del _history[:-24]
        return reply
    return "All my language cores are busy right now, sir. Try again in a minute. " + err[:100]


SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "linkedin": "https://www.linkedin.com", "telegram": "https://web.telegram.org",
    "tradingview": "https://www.tradingview.com/chart/", "chatgpt": "https://chat.openai.com",
    "claude": "https://claude.ai", "spotify": "https://open.spotify.com", "calendar": "https://calendar.google.com",
    "dashboard": DASHBOARD, "trading dashboard": DASHBOARD, "news": "https://news.google.com",
}
APPS = {
    "vs code": "code", "vscode": "code", "code": "code", "notepad": "notepad", "calculator": "calc",
    "explorer": "explorer", "files": "explorer", "terminal": "wt", "cmd": "cmd", "task manager": "taskmgr",
    "settings": "ms-settings:", "paint": "mspaint",
}


def open_target(name):
    n = name.lower().strip().rstrip(".")
    if n in SITES:
        webbrowser.open(SITES[n])
        return f"Opening {n}, sir."
    if n in APPS:
        target = APPS[n]
        if target.endswith(":"):
            os.startfile(target)  # noqa: S606
        else:
            subprocess.Popen(target, shell=True)  # fixed whitelist only  # noqa: S602
        return f"Launching {n}."
    if re.match(r"^[\w.-]+\.(com|org|net|io|ai|dev|app|co|in)(/.*)?$", n):
        webbrowser.open("https://" + n)
        return f"Opening {n}."
    return None


def handle(text):
    t = text.strip()
    low = t.lower().strip(" ?!.")
    reply = lambda s, speak=True: post("jarvis", s, speak)  # noqa: E731
    try:
        m = re.match(r"^/?(recall|remember when|what did we (?:say|do|decide) (?:about|on))\s+(.+)$", t, re.I)
        if m:
            hits = claude_memory.search(m.group(2), 3)
            if not hits:
                return reply("I find nothing in Claude's memory about that, sir.")
            return reply("From our earlier sessions, sir. " + " ... ".join(h["text"][:260].replace(chr(10), " ") for h in hits))
        if low in ("/memory", "memory status", "check memory", "check claude memory"):
            claude_memory.sync()
            return reply("Memory link is live, sir. " + claude_memory.summary())
        if low in ("/memsync", "sync memory"):
            return reply(f"Memory synced, sir. {claude_memory.sync()} new records indexed.")
        if t.startswith("/"):
            parts = t[1:].split()
            cmd, args = parts[0].lower(), parts[1:]
            if cmd in ("analyze", "analyse"):
                return analyze(args)
            if cmd == "price":
                return reply(price_line(args[0]) if args else "Which ticker, sir?")
            if cmd in ("help", "commands"):
                return reply(daytrader_cmds.HELP + "\n\n/analyze TICKER  full AI research desk\n/price TICKER\n"
                             "open youtube | search X | play X on youtube | wikipedia X", False)
            if daytrader_cmds.handle(cmd, args, lambda s: post("jarvis", s, False)):
                return
            return reply("I don't know that command. Try /help.")

        m = re.match(r"^(open|launch|start)\s+(.+)$", low)
        if m:
            return reply(open_target(m.group(2)) or f"I don't have {m.group(2)} on my list, sir.")
        m = re.match(r"^play\s+(.+?)(\s+on\s+youtube)?$", low)
        if m:
            webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(m.group(1)))
            return reply(f"Pulling up {m.group(1)} on YouTube.")
        m = re.match(r"^(search|google)\s+(for\s+)?(.+)$", low)
        if m:
            webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(m.group(3)))
            return reply(f"Searching for {m.group(3)}.")
        if low in ("test voice", "voice test", "can you hear me", "test audio"):
            return reply("Voice check. If you can hear this, sir, my speakers are working.")
        if low in ("time", "what time is it", "what's the time"):
            return reply(dt.datetime.now().strftime("It is %I:%M %p, sir.").replace(" 0", " "))
        if low in ("news", "headlines", "what's the news", "top news", "read the news"):
            hs = get_headlines(5)
            return reply("Top headlines. " + " ... ".join(h.rsplit(" - ", 1)[0] for h in hs))
        if re.search(r"\b(email|emails|inbox|gmail|mail)\b", low) and len(low) < 60:
            g = cached("gmail", 120, gmail)
            if g.get("error"):
                return reply("I can't reach your inbox: " + g["error"])
            top = "; ".join(f"{x['from']}: {x['subject']}" for x in g["latest"][:3])
            return reply(f"You have {g['unread']:,} unread emails. Most recent: {top}")
        if re.search(r"\b(market|nyse)\b.*\b(open|closed)\b|\bis the market open\b", low):
            return reply(nyse()["text"])
        m = re.match(r"^(price of|quote|price)\s+([a-z.\-]{1,10})$", low)
        if m:
            return reply(price_line(m.group(2)))
        m = re.match(r"^(analy[sz]e|analysis of|research)\s+([a-z.\-]{1,10})$", low)
        if m:
            return analyze([m.group(2)])
        m = re.match(r"^(day ?trade|daytrade)\s+([a-z.\-]{1,10})$", low)
        if m:
            post("jarvis", f"Running the day-trading pipeline on {m.group(2).upper()}.", True)
            daytrader_cmds.handle("daytrade", [m.group(2)], lambda s: post("jarvis", s, False))
            return
        if low in ("status", "system status", "diagnostics", "system report"):
            s = system()
            return reply(f"All systems nominal. CPU at {s['cpu']:.0f} percent, memory at {s['ram']:.0f} percent, "
                         f"disk {s['disk']:.0f} percent full" + (f", battery {s['battery']} percent." if s['battery'] else "."))
        # everything else: the language core, with a little live context
        ctx = f"[Local time {dt.datetime.now():%A %d %B %Y %H:%M}]"
        reply(gemini(t, ctx))
    except Exception as exc:  # noqa: BLE001
        reply(f"Something went wrong, sir: {str(exc)[:200]}", False)


def price_line(sym):
    _, out = daytrader_cmds.run("alerts.py", "quote", sym.upper(), timeout=30)
    return out.splitlines()[0] if out else f"No quote for {sym.upper()}."


def analyze(args):
    if not args:
        return post("jarvis", "Which ticker should I analyze, sir?", True)
    sym = args[0].upper()
    if not dashboard_up():
        return post("jarvis", "The TradingAgents desk is offline. Launch it from the dock first, sir.", True)

    def go():
        post("jarvis", f"Convening the research desk on {sym}. This takes a few minutes.", True)
        try:
            r = requests.post(DASHBOARD + "/api/analyze", json={"ticker": sym, "analysts": ["market", "fundamentals"],
                                                                "depth": 1}, timeout=30).json()
            job, last = r["job_id"], None
            for _ in range(180):
                time.sleep(8)
                st = requests.get(f"{DASHBOARD}/api/job/{job}", timeout=30).json()
                if st.get("stage") and st["stage"] != last:
                    last = st["stage"]
                    post("system", f"{sym}: {last}")
                if st.get("status") == "done":
                    res = st["result"]
                    final = (res["reports"].get("final") or "").strip()
                    post("jarvis", f"{sym} verdict: {res['decision']}.", True)
                    post("jarvis", final[:3000], False)
                    return
                if st.get("status") == "error":
                    return post("jarvis", "The analysis failed: " + (st.get("error") or "")[:200], True)
        except Exception as exc:  # noqa: BLE001
            post("jarvis", f"Analysis error: {exc}", False)
    threading.Thread(target=go, daemon=True).start()


# --------------------------------------------------------------------- routes
@app.get("/")
def index():
    return send_from_directory(WEB, "index.html")


@app.get("/web/<path:p>")
def static_files(p):
    return send_from_directory(WEB, p)


@app.get("/api/status")
def api_status():
    return jsonify(system=system(), market=cached("nyse", 60, nyse), dashboard=cached("dash", 20, dashboard_up))


@app.get("/api/panels")
def api_panels():
    which = request.args.get("only")
    out = {}
    jobs = {"weather": (1800, weather), "quotes": (60, quotes), "gmail": (180, gmail),
            "news": (600, lambda: get_headlines(8)), "alerts": (60, alerts_list)}
    for k, (ttl, fn) in jobs.items():
        if not which or which == k:
            out[k] = cached(k, ttl, fn)
    return jsonify(out)


@app.post("/api/ask")
def api_ask():
    text = (request.json or {}).get("text", "").strip()
    if text:
        post("user", text)
        threading.Thread(target=handle, args=(text,), daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/feed")
def api_feed():
    after = int(request.args.get("after", 0))
    with _feed_lock:
        top = _feed[-1]["id"] if _feed else 0
        if after > top:  # the server restarted and its ids began again at 1: resend the new session
            after = 0
        return jsonify([m for m in _feed if m["id"] > after])


@app.post("/api/open")
def api_open():
    name = (request.json or {}).get("target", "")
    msg = open_target(name)
    if msg:
        post("system", msg)
    return jsonify(ok=bool(msg))


@app.post("/api/launch-desk")
def api_launch_desk():
    if dashboard_up():
        return jsonify(ok=True, already=True)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", TRADINGAGENTS_LLM_MAX_RETRIES="8")
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    subprocess.Popen([r"C:\Users\krish\TradingAgents\venv\Scripts\python.exe", r"webapp\app.py"],
                     cwd=r"C:\Users\krish\TradingAgents", env=env,
                     stdout=open(os.path.join(ROOT, "logs", "dashboard.log"), "ab"), stderr=subprocess.STDOUT,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    post("system", "Starting the TradingAgents desk on " + DASHBOARD)
    return jsonify(ok=True)


_tts_cache = {}


@app.get("/api/tts")
def api_tts():
    text = request.args.get("text", "")[:900]
    if not text:
        return Response(status=204)
    if tts._voicestudio_up():  # noqa: SLF001
        try:
            pcm = tts._voicestudio(text)  # noqa: SLF001
            buf = io.BytesIO()
            import wave
            with wave.open(buf, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(tts.SR); w.writeframes(pcm)
            return Response(buf.getvalue(), mimetype="audio/wav")
        except Exception:  # noqa: BLE001
            pass
    if text in _tts_cache:
        return Response(_tts_cache[text], mimetype="audio/mpeg", headers={"Cache-Control": "no-store"})
    import edge_tts

    def stream():
        loop = asyncio.new_event_loop()
        try:
            for attempt in range(3):  # the free edge service drops a request now and then
                gen = edge_tts.Communicate(text, tts.EDGE_VOICE, rate="+8%").stream()
                buf = bytearray()
                try:
                    while True:
                        ch = loop.run_until_complete(gen.__anext__())
                        if ch["type"] == "audio":
                            buf += ch["data"]
                            yield ch["data"]  # start sending the first audio right away
                except StopAsyncIteration:
                    pass
                except Exception as exc:  # noqa: BLE001
                    print("tts attempt", attempt + 1, "failed:", str(exc)[:120])
                    if buf:
                        return  # already partly sent, cannot restart
                    time.sleep(0.3)
                    continue
                if len(buf) > 800:
                    _tts_cache[text] = bytes(buf)
                    if len(_tts_cache) > 80:
                        _tts_cache.pop(next(iter(_tts_cache)))
                return
        finally:
            loop.close()
    return Response(stream(), mimetype="audio/mpeg", headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    import logging

    class _Quiet(logging.Filter):  # the HUD polls these every second; keep the log readable
        def filter(self, rec):
            return not any(x in rec.getMessage() for x in ("/api/feed", "/api/status", "/api/panels", "/api/tts"))
    logging.getLogger("werkzeug").addFilter(_Quiet())
    claude_memory.start_background()
    psutil.cpu_percent(interval=None)
    hour = dt.datetime.now().hour
    greet = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
    post("jarvis", f"{greet}, sir. All systems are online. Click the core or press Space to talk.", True)
    print(f"JARVIS HUD on http://localhost:{PORT}")
    app.run(host="127.0.0.1", port=PORT, threaded=True, debug=False)
