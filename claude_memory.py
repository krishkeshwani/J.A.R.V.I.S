"""JARVIS memory bridge: read-only access to Claude's memory notes and chat history.

Sources are plugins (Claude and Codex). ClaudeSource reads ~/.claude/projects/*/memory/*.md and the session
transcripts (*.jsonl). Add CodexSource later without touching the rest.
Everything is indexed into a local SQLite FTS5 file (memory_index.db) so a search is instant.
Nothing is ever written back into Claude's folders.
"""
import glob
import json
import os
import re
import sqlite3
import threading
import time

HOME = os.path.expanduser("~")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory_index.db")
_lock = threading.Lock()


def _chunks(text, size=1400):
    text = text.strip()
    while text:
        cut = text[:size]
        if len(text) > size:
            k = max(cut.rfind("\n"), cut.rfind(". "))
            cut = cut[:k + 1] if k > size // 2 else cut
        yield cut.strip()
        text = text[len(cut):].strip()


class ClaudeSource:
    name = "claude"
    root = os.path.join(HOME, ".claude", "projects")

    def files(self):
        yield from glob.glob(os.path.join(self.root, "*", "memory", "*.md"))
        yield from glob.glob(os.path.join(self.root, "*", "*.jsonl"))

    def read(self, path):
        """Yield (kind, when, text) records from one file."""
        project = os.path.basename(os.path.dirname(os.path.dirname(path) if path.endswith(".md") else path))
        if path.endswith(".md"):
            with open(path, encoding="utf-8", errors="replace") as f:
                body = f.read()
            for c in _chunks(body):
                yield "memory", os.path.basename(path), c
            return
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get("type") not in ("user", "assistant") or j.get("isSidechain"):
                    continue
                msg = j.get("message") or {}
                c = msg.get("content")
                if isinstance(c, list):
                    c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
                if not isinstance(c, str) or len(c) < 12 or c.startswith("<") or "tool_use_id" in c[:80]:
                    continue
                who = "Krish" if j["type"] == "user" else "Claude"
                yield "chat", (j.get("timestamp") or "")[:10] + " " + project, f"{who}: {c[:1500]}"


class CodexSource:
    """OpenAI Codex sessions: ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl (chat text only)."""
    name = "codex"
    root = os.path.join(HOME, ".codex", "sessions")

    def files(self):
        yield from glob.glob(os.path.join(self.root, "**", "rollout-*.jsonl"), recursive=True)

    def read(self, path):
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                pl = j.get("payload") or {}
                if j.get("type") != "response_item" or pl.get("type") != "message" or pl.get("role") not in ("user", "assistant"):
                    continue
                text = " ".join(b.get("text", "") for b in pl.get("content", []) if isinstance(b, dict))
                if len(text) < 12 or text.lstrip().startswith("<") or "[external_agent_tool_call" in text:
                    continue
                who = "Krish" if pl["role"] == "user" else "Codex"
                yield "chat", "codex " + (j.get("timestamp") or "")[:10], f"{who}: {text[:1500]}"


SOURCES = [ClaudeSource(), CodexSource()]


def _db():
    con = sqlite3.connect(DB, check_same_thread=False)
    con.execute("CREATE TABLE IF NOT EXISTS seen(path TEXT PRIMARY KEY, sig TEXT)")
    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS mem USING fts5(src, kind, tag, text, path UNINDEXED, tokenize='porter')")
    return con


def sync():
    """Index new or changed files. Cheap to call often."""
    added = 0
    with _lock:
        con = _db()
        for s in SOURCES:
            for p in s.files():
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                sig = f"{st.st_size}:{int(st.st_mtime)}"
                row = con.execute("SELECT sig FROM seen WHERE path=?", (p,)).fetchone()
                if row and row[0] == sig:
                    continue
                con.execute("DELETE FROM mem WHERE path=?", (p,))
                try:
                    for kind, tag, text in s.read(p):
                        con.execute("INSERT INTO mem(src,kind,tag,text,path) VALUES(?,?,?,?,?)", (s.name, kind, tag, text, p))
                        added += 1
                except Exception as exc:  # noqa: BLE001
                    print("memory sync skipped", p, exc)
                con.execute("INSERT OR REPLACE INTO seen VALUES(?,?)", (p, sig))
        con.commit()
        con.close()
    return added


def search(query, k=5, kind=None):
    words = [w for w in re.findall(r"[A-Za-z0-9_]{3,}", query.lower()) if w not in _STOP][:12]
    if not words:
        return []
    q = " OR ".join(f'"{w}"' for w in words)
    if kind:
        q = f"kind:{kind} AND ({q})"
    with _lock:
        con = _db()
        try:
            rows = con.execute("SELECT kind, tag, text FROM mem WHERE mem MATCH ? ORDER BY bm25(mem) LIMIT ?",
                               (q, k)).fetchall()
        except sqlite3.OperationalError:
            rows = []
        con.close()
    return [{"kind": r[0], "tag": r[1], "text": r[2]} for r in rows]


def stats():
    with _lock:
        con = _db()
        rows = con.execute("SELECT src, kind, COUNT(*) FROM mem GROUP BY 1,2").fetchall()
        con.close()
    return rows


def summary():
    d = {(a, b): n for a, b, n in stats()}
    return (f"Claude: {d.get(('claude','memory'),0)} memory notes and {d.get('claude','chat') if False else d.get(('claude','chat'),0)} chat messages. "
            f"Codex: {d.get(('codex','chat'),0)} chat messages.")


def profile(max_chars=2500):
    """The always-on summary: Claude's MEMORY.md indexes plus the notes they point at."""
    out = []
    for p in glob.glob(os.path.join(HOME, ".claude", "projects", "*", "memory", "MEMORY.md")):
        try:
            out.append(open(p, encoding="utf-8", errors="replace").read().strip())
        except OSError:
            pass
    return "\n".join(out)[:max_chars]


def context_for(text, max_chars=6000):
    """Block for the model prompt. Curated memory notes come first and are authoritative;
    raw chat lines are only supporting colour (they can contain ideas that were later rejected)."""
    notes = search(text, 3, kind="memory")
    chats = search(text, 3, kind="chat")
    parts = ["MEMORY INDEX STATUS (real, you are connected): " + summary()]
    prof = profile()
    if prof:
        parts.append("WHAT CLAUDE REMEMBERS ABOUT KRISH (index):\n" + prof[:1800])
    if notes:
        parts.append("MEMORY NOTES (authoritative, these are the current facts):\n"
                     + "\n---\n".join(f"[{h['tag']}] {h['text']}" for h in notes))
    if chats:
        parts.append("OLDER CHAT LINES (may be outdated; never let them override the notes):\n"
                     + "\n---\n".join(f"[{h['tag']}] {h['text'][:600]}" for h in chats))
    parts.append("If none of this answers the question, say you are not sure rather than guessing.")
    return ("\n\n".join(parts))[:max_chars]


_STOP = set("the and for are but not you your what when where how why who can could would should this that with have has had was were "
            "from they them then than into about just like tell me jarvis please give show open play".split())


def start_background(every=300):
    def loop():
        while True:
            try:
                sync()
            except Exception as exc:  # noqa: BLE001
                print("memory sync error:", exc)
            time.sleep(every)
    threading.Thread(target=loop, daemon=True).start()


if __name__ == "__main__":
    import sys
    t = time.time()
    print("indexed", sync(), "records in %.1fs" % (time.time() - t))
    for h in search(" ".join(sys.argv[1:]) or "margin club voice", 5):
        print(f"\n[{h['kind']} {h['tag']}]\n{h['text'][:300]}")
