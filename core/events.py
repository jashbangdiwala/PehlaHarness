import sqlite3, json, time

from config import DB_PATH

def create_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS events(
      id INTEGER PRIMARY KEY, ts REAL, kind TEXT,
      domain TEXT, payload TEXT, parent_id INTEGER)""")

db = sqlite3.connect(DB_PATH)
create_table(db)

def log(kind, payload, domain="core", parent_id=None):
    cur = db.execute(
        "INSERT INTO events(ts,kind,domain,payload,parent_id) VALUES(?,?,?,?,?)",
        (time.time(), kind, domain, json.dumps(payload), parent_id))
    db.commit()
    return cur.lastrowid

def _row(r):
    return {"id": r[0], "ts": r[1], "kind": r[2], "domain": r[3],
            "payload": json.loads(r[4]), "parent_id": r[5]}

COLUMNS = "SELECT id, ts, kind, domain, payload, parent_id FROM events"

def latest(domain, kind=None):
    """The newest event in this domain (of this kind, if given), or None."""
    if kind is None:
        r = db.execute(f"{COLUMNS} WHERE domain = ? ORDER BY id DESC LIMIT 1",
                       (domain,)).fetchone()
    else:
        r = db.execute(f"{COLUMNS} WHERE domain = ? AND kind = ? ORDER BY id DESC LIMIT 1",
                       (domain, kind)).fetchone()
    return _row(r) if r else None

def after(domain, after_id, kinds):
    """Every event of these kinds in this domain with id > after_id, oldest first."""
    marks = ",".join("?" * len(kinds))
    rows = db.execute(
        f"{COLUMNS} WHERE domain = ? AND id > ? AND kind IN ({marks}) ORDER BY id",
        (domain, after_id, *kinds)).fetchall()
    return [_row(r) for r in rows]
