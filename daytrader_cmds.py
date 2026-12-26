"""Day-trading desk for JARVIS: Telegram commands around the trader-* skill scripts.

All scripts live in ./daytrader (standard library only) and share state in ./trader
(watchlist.json, entry.json, plan.json, orders.json, config.json ...).
Nothing here ever places an order. Research / simulation only.
"""
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
DT = os.path.join(ROOT, "daytrader")
PY = sys.executable

HELP = (
    "📈 Day-trading desk (research only, never places orders)\n\n"
    "/daytrade TICKER  full pipeline: entry → stop/target → 10k replays → size → risk\n"
    "/scan [daily|orb] [TICKERS]  find setups (default: orb in market hours)\n"
    "/news [TICKERS]  breaking headlines + SEC 8-Ks\n"
    "/entry TICKER  opening-range breakout check\n"
    "/plan  stop + target from the last entry\n"
    "/odds  Time Machine: 10,000 replays of the plan\n"
    "/size  shares for your budget / max loss\n"
    "/risk  check the order against your rules\n"
    "/earnings TICKER  quarterly numbers from SEC\n"
    "/pelosi  new Congress stock-trade filings\n"
    "/clock  is the NYSE open?\n"
    "/quote TICKER [TICKER..]  delayed quotes\n"
    "/alert TICKER above|below PRICE   or  /alert TICKER pct 3\n"
    "/alerts  list alerts (they ring here automatically)\n"
    "Rules (budget, max loss…) live in trader/config.json"
)


def run(script, *args, timeout=600):
    """Run a daytrader script from the JARVIS folder; return its text output."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        p = subprocess.run([PY, os.path.join(DT, script), *args], cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (p.stdout or "") + (("\n" + p.stderr) if p.stderr.strip() else "")
        return p.returncode, out.strip() or "(no output)"
    except subprocess.TimeoutExpired:
        return 124, f"{script} timed out after {timeout}s"


def _up(args):
    return [a.upper() for a in args]


def handle(cmd, args, reply):
    """Return True if cmd was a day-trading command. reply(text) sends plain text."""
    def bg(fn):
        threading.Thread(target=fn, daemon=True).start()

    if cmd in ("day", "dayhelp", "desk"):
        reply(HELP)
    elif cmd == "clock":
        reply(run("alerts.py", "clock")[1])
    elif cmd == "quote":
        if not args:
            return reply("Usage: /quote TSLA [NVDA ...]") or True
        reply(run("alerts.py", "quote", *_up(args), "--write")[1])
    elif cmd == "scan":
        mode = args[0].lower() if args and args[0].lower() in ("daily", "orb") else None
        rest = _up(args[1:] if mode else args)
        if not mode:
            clock = run("alerts.py", "clock")[1]
            mode = "orb" if "OPEN" in clock and "CLOSED" not in clock else "daily"
        extra = ["--symbols", ",".join(rest)] if rest else []

        def go():
            reply(f"🔭 Running {mode} scan{' on ' + ','.join(rest) if rest else ' on the whole market'}… "
                  "(whole-market scans can take 10+ minutes)")
            reply(run("scan.py", mode, *extra, timeout=3600)[1])
        bg(go)
    elif cmd == "news":
        def go():
            a = ["--tickers", *_up(args)] if args else []
            reply(run("news.py", *a, timeout=300)[1])
        bg(go)
    elif cmd == "entry":
        if not args:
            return reply("Usage: /entry TSLA") or True
        reply(run("entry.py", "check", args[0].upper(), "--write")[1])
    elif cmd == "plan":
        a = ["--write"] + (["--symbol", args[0].upper()] if args else [])
        reply(run("exit.py", "plan", *a)[1])
    elif cmd == "odds":
        def go():
            reply("⏳ Running 10,000 replays…")
            reply(run("timemachine.py", "run", "--write", timeout=900)[1])
        bg(go)
    elif cmd == "size":
        reply(run("size.py", "--write")[1])
    elif cmd == "risk":
        reply(run("check.py")[1])
    elif cmd == "earnings":
        if not args:
            return reply("Usage: /earnings AAPL") or True
        bg(lambda: reply(run("facts.py", *_up(args), timeout=300)[1]))
    elif cmd == "pelosi":
        bg(lambda: reply(run("ptr.py", "new", timeout=300)[1]))
    elif cmd == "alert":
        if len(args) < 3:
            return reply("Usage: /alert TSLA above 400  |  /alert TSLA below 350  |  /alert TSLA pct 3") or True
        sym, kind, val = args[0].upper(), args[1].lower(), args[2]
        flag = {"above": "--above", "target": "--target", "below": "--below", "stop": "--stop", "pct": "--pct"}.get(kind)
        if not flag:
            return reply("Kind must be above, below, target, stop or pct.") or True
        reply(run("alerts.py", "add", "--symbol", sym, flag, val)[1])
    elif cmd == "alerts":
        reply(run("alerts.py", "list")[1])
    elif cmd == "daytrade":
        if not args:
            return reply("Usage: /daytrade TSLA") or True
        sym = args[0].upper()

        def go():
            code, out = run("entry.py", "check", sym, "--write")
            reply("1️⃣ ENTRY\n" + out)
            if code != 0:
                return reply("No entry trigger yet, so I stopped here. Try /entry " + sym + " again later.")
            for title, script, a, t in (("2️⃣ STOP & TARGET", "exit.py", ["plan", "--write"], 120),
                                        ("3️⃣ TIME MACHINE", "timemachine.py", ["run", "--write"], 900),
                                        ("4️⃣ SIZE", "size.py", ["--write"], 120),
                                        ("5️⃣ RISK CHECK", "check.py", [], 120)):
                code, out = run(script, *a, timeout=t)
                reply(title + "\n" + out)
                if code not in (0, 1) and script != "check.py":
                    return reply("Stopped: that step failed.")
            reply("Done. Nothing was ordered: this is research only.")
        bg(go)
    else:
        return False
    return True


def alert_loop(reply, every=60):
    """Ring price alerts on Telegram. alerts.py check prints only what hit, once."""
    while True:
        try:
            code, out = run("alerts.py", "check", timeout=120)
            if code == 0 and out and out != "(no output)":
                reply("🔔 " + out)
        except Exception as exc:  # keep the loop alive
            print("alert loop:", exc)
        time.sleep(every)
