import hashlib
import secrets
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .contracts import Pairing, PairingPending, TvSession


class PairingExpired(Exception):
    pass


class PairingThrottled(Exception):
    pass


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class SQLitePairings:
    def __init__(self, path: Path, *, clock: Callable[[], datetime] | None = None):
        self.path = path
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS pairing (
                    code TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE,
                    expires REAL NOT NULL, approved INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS session (
                    id TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE, expires REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    scope TEXT NOT NULL, subject TEXT NOT NULL, expires REAL NOT NULL,
                    count INTEGER NOT NULL, PRIMARY KEY (scope, subject)
                );
                CREATE TABLE IF NOT EXISTS pairing_account (
                    digest TEXT PRIMARY KEY REFERENCES pairing(digest) ON DELETE CASCADE,
                    account TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS session_account (
                    id TEXT PRIMARY KEY REFERENCES session(id) ON DELETE CASCADE,
                    account TEXT NOT NULL
                );
                DELETE FROM pairing_account WHERE digest NOT IN (SELECT digest FROM pairing);
                DELETE FROM session_account WHERE id NOT IN (SELECT id FROM session);
            """)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    def _attempt(self, scope: str, subject: str, now: float, limit: int, window: int) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM attempts WHERE expires <= ?", (now,))
            count, = db.execute("""
                INSERT INTO attempts(scope, subject, expires, count) VALUES (?, ?, ?, 1)
                ON CONFLICT(scope, subject) DO UPDATE SET count = MIN(count + 1, ?)
                RETURNING count
            """, (scope, subject, now + window, limit + 1)).fetchone()
        if count > limit:
            raise PairingThrottled

    def create(self, client: str) -> Pairing:
        now = self.clock()
        self._attempt("create", client, now.timestamp(), 10, 600)
        expires = now + timedelta(minutes=10)
        device_secret = secrets.token_urlsafe(32)
        with self._connect() as db:
            db.execute("DELETE FROM pairing WHERE expires <= ?", (now.timestamp(),))
            db.execute("DELETE FROM session WHERE expires <= ?", (now.timestamp(),))
            while True:
                code = f"{secrets.randbelow(100_000_000):08d}"
                row = db.execute(
                    "INSERT OR IGNORE INTO pairing(code, digest, expires) VALUES (?, ?, ?) RETURNING code",
                    (code, _hash(device_secret), expires.timestamp()),
                ).fetchone()
                if row is not None:
                    return Pairing(code=code, device_secret=device_secret, expires_at=expires)

    def approve(self, code: str, account: str) -> None:
        now = self.clock().timestamp()
        self._attempt("approve", account, now, 10, 600)
        with self._connect() as db:
            row = db.execute(
                "UPDATE pairing SET approved = 1 WHERE code = ? AND expires > ? AND approved = 0 RETURNING digest",
                (code, now),
            ).fetchone()
            if not row:
                raise PairingExpired
            db.execute("INSERT INTO pairing_account VALUES (?, ?)", (row[0], account))

    def limit_redeem(self, client: str) -> None:
        self._attempt("redeem", client, self.clock().timestamp(), 30, 60)

    def redeem(self, device_secret: str) -> PairingPending | TvSession:
        digest, now = _hash(device_secret), self.clock()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT approved, account FROM pairing LEFT JOIN pairing_account USING(digest)
                WHERE digest = ? AND expires > ?
            """, (digest, now.timestamp())).fetchone()
            if row is None:
                raise PairingExpired
            if not row[0]:
                return PairingPending()
            db.execute("DELETE FROM pairing WHERE digest = ?", (digest,))
            token = secrets.token_urlsafe(32)
            expires = now + timedelta(days=30)
            session_id = secrets.token_urlsafe(18)
            db.execute("INSERT INTO session VALUES (?, ?, ?)", (session_id, _hash(token), expires.timestamp()))
            if row[1] is not None:
                db.execute("INSERT INTO session_account VALUES (?, ?)", (session_id, row[1]))
            return TvSession(token=token, expires_at=expires)

    def session_id(self, token: str) -> str | None:
        identity = self.identity(token)
        return identity[0] if identity else None

    def identity(self, token: str) -> tuple[str, str | None] | None:
        with self._connect() as db:
            return db.execute("""
                SELECT id, account FROM session LEFT JOIN session_account USING(id) WHERE digest = ? AND expires > ?
            """, (_hash(token), self.clock().timestamp())).fetchone()

    def sessions(self) -> list[str]:
        with self._connect() as db:
            rows = db.execute("SELECT id FROM session WHERE expires > ? ORDER BY rowid DESC",
                              (self.clock().timestamp(),))
            return [row[0] for row in rows]

    def revoke(self, session_id: str) -> bool:
        with self._connect() as db:
            return bool(db.execute("DELETE FROM session WHERE id = ?", (session_id,)).rowcount)
