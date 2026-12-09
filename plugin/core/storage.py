"""原子 JSON 状态存储；可从旧插件目录惰性迁移状态。"""

import json
import logging
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class StateStore(Protocol):
    base_dir: Path

    def load(self, filename: str, default: Any) -> Any: ...

    def save(self, filename: str, data: Any) -> None: ...


class JsonFileStore:
    def __init__(self, base_dir: str | Path, legacy_dir: str | Path | None = None):
        self.base_dir = Path(base_dir)
        self.legacy_dir = Path(legacy_dir) if legacy_dir is not None else None
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def path(self, filename: str) -> Path:
        if not filename or Path(filename).name != filename or filename in (".", ".."):
            raise ValueError("状态文件名必须是简单文件名")
        return self.base_dir / filename

    def load(self, filename: str, default: Any) -> Any:
        path = self.path(filename)
        legacy = self.legacy_dir / filename if self.legacy_dir else None
        source = legacy if not path.exists() and legacy and legacy.is_file() else path
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return deepcopy(default)
        except (OSError, ValueError) as error:
            logger.warning("读取状态文件失败 %s: %s", source, error)
            return deepcopy(default)
        if source != path:
            self.save(filename, data)
        return data

    def save(self, filename: str, data: Any) -> None:
        """失败向调用者传播，避免把未持久化状态误认为已提交。"""
        path = self.path(filename)
        content = json.dumps(data, ensure_ascii=False)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.base_dir,
                prefix=f".{filename}.",
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary = stream.name
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)


class SQLiteStateStore:
    """Transactional state documents; import legacy JSON lazily, once, without deleting it.

    Each operation owns a short-lived connection, so request threads never share a
    connection. WAL and a busy timeout serialize writers. One application instance
    still owns each feature's in-memory state; this is not a distributed scheduler.
    """

    def __init__(self, base_dir: str | Path, legacy_dir: str | Path | None = None):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.legacy = JsonFileStore(base_dir, legacy_dir)
        self.database = self.base_dir / "state.sqlite3"
        with self._connect() as connection:
            if connection.execute("PRAGMA user_version").fetchone()[0] > 1:
                raise RuntimeError("状态数据库来自更新版本，不能降级写入")
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS state "
                "(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL "
                "DEFAULT CURRENT_TIMESTAMP)"
            )
            connection.execute("PRAGMA user_version=1")
        self.database.chmod(0o600)

    def _connect(self):
        import sqlite3
        from contextlib import closing

        return closing(sqlite3.connect(self.database, timeout=30, isolation_level=None))

    def path(self, filename):
        return self.legacy.path(filename)

    def load(self, filename, default):
        self.path(filename)  # Validate keys using the same rules as legacy storage.
        with self._connect() as connection:
            row = connection.execute("SELECT value FROM state WHERE key=?", (filename,)).fetchone()
            if row is not None:
                return json.loads(row[0])
            # Read the source without migrating it back to the plugin directory.
            source = self.legacy.path(filename)
            if not source.exists() and self.legacy.legacy_dir:
                source = self.legacy.legacy_dir / filename
            if not source.is_file():
                return deepcopy(default)
            # Unlike the old reader, corruption must not silently seed an empty DB.
            value = json.loads(source.read_text(encoding="utf-8"))
            connection.execute(
                "INSERT OR IGNORE INTO state(key,value) VALUES (?,?)",
                (filename, json.dumps(value, ensure_ascii=False)),
            )
            row = connection.execute("SELECT value FROM state WHERE key=?", (filename,)).fetchone()
            return json.loads(row[0])

    def save(self, filename, data):
        self.path(filename)
        content = json.dumps(data, ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET "
                "value=excluded.value, updated_at=CURRENT_TIMESTAMP",
                (filename, content),
            )

    def update(self, filename, default, mutate):
        """Atomic read/modify/write, used by shared subscription records."""
        self.load(filename, default)  # Import any old document before the transaction.
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                row = connection.execute(
                    "SELECT value FROM state WHERE key=?", (filename,)
                ).fetchone()
                value = json.loads(row[0]) if row else deepcopy(default)
                result = mutate(value)
                connection.execute(
                    "INSERT INTO state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET "
                    "value=excluded.value, updated_at=CURRENT_TIMESTAMP",
                    (filename, json.dumps(value, ensure_ascii=False)),
                )
                connection.execute("COMMIT")
                return result
            except BaseException:
                connection.execute("ROLLBACK")
                raise

    def export_json(self, destination):
        """Export one consistent read snapshot for maintenance or rollback."""
        destination = Path(destination)
        destination.mkdir(parents=True, exist_ok=False)
        destination.chmod(0o700)
        with self._connect() as connection:
            connection.execute("BEGIN")
            rows = connection.execute("SELECT key,value FROM state ORDER BY key").fetchall()
            connection.execute("COMMIT")
        for key, value in rows:
            self.path(key)
            with (destination / key).open("x", encoding="utf-8") as stream:
                stream.write(value)
            (destination / key).chmod(0o600)
        return len(rows)
