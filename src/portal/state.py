import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from time import time


def now():
    return int(time())


def audit(db, user, action, repo=None, details=""):
    db.execute(
        "INSERT INTO audit(at,actor,source,action,repo,details) VALUES(?,?,?,?,?,?)",
        (now(), user["username"], user["source"], action, repo, details),
    )


class State:
    def __init__(self):
        root = Path(os.getenv("PORTAL_STATE_DIR", ".portal"))
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
            raise RuntimeError("PORTAL_STATE_DIR requires private ownership and mode 0700")
        self.path = root / "portal.db"
        self.bootstrap = root / "bootstrap.secret"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at INTEGER, actor TEXT, source TEXT,
                    action TEXT, repo TEXT, details TEXT);
                CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, salt BLOB, digest BLOB, role TEXT);
                CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, username TEXT, role TEXT,
                    csrf TEXT, expires INTEGER, source TEXT);
                CREATE TABLE IF NOT EXISTS repos(repo TEXT PRIMARY KEY, mine INTEGER, selected INTEGER);
                CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, repo TEXT, action TEXT, status TEXT,
                    message TEXT, started INTEGER, finished INTEGER);
                CREATE TABLE IF NOT EXISTS cluster_jobs(run_id INTEGER PRIMARY KEY, name TEXT UNIQUE);
                CREATE UNIQUE INDEX IF NOT EXISTS active ON runs(status) WHERE status='running';
            """)
            db.execute(
                "UPDATE runs SET status='failed',message='Service restarted',finished=? "
                "WHERE id NOT IN (SELECT run_id FROM cluster_jobs) AND status='running'",
                (now(),),
            )

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()
