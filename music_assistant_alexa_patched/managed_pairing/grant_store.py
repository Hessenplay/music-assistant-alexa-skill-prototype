"""Single-service durable grant store; no raw capabilities or user data."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import time

if __package__:
    from .pairing import GRANT_TTL, MAX_GRANTS, SCOPE, digest, valid_secret
else:
    from pairing import GRANT_TTL, MAX_GRANTS, SCOPE, digest, valid_secret


class GrantStore:
    def __init__(self, directory, clock=time.time):
        self.clock = clock
        directory = Path(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.is_symlink() or directory.stat().st_mode & 0o077:
            raise PermissionError("Grant directory must be private")
        self.path = directory / "grants.sqlite3"
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            if os.fstat(fd).st_mode & 0o077:
                raise PermissionError("Grant database must be private")
        finally:
            os.close(fd)
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS grants (digest TEXT PRIMARY KEY, grant_id TEXT UNIQUE NOT NULL, expires REAL NOT NULL)")

    def connect(self):
        # Caller closes connections explicitly; the context manager only commits.
        return sqlite3.connect(self.path, timeout=3)

    def issue(self, capability, grant_id):
        now = self.clock()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM grants WHERE expires <= ?", (now,))
            if db.execute("SELECT COUNT(*) FROM grants").fetchone()[0] >= MAX_GRANTS:
                return False
            db.execute("INSERT INTO grants VALUES (?, ?, ?)", (digest(capability), grant_id, now + GRANT_TTL))
            return True

    def allows(self, capability, scope):
        if scope != SCOPE or not valid_secret(capability):
            return False
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM grants WHERE digest = ? AND expires > ?", (digest(capability), self.clock())).fetchone() is not None

    def revoke(self, grant_id):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM grants WHERE grant_id = ?", (grant_id,))
