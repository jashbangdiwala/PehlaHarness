"""Read-only dashboard over the event log.

Run:  python -m viewer.server      then open http://127.0.0.1:8765

Imports only config and the standard library, opens the database read-only,
and never calls a model, so watching it costs nothing.
"""
import json
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import config

HOST = "127.0.0.1"   # this machine only; the log holds raw messages
PORT = 8765
PAGE = Path(__file__).resolve().parent / "index.html"


def connect(path=config.DB_PATH):
    # mode=ro: any write raises. timeout: wait out the bot's commits.
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)


def events_after(conn, after=0, limit=2000):
    rows = conn.execute(
        "SELECT id, ts, kind, domain, payload, parent_id FROM events "
        "WHERE id > ? ORDER BY id LIMIT ?", (after, limit)).fetchall()
    return [{"id": r[0], "ts": r[1], "kind": r[2], "domain": r[3],
             "payload": json.loads(r[4]), "parent_id": r[5]} for r in rows]


def tables(conn, rows=20):
    out = []
    names = [n for (n,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for name in names:
        q = '"' + name.replace('"', '""') + '"'
        cur = conn.execute(f"SELECT * FROM {q} ORDER BY rowid DESC LIMIT ?", (rows,))
        out.append({"name": name,
                    "count": conn.execute(f"SELECT count(*) FROM {q}").fetchone()[0],
                    "columns": [d[0] for d in cur.description],
                    "rows": [list(r) for r in cur.fetchall()]})
    return out


def status():
    root = config.REPO_ROOT
    prompts = {str(p.relative_to(root)): p.read_text()
               for p in sorted(root.glob("agents/*/prompts/*.md"))}
    return {"model": config.MODEL, "max_tokens": config.MAX_TOKENS,
            "context_window": config.CONTEXT_WINDOW,
            "session_idle_minutes": config.SESSION_IDLE_MINUTES,
            "db_path": str(config.DB_PATH), "prompts": prompts}


def route(raw_path, db_path=config.DB_PATH):
    """Return (status, content type, body bytes) for a GET."""
    url = urlparse(raw_path)
    q = parse_qs(url.query)

    def as_json(obj):
        return 200, "application/json", json.dumps(obj).encode()

    if url.path in ("/", "/index.html"):
        return 200, "text/html; charset=utf-8", PAGE.read_bytes()
    if url.path == "/api/status":
        return as_json(status())
    if url.path in ("/api/events", "/api/tables"):
        conn = connect(db_path)
        try:
            if url.path == "/api/events":
                return as_json(events_after(conn, int(q.get("after", ["0"])[0])))
            return as_json(tables(conn))
        finally:
            conn.close()
    return 404, "text/plain", b"not found"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            code, ctype, body = route(self.path)
        except Exception as e:
            code, ctype, body = 500, "text/plain", repr(e).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):   # keep the terminal quiet: one poll a second
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    print(f"viewer on http://{HOST}:{port}  (Ctrl-C to stop)")
    ThreadingHTTPServer((HOST, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
