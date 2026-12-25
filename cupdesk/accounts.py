"""一个运营团队共用业务数据，每个登录会话都有独立的可撤销凭证。"""

import hashlib
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from .workspace import Conflict

HASH = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
DUMMY = HASH.hash(secrets.token_urlsafe(32))
SESSION_SECONDS = 8 * 3600
COOKIE = "__Host-cupdesk"
ROLES = ("admin", "operator", "reviewer")


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


def username(value: str):
    name = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,39}", name):
        raise ValueError("账号需为 3 至 40 位英文、数字、点、下划线或短横线。")
    return name


def password_hash(value: str):
    if not 14 <= len(value) <= 128 or len(value.strip()) < 14:
        raise ValueError("密码需为 14 至 128 个字符。")
    return HASH.hash(value)


class Accounts:
    def __init__(self, root: Path):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = root / "control.sqlite3"
        with self.db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS users (
                    name TEXT PRIMARY KEY, password TEXT NOT NULL,
                    role TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY, name TEXT NOT NULL REFERENCES users(name),
                    expires INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS session_owner ON sessions(name);
                CREATE TABLE IF NOT EXISTS attempts (
                    name TEXT NOT NULL, created INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS attempts_time ON attempts(created);
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, actor TEXT NOT NULL, event_time INTEGER NOT NULL,
                    method TEXT NOT NULL, path TEXT NOT NULL, sku TEXT NOT NULL,
                    status INTEGER NOT NULL, request_id TEXT NOT NULL
                );
            """)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def add(self, name, password, role):
        if role not in ROLES:
            raise ValueError("未知角色。")
        name = username(name)
        value = password_hash(password)
        with self.db() as db:
            try:
                db.execute(
                    "INSERT INTO users(name,password,role) VALUES(?,?,?)", (name, value, role)
                )
            except sqlite3.IntegrityError as e:
                raise Conflict("该账号已存在。") from e

    def ready(self):
        with self.db() as db:
            return bool(
                db.execute("SELECT 1 FROM users WHERE enabled=1 AND role='admin'").fetchone()
            )

    def login(self, name, password):
        name = name.strip().lower()
        with self.db() as db:
            db.execute("DELETE FROM attempts WHERE created<=?", (int(time.time()) - 300,))
            count, total = db.execute(
                "SELECT sum(name=?),count(*) FROM attempts", (name,)
            ).fetchone()
            if total >= 60 or (count or 0) >= 6:
                raise BlockingIOError("尝试过多")
            db.execute("INSERT INTO attempts VALUES(?,?)", (name, int(time.time())))
        with self.db() as db:
            row = db.execute(
                "SELECT password FROM users WHERE name=? AND enabled=1", (name,)
            ).fetchone()
            try:
                HASH.verify(row[0] if row else DUMMY, password)
            except VerificationError:
                return None
            if not row:
                return None
            now = int(time.time())
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute("DELETE FROM attempts WHERE name=?", (name,))
            changed = db.execute(
                """
                INSERT INTO sessions(token,name,expires)
                SELECT ?,name,? FROM users WHERE name=? AND password=? AND enabled=1
            """,
                (digest(token), now + SESSION_SECONDS, name, row[0]),
            )
            return token if changed.rowcount else None

    def session(self, token):
        if not token or len(token) != 43:
            return None
        with self.db() as db:
            row = db.execute(
                """
                SELECT u.name AS username, u.role, s.expires FROM sessions s
                JOIN users u USING(name) WHERE s.token=? AND s.expires>? AND u.enabled=1
            """,
                (digest(token), int(time.time())),
            ).fetchone()
            return dict(row) if row else None

    def logout(self, token):
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE token=?", (digest(token),))

    def users(self):
        with self.db() as db:
            return [
                dict(r)
                for r in db.execute("SELECT name AS username,role,enabled FROM users ORDER BY name")
            ]

    def enable(self, name, enabled):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("UPDATE users SET enabled=? WHERE name=?", (enabled, name)).rowcount:
                raise KeyError(name)
            if not db.execute("SELECT 1 FROM users WHERE role='admin' AND enabled=1").fetchone():
                raise Conflict("需保留可用的管理员。")
            db.execute("DELETE FROM sessions WHERE name=?", (name,))

    def change_password(self, name, old, new):
        with self.db() as db:
            row = db.execute("SELECT password FROM users WHERE name=?", (name,)).fetchone()
            if not row:
                raise KeyError(name)
            if old is not None:
                try:
                    HASH.verify(row[0], old)
                except VerificationError as e:
                    raise ValueError("原密码错误。") from e
            if not db.execute(
                "UPDATE users SET password=? WHERE name=? AND password=?",
                (password_hash(new), name, row[0]),
            ).rowcount:
                raise Conflict("账号已修改，请重新登录。")
            db.execute("DELETE FROM sessions WHERE name=?", (name,))
            db.execute("DELETE FROM attempts WHERE name=?", (name,))

    def record(self, actor, method, path, sku, status, request_id):
        with self.db() as db:
            db.execute(
                "INSERT INTO audit(actor,event_time,method,path,sku,status,request_id) VALUES(?,?,?,?,?,?,?)",
                (actor, int(time.time()), method, path, sku, status, request_id),
            )
            db.execute("DELETE FROM audit WHERE id <= last_insert_rowid()-50000")

    def events(self, before):
        with self.db() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM audit WHERE id<? ORDER BY id DESC LIMIT 100", (before,)
                )
            ]
