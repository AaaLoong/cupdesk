"""真实工作区在线备份、独立恢复与误覆盖保护。"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cupdesk.accounts import Accounts
from cupdesk.catalog import Catalog, Product
from cupdesk.maintenance import backup, restore
from cupdesk.workspace import Workspace


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        self.live = base / "live"
        self.archives = base / "backups"
        self.target = base / "restored"
        self.accounts = Accounts(self.live)
        self.catalog = Catalog(self.live, self.accounts, "https://shop.example.test", {})
        self.ws = self.catalog.apps["CUP-450"].state.workspace
        self.ws.append("copies", {"copy_id": "COPY-1", "status": "candidate"})

    def command(self, *options):
        run = subprocess.run(
            [sys.executable, "-m", "cupdesk.maintenance", *map(str, options)],
            check=False,
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            encoding="utf-8",
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return Path(run.stdout.strip())

    def test_cli_online_backup_then_isolated_restore(self):
        password = "test-credentials-only"
        self.accounts.add("admin", password, "admin")
        product = Product(
            sku="CUP-600", name="马克杯", capacity_ml=600, daily_limit=70, confirm_care=True
        )
        self.catalog.add(product)
        other = self.catalog.apps[product.sku].state.workspace
        (self.live / ".env").write_text("secret", encoding="utf-8")
        # 模拟另一笔新 SKU 事务尚未登记的库，不得混入控制库快照。
        Workspace(self.live / "CUP-900.sqlite3", product.materialize())
        with self.accounts.db() as reader, self.ws.store.transaction() as snapshot:
            reader.execute("BEGIN")
            reader.execute("SELECT * FROM sessions").fetchall()
            snapshot.execute("SELECT * FROM records").fetchall()
            token = self.accounts.login("admin", password)
            self.accounts.record("admin", "POST", "/api/plans", "CUP-450", 200, "request")
            self.ws.append("tickets", {"ticket_id": "CS-1", "status": "needs_human_review"})
            other.append("copies", {"copy_id": "COPY-2", "status": "candidate"})
            version = self.command(
                "backup", "--data", self.live, "--output", self.archives, "--keep", 14
            )
        self.assertEqual(
            {file.name for file in version.iterdir()},
            {"manifest.json", "control.sqlite3", "CUP-450.sqlite3", "CUP-600.sqlite3"},
        )
        if os.name == "posix":
            self.assertEqual(version.stat().st_mode & 0o777, 0o700)
            for item in version.iterdir():
                self.assertEqual(item.stat().st_mode & 0o777, 0o600)
        before = self.ws.snapshot()
        self.ws.resolve("CS-1", "later")
        self.target.mkdir()
        self.assertEqual(
            self.command("restore", "--source", version, "--data", self.target), self.target
        )
        self.assertIsNotNone(self.accounts.session(token))
        restored = Accounts(self.target)
        self.assertIsNone(restored.session(token))
        self.assertEqual(restored.events(1000), self.accounts.events(1000))
        self.assertIsNotNone(restored.login("admin", password))
        workspaces = Catalog(self.target, restored, "https://shop.example.test", {}).apps
        self.assertEqual(workspaces["CUP-450"].state.workspace.snapshot(), before)
        self.assertEqual(workspaces["CUP-600"].state.workspace.snapshot(), other.snapshot())

    def test_reject_corrupt_files_or_missing_product(self):
        version = backup(self.live, self.archives)
        product = version / "CUP-450.sqlite3"
        with product.open("ab") as stream:
            stream.write(b"changed")
        with self.assertRaises(ValueError):
            restore(version, self.target)
        self.assertFalse(self.target.exists())
        version = backup(self.live, self.archives)
        manifest = version / "manifest.json"
        data = json.loads(manifest.read_text("utf-8"))
        data["files"]["CUP-999.sqlite3"] = data["files"].pop("CUP-450.sqlite3")
        (version / "CUP-450.sqlite3").rename(version / "CUP-999.sqlite3")
        manifest.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "商品登记"):
            restore(version, self.target)
        self.assertFalse(self.target.exists())

    def test_path_escape_hardlinks_and_nonempty_destinations(self):
        version = backup(self.live, self.archives)
        protected = self.target / "do-not-overwrite"
        self.target.mkdir()
        protected.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            restore(version, self.target)
        self.assertEqual(protected.read_bytes(), b"keep")
        with self.assertRaises(ValueError):
            restore(version, version / "inside")
        manifest = version / "manifest.json"
        raw = manifest.read_bytes()
        data = json.loads(raw)
        data["files"]["../outside.sqlite3"] = data["files"].pop("CUP-450.sqlite3")
        manifest.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            restore(version, self.archives / "test")
        manifest.write_bytes(raw)
        os.link(version / "control.sqlite3", self.target / "outside")
        with self.assertRaises(ValueError):
            restore(version, self.archives / "test")
        self.assertFalse((self.archives / "test").exists())

    def test_prune_only_verified_versions_after_success(self):
        with self.assertRaises(ValueError):
            backup(self.live, self.archives, 0)
        first = backup(self.live, self.archives, 1)
        imitation = self.archives / "cupdesk-20000101T000000000000Z-12345678"
        imitation.mkdir()
        (imitation / "manifest.json").write_bytes((first / "manifest.json").read_bytes())
        (imitation / "user.txt").write_bytes(b"keep")
        second = backup(self.live, self.archives, 1)
        self.assertFalse(first.exists())
        self.assertTrue(second.is_dir())
        self.assertTrue((imitation / "user.txt").is_file())
        with self.accounts.db() as db:
            db.execute("INSERT INTO products VALUES('CUP-900','未建库',900,20)")
        with self.assertRaises(ValueError):
            backup(self.live, self.archives, 1)
        self.assertEqual(set(self.archives.iterdir()), {imitation, second})

    def test_legacy_control_without_product_table(self):
        with self.accounts.db() as db:
            db.execute("DROP TABLE products")
        version = backup(self.live, self.archives)
        restore(version, self.target)
        self.assertTrue((self.target / "CUP-450.sqlite3").is_file())
