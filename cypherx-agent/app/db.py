import sqlite3, json
from contextlib import contextmanager
from pathlib import Path
from .config import WORK_DIR

DB_PATH = Path(WORK_DIR) / "incidents.sqlite3"

@contextmanager
def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=10000")
    try:
        with c:
            yield c
    finally:
        c.close()

def init_db():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute('''CREATE TABLE IF NOT EXISTS incidents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            status TEXT NOT NULL,
            endpoint TEXT,
            error_message TEXT,
            root_cause TEXT,
            confidence INTEGER,
            pr_url TEXT,
            deploy_result TEXT,
            detail TEXT
        )''')
        for name in ("patch", "test_output"):
            if name not in [r[1] for r in c.execute("PRAGMA table_info(incidents)")]:
                c.execute(f"ALTER TABLE incidents ADD COLUMN {name} TEXT")
        c.execute("CREATE TABLE IF NOT EXISTS timeline (incident_id INTEGER, status TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP)")
        c.commit()

def create(event):
    with db() as c:
        cur = c.execute("INSERT INTO incidents(status,endpoint,error_message,detail) VALUES(?,?,?,?)",
                        ("received", event.get("endpoint"), event.get("error_message"), json.dumps(event)))
        c.commit()
        return cur.lastrowid

def update(i, status, **fields):
    allowed = {"root_cause", "confidence", "pr_url", "deploy_result", "patch", "test_output"}
    fields = {k:v for k,v in fields.items() if k in allowed}
    assignments = ["status=?"] + [f"{k}=?" for k in fields]
    values = [status] + list(fields.values()) + [i]
    with db() as c:
        c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,?)", (i,status))
        c.execute(f"UPDATE incidents SET {','.join(assignments)} WHERE id=?", values)
        c.commit()

def all_incidents():
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM incidents ORDER BY id DESC").fetchall()]

def one(i):
    with db() as c:
        r = c.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone()
        return dict(r) if r else None
