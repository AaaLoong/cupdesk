"""SQLite 工作区。每个事务独占一个短连接，事务内不做网络 I/O。"""

import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

APPLICATION_ID = 0x43555044  # CUPD
SCHEMA_VERSION = 1
IDS = {"copies": "copy_id", "tickets": "ticket_id", "plans": "plan_id", "conversations": "id"}
DDL = (
    """CREATE TABLE records(
        seq INTEGER PRIMARY KEY,
        kind TEXT NOT NULL, uid TEXT NOT NULL, request_id TEXT, body TEXT NOT NULL,
        UNIQUE(kind, uid), UNIQUE(kind, request_id)
    )""",
    "CREATE INDEX by_kind ON records(kind, seq)",
    """CREATE TABLE chats(
        token TEXT PRIMARY KEY, conversation_id TEXT NOT NULL,
        message TEXT NOT NULL, previous TEXT NOT NULL, route TEXT
    )""",
    """CREATE TABLE deliveries(
        plan_id TEXT PRIMARY KEY, owner TEXT, due REAL NOT NULL DEFAULT 0,
        attempts INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX by_due ON deliveries(due)",
    """CREATE TABLE tasks(
        owner TEXT NOT NULL, task_id TEXT NOT NULL, body BLOB NOT NULL,
        PRIMARY KEY(owner, task_id)
    )""",
)


class Conflict(ValueError):
    """记录已被其他操作处理。"""


def is_sqlite(path: Path) -> bool:
    return path.suffix.lower() in (".sqlite3", ".db")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _verify(db):
    if (
        db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
        or db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION
    ):
        raise ValueError("无法识别 Cupdesk 数据库或版本，已停止写入。")


class SQLiteStore:
    def __init__(self, path: Path):
        self.path = path.resolve()
        if not is_sqlite(self.path):
            raise ValueError("SQLite 工作区应使用 .db 或 .sqlite3 后缀。")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 在并发首次启动时，只有取得写锁的进程可以决定是否建表。
        with self.transaction(write=True, initialize=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                if (
                    db.execute("PRAGMA application_id").fetchone()[0]
                    or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
                ):
                    raise ValueError("目标库已包含其他数据。")
                for sql in DDL:
                    db.execute(sql)
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            _verify(db)
        # journal_mode 锁升级可能绕过 busy_timeout，两个进程同时首次打开时重试。
        deadline = time.monotonic() + 10
        while True:
            try:
                with closing(sqlite3.connect(self.path, timeout=10)) as db:
                    if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                        raise RuntimeError("无法启用 SQLite WAL。")
                break
            except sqlite3.OperationalError as exc:
                if (
                    exc.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY
                    or time.monotonic() >= deadline
                ):
                    raise
                time.sleep(0.03)

    @contextmanager
    def transaction(self, *, write=False, initialize=False):
        mode = "rwc" if initialize else "rw"
        with closing(
            sqlite3.connect(
                self.path.as_uri() + "?mode=" + mode, uri=True, timeout=10, isolation_level=None
            )
        ) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                if not initialize:
                    _verify(db)
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def check(self):
        with self.transaction(write=True) as db:
            db.execute("SELECT 1 FROM records LIMIT 1").fetchone()

    @staticmethod
    def _read(db, only=None, requests=None):
        state = {"version": 1, "copies": [], "tickets": [], "plans": [], "report": None}
        before = {}
        if only is None and not requests:
            rows = db.execute("SELECT kind,uid,body FROM records ORDER BY seq DESC")
        else:
            rows = []
            for kind, uid in (only or {}).items():
                query = "SELECT kind,uid,body FROM records WHERE kind=?"
                if uid is None:
                    rows.extend(db.execute(query + " ORDER BY seq DESC", (kind,)))
                else:
                    rows.extend(db.execute(query + " AND uid=?", (kind, uid)))
            for kind, key in (requests or {}).items():
                rows.extend(
                    db.execute(
                        "SELECT kind,uid,body FROM records WHERE kind=? AND request_id=?",
                        (kind, key),
                    )
                )
        for kind, uid, raw in rows:
            before[kind, uid] = raw
            if kind == "report":
                state[kind] = json.loads(raw)
            else:
                state.setdefault(kind, []).append(json.loads(raw))
        return state, before

    @staticmethod
    def _save(db, state, before, requests=None):
        if state.get("version") != 1 or set(state) - {*IDS, "version", "report"}:
            raise ValueError("工作区格式错误。")
        seen = set()
        for kind, key in IDS.items():
            # 最早的记录先插入。普通编辑保留顺序，会话发言后置顶。
            for row in reversed(state.get(kind, [])):
                uid = row.get(key)
                if not isinstance(uid, str) or not uid or (kind, uid) in seen:
                    raise ValueError(f"工作区 {kind} 编号缺失或重复。")
                seen.add((kind, uid))
                raw = encode(row)
                previous = before.pop((kind, uid), None)
                if previous == raw:
                    continue
                if previous and kind == "conversations":
                    db.execute("DELETE FROM records WHERE kind=? AND uid=?", (kind, uid))
                    previous = None
                if previous:
                    db.execute("UPDATE records SET body=? WHERE kind=? AND uid=?", (raw, kind, uid))
                else:
                    request = (
                        row.get("request_id") if kind == "plans" else (requests or {}).get(kind)
                    )
                    db.execute(
                        "INSERT INTO records(kind,uid,request_id,body) VALUES(?,?,?,?)",
                        (kind, uid, request, raw),
                    )
                if kind == "plans":
                    if row.get("delivery") in ("queued", "retry"):
                        db.execute("INSERT OR IGNORE INTO deliveries(plan_id) VALUES(?)", (uid,))
                    else:
                        db.execute("DELETE FROM deliveries WHERE plan_id=?", (uid,))
        if state["report"] is not None:
            raw = encode(state["report"])
            if before.pop(("report", "report"), None) != raw:
                db.execute(
                    """INSERT INTO records(kind,uid,body) VALUES('report','report',?)
                    ON CONFLICT(kind,uid) DO UPDATE SET body=excluded.body""",
                    (raw,),
                )
        for kind, uid in before:
            db.execute("DELETE FROM records WHERE kind=? AND uid=?", (kind, uid))
            if kind == "plans":
                db.execute("DELETE FROM deliveries WHERE plan_id=?", (uid,))

    def snapshot(self, only=None):
        with self.transaction() as db:
            return self._read(db, only)[0]

    def by_request(self, kind, token):
        with self.transaction() as db:
            row = db.execute(
                "SELECT body FROM records WHERE kind=? AND request_id=?", (kind, token)
            ).fetchone()
            return json.loads(row[0]) if row else None

    def update(self, change, *, only=None, requests=None):
        with self.transaction(write=True) as db:
            state, before = self._read(db, only, requests)
            result = change(state)
            self._save(db, state, before, requests)
            return result

    def start_chat(self, token, supplied_id, message):
        # 保留首次请求的上下文。进程在写入分支结果后退出，重放仍能找到原会话。
        with self.transaction(write=True) as db:
            receipt = db.execute(
                "SELECT conversation_id,message,previous FROM chats WHERE token=?", (token,)
            ).fetchone()
            if receipt:
                thread_id, original, previous = receipt
                if original != message or (supplied_id and thread_id != supplied_id):
                    raise Conflict("该请求编号已用于其他消息。")
            else:
                thread_id = supplied_id or str(uuid4())
            sessions = self._read(db, {"conversations": thread_id})[0].get("conversations", [])
            turns = sessions[0]["turns"] if sessions else []
            if receipt:
                old = next((turn for turn in turns if turn["id"] == token), None)
                return thread_id, json.loads(previous), old
            if supplied_id and not sessions:
                raise KeyError("会话不存在")
            prior = turns[-1]["context"] if turns else {}
            db.execute(
                "INSERT INTO chats VALUES(?,?,?,?,NULL)", (token, thread_id, message, encode(prior))
            )
            return thread_id, prior, None

    def chat_route(self, token, decision=None):
        # 首次分类后固定实际执行的业务分支，避免重试时模型重新分类产生额外写入。
        with self.transaction(write=decision is not None) as db:
            if decision is not None:
                db.execute(
                    "UPDATE chats SET route=? WHERE token=? AND route IS NULL",
                    (encode(decision), token),
                )
            raw = db.execute("SELECT route FROM chats WHERE token=?", (token,)).fetchone()[0]
            return json.loads(raw) if raw else None

    def due(self, limit):
        with self.transaction() as db:
            return [
                row[0]
                for row in db.execute(
                    "SELECT plan_id FROM deliveries WHERE due<=? ORDER BY due,rowid LIMIT ?",
                    (time.time(), limit),
                )
            ]

    def claim(self, plan_id, *, scheduled):
        with self.transaction(write=True) as db:
            plans = self._read(db, {"plans": plan_id})[0]["plans"]
            if not plans:
                raise KeyError("方案不存在")
            owner = uuid4().hex
            now = time.time()
            # 手动重试可跳过退避，不能抢占仍有效的发送者。租期大于发送超时。
            changed = db.execute(
                """UPDATE deliveries SET owner=?,due=?,attempts=attempts+1
                WHERE plan_id=? AND (due<=? OR (owner IS NULL AND ?))""",
                (owner, now + 60, plan_id, now, not scheduled),
            ).rowcount
            return plans[0], owner if changed else None

    def finish(self, plan_id, owner, status):
        with self.transaction(write=True) as db:
            state, before = self._read(db, {"plans": plan_id})
            plan = state["plans"][0]
            job = db.execute(
                "SELECT attempts FROM deliveries WHERE plan_id=? AND owner=?", (plan_id, owner)
            ).fetchone()
            if job:
                if status == "retry":
                    delay = min(3600, 15 * 2 ** min(job[0] - 1, 8))
                    db.execute(
                        "UPDATE deliveries SET owner=NULL,due=? WHERE plan_id=?",
                        (time.time() + delay, plan_id),
                    )
                plan["delivery"] = status
                self._save(db, state, before)
            return plan


def import_json(source: Path, destination: Path) -> None:
    """一次性导入 v1 JSON，不覆盖已有业务数据，任一记录失败则整体回滚。"""
    state = json.loads(Path(source).read_text("utf-8-sig"))
    if (
        not isinstance(state, dict)
        or type(state.get("version")) is not int
        or state["version"] != 1
        or "report" not in state
        or any(not isinstance(state.get(k), list) for k in ("copies", "tickets", "plans"))
        or not isinstance(state.get("conversations", []), list)
    ):
        raise ValueError("工作区格式或版本不正确。")
    from .workspace import Report

    if state["report"] is not None:
        Report.model_validate(state["report"])
    store = SQLiteStore(Path(destination))
    with store.transaction(write=True) as db:
        if any(
            db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
            for table in ("records", "tasks", "chats", "deliveries")
        ):
            raise ValueError("只能导入到空工作区。")
        try:
            store._save(db, state, {})
            for thread in state.get("conversations", []):
                previous = {}
                for turn in thread["turns"]:
                    db.execute(
                        "INSERT INTO chats VALUES(?,?,?,?,NULL)",
                        (turn["id"], thread["id"], turn["message"], encode(previous)),
                    )
                    previous = turn["context"]
        except (KeyError, TypeError, AttributeError, sqlite3.IntegrityError) as exc:
            raise ValueError("工作区包含缺失或重复的记录。") from exc


def backup_sqlite(source: Path, destination: Path) -> None:
    """使用 SQLite 在线备份 API，可包含尚未 checkpoint 的 WAL 页。"""
    source, destination = Path(source), Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    ) as db:
        _verify(db)
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            with closing(sqlite3.connect(destination)) as target:
                db.backup(target, pages=256)
                _verify(target)
                if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise RuntimeError("备份完整性校验失败。")
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
