"""单机生产库在线备份与隔离恢复。每个 SQLite 文件独立取得一致快照。"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .storage import APPLICATION_ID, SCHEMA_VERSION, backup_sqlite

CONTROL = "control.sqlite3"
MANIFEST = "manifest.json"
FORMAT = "cupdesk-sqlite-v1"
VERSION = re.compile(r"cupdesk-[0-9]{8}T[0-9]{12}Z-[0-9a-f]{8}")
PRODUCT = re.compile(r"[A-Z0-9][A-Z0-9_-]{2,31}\.sqlite3")


def _path(path: Path) -> Path:
    path = Path(path)
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"不接受链接或目录联接：{path.name}")
    return path.resolve()


def _file(path: Path):
    if _path(path) != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f"缺失或不安全的备份文件：{path.name}")


def _private_file(path: Path):
    return os.fdopen(
        os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600),
        "wb",
    )


def _sync_directory(path):
    if os.name == "posix":
        fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _metadata(path):
    _file(path)
    with path.open("rb") as stream:
        return {
            "size": path.stat().st_size,
            "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
        }


def _validate_name(name):
    if name != CONTROL and (not PRODUCT.fullmatch(name) or name.lower() == CONTROL):
        raise ValueError("商品库名不符合 SKU 规则。")


def _check_snapshot(path, *, signed_out=False):
    """只查询已关闭的单文件副本，禁止 SQLite 在备份目录建立 WAL 等附属文件。"""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if (
            db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError(f"SQLite 完整性检查失败：{path.name}")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if path.name != CONTROL:
            if (
                db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
                or db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION
                or not {"records", "chats", "deliveries", "tasks"} <= tables
            ):
                raise ValueError("业务库格式或版本不匹配。")
            return
        if not {"users", "sessions", "attempts", "audit"} <= tables:
            raise ValueError("控制库结构不完整。")
        if signed_out and db.execute("SELECT 1 FROM sessions LIMIT 1").fetchone():
            raise ValueError("未能清除登录会话。")
        if "products" in tables:
            names = set()
            for (sku,) in db.execute("SELECT sku FROM products"):
                if not isinstance(sku, str):
                    raise ValueError("控制库中的 SKU 无效。")  # noqa: TRY004 - 非法备份统一返回 ValueError
                name = sku + ".sqlite3"
                _validate_name(name)
                if name == CONTROL:
                    raise ValueError("SKU 与控制库重名。")
                names.add(name)
            return names
        return None


def _control_snapshot(source, target):
    _file(source)
    with _private_file(target):
        pass
    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=10)) as db,
        closing(sqlite3.connect(target)) as output,
    ):
        db.backup(output, pages=256)
    return _check_snapshot(target)


def _manifest(folder: Path, *, original_name=False):
    _file(folder / MANIFEST)
    if (folder / MANIFEST).stat().st_size > 1024 * 1024:
        raise ValueError("备份清单过大。")
    data = json.loads((folder / MANIFEST).read_text("utf-8"))
    if (
        not isinstance(data, dict)
        or data.get("format") != FORMAT
        or not isinstance(data.get("version"), str)
        or not VERSION.fullmatch(data["version"])
        or (original_name and folder.name != data["version"])
        or not isinstance(data.get("files"), dict)
    ):
        raise ValueError("无法识别备份清单。")
    files = data["files"]
    if (
        len(files) < 2
        or CONTROL not in files
        or {p.name for p in folder.iterdir()} != {*files, MANIFEST}
    ):
        raise ValueError("备份文件与清单不一致。")
    for name, expected in files.items():
        _validate_name(name)
        if _metadata(folder / name) != expected:
            raise ValueError(f"备份校验失败：{name}")
    return files


def _prune(output, keep, current):
    # 不对用户目录递归删除。仅逐个移除本工具生成、命名和校验均通过的版本。
    remaining = keep - 1
    for folder in sorted(output.iterdir(), reverse=True):
        # 并行执行时，较早的作业不得删除后来发布的备份。
        if folder.name >= current.name or not VERSION.fullmatch(folder.name) or not folder.is_dir():
            continue
        try:
            files = _manifest(_path(folder), original_name=True)
        except (OSError, ValueError):
            continue
        if remaining:
            remaining -= 1
            continue
        for name in files:
            (folder / name).unlink()
        (folder / MANIFEST).unlink()
        folder.rmdir()


def backup(data: Path, output: Path, keep: int = 14) -> Path:
    """在线备份到独立版本目录，只在整组文件验证成功后发布版本并执行保留策略。"""
    if keep < 1:
        raise ValueError("--keep 必须为正整数。")
    data, output = _path(data), _path(output)
    if not data.is_dir():
        raise ValueError("找不到生产数据目录。")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    version = "cupdesk-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ-") + uuid4().hex[:8]
    final = output / version
    with TemporaryDirectory(dir=output, prefix=".cupdesk-backup-") as tmp:
        stage = Path(tmp)
        # 商品登记事务提交前生成的额外文件不在快照中，留到下次备份。
        names = _control_snapshot(data / CONTROL, stage / CONTROL)
        if names is None:
            names = {p.name for p in data.iterdir() if PRODUCT.fullmatch(p.name)}
        if not names:
            raise ValueError("未找到已登记的商品工作区。")
        for name in sorted(names):
            _validate_name(name)
            _file(data / name)
            backup_sqlite(data / name, stage / name)
            _check_snapshot(stage / name)
        files = {name: _metadata(stage / name) for name in sorted(names | {CONTROL})}
        manifest = {"format": FORMAT, "version": version, "files": files}
        with _private_file(stage / MANIFEST) as stream:
            stream.write(json.dumps(manifest, indent=2).encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        _sync_directory(stage)
        stage.rename(final)
    _sync_directory(output)
    _prune(output, keep, final)
    return final


def restore(source: Path, data: Path) -> Path:
    """只在独立空目录演练恢复。文件校验、数据库校验和会话清理完成后整体换入。"""
    source, data = _path(source), _path(data)
    if data.is_relative_to(source) or source.is_relative_to(data):
        raise ValueError("恢复目录不得与备份目录重叠。")
    if data.exists() and (not data.is_dir() or any(data.iterdir())):
        raise FileExistsError("恢复目录必须为空，不能覆盖现有数据。")
    files = _manifest(source)
    data.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=data.parent, prefix=".cupdesk-restore-") as tmp:
        stage = Path(tmp)
        for name, expected in files.items():
            path = stage / name
            with (source / name).open("rb") as stream, _private_file(path) as target:
                shutil.copyfileobj(stream, target)
                target.flush()
                os.fsync(target.fileno())
            if _metadata(path) != expected:
                raise ValueError(f"恢复期间文件发生变化：{name}")
            products = _check_snapshot(path)
            if name == CONTROL and products is not None and products != set(files) - {CONTROL}:
                raise ValueError("商品登记与备份工作区不一致。")
        with closing(sqlite3.connect(stage / CONTROL)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM sessions")
            db.commit()
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        _check_snapshot(stage / CONTROL, signed_out=True)
        if {p.name for p in stage.iterdir()} != set(files):
            raise ValueError("恢复目录仍有未合并的 SQLite 附属文件。")
        _sync_directory(stage)
        if os.name == "nt" and data.exists():
            # Windows 不支持跨目录替换已有空目录。rmdir 也会阻止并发写入后的覆盖。
            data.rmdir()
        stage.rename(data)
    _sync_directory(data.parent)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("backup", help="在线备份所有生产数据库")
    create.add_argument("--data", type=Path, required=True)
    create.add_argument("--output", type=Path, required=True)
    create.add_argument("--keep", type=int, default=14)
    recover = commands.add_parser("restore", help="在全新空目录验证恢复并清除登录会话")
    recover.add_argument("--source", type=Path, required=True)
    recover.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            print(backup(args.data, args.output, args.keep))
        else:
            print(restore(args.source, args.data))
    except (ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
        parser.exit(1, f"Cupdesk 维护失败：{exc}\n")


if __name__ == "__main__":
    main()
