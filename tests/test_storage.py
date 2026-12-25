"""SQLite 文件迁移、在线备份和跨进程事务验收。"""

import json
import sqlite3
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from cupdesk.storage import backup_sqlite, import_json
from cupdesk.workspace import Conflict, Workspace


def workspace(path):
    source = Path(__file__).resolve().parents[1] / "examples" / "cup-450.json"
    return Workspace(path, json.loads(source.read_text("utf-8")))


def write_from_process(path, number):
    ws = workspace(path)
    ws.append("tickets", {"ticket_id": str(number)})
    try:
        ws.decide("PLAN-1", "approved", str(number))
    except Conflict:
        return None
    return str(number)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "杯子 & #.sqlite3"

    def test_processes_cannot_lose_updates_or_review_twice(self):
        ws = workspace(self.path)
        ws.append("plans", {"plan_id": "PLAN-1", "status": "pending_review", "delivery": "ready"})
        with ProcessPoolExecutor(max_workers=3) as pool:
            winners = list(pool.map(write_from_process, [self.path] * 12, range(12)))
        state = ws.snapshot()
        self.assertCountEqual([t["ticket_id"] for t in state["tickets"]], map(str, range(12)))
        self.assertEqual([w for w in winners if w], [state["plans"][0]["decision_note"]])

    def test_concurrent_database_creation(self):
        with ThreadPoolExecutor(8) as pool:
            opened = list(pool.map(workspace, [self.path] * 16))
        for ws in opened:
            ws.check()

    def test_import_backup_and_replay(self):
        source = self.root / "old.json"
        ws = workspace(source)
        ws.append("copies", {"copy_id": "old"})
        ws.append("copies", {"copy_id": "new"})
        turn = {"id": str(uuid4()), "message": "你好", "context": {}}
        thread = {"id": str(uuid4()), "title": "你好", "turns": [turn]}
        ws.update(lambda data: data.update(conversations=[thread]))
        archived = source.read_bytes()
        import_json(source, self.path)
        self.assertEqual(archived, source.read_bytes())
        db = workspace(self.path)
        self.assertEqual(db.snapshot(), ws.snapshot())
        with self.assertRaises(ValueError):
            import_json(source, self.path)
        self.assertEqual(db.store.start_chat(turn["id"], None, "你好")[2], turn)
        target = self.root / "copy.db"
        with closing(sqlite3.connect(self.path)) as reader:
            self.assertEqual(reader.execute("PRAGMA journal_mode").fetchone(), ("wal",))
            reader.execute("BEGIN")
            reader.execute("SELECT * FROM records").fetchall()
            db.append("tickets", {"ticket_id": "in-wal"})
            backup_sqlite(self.path, target)
        self.assertEqual(workspace(target).snapshot(), db.snapshot())
        with self.assertRaises(FileExistsError):
            backup_sqlite(self.path, target)

    def test_invalid_import_and_write_rollback(self):
        source = self.root / "bad.json"
        ws = workspace(source)
        ws.append("copies", {"copy_id": "old"})
        ws.append("copies", {"copy_id": "old"})
        with self.assertRaises(ValueError):
            import_json(source, self.path)
        db = workspace(self.path)
        self.assertEqual(db.snapshot()["copies"], [])
        db.append("copies", {"copy_id": "before"})

        def bad_change(state):
            state["copies"][0]["label"] = "must roll back"
            state["tickets"].append({"ticket_id": "bad", "metric": float("nan")})

        with self.assertRaises(ValueError):
            db.update(bad_change)
        self.assertEqual(db.snapshot()["copies"], [{"copy_id": "before"}])
        db.check()
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("PRAGMA user_version=99")
        with self.assertRaises(ValueError):
            workspace(self.path)
        with self.assertRaises(ValueError):
            db.check()

    def test_unrelated_database_is_never_adopted(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("CREATE TABLE another_project(id INTEGER PRIMARY KEY)")
        with self.assertRaises(ValueError):
            workspace(self.path)
