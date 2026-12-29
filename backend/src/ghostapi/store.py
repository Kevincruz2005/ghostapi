"""Everything GhostAPI remembers, in one SQLite file. Each visitor or company has its own workspace."""

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspace (id TEXT PRIMARY KEY, created TEXT NOT NULL, tokens INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS page (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, program TEXT NOT NULL, received TEXT NOT NULL,
  job BLOB NOT NULL, status TEXT NOT NULL, layout INTEGER, words TEXT NOT NULL, cells TEXT NOT NULL DEFAULT '[]',
  record TEXT NOT NULL DEFAULT '{}', problems TEXT NOT NULL DEFAULT '[]', decided_by TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS page_by_status ON page (workspace, status);
CREATE TABLE IF NOT EXISTS layout (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, program TEXT NOT NULL, document TEXT NOT NULL,
  created TEXT NOT NULL, reader TEXT NOT NULL, laws TEXT NOT NULL, protection TEXT NOT NULL DEFAULT '[]',
  approved INTEGER NOT NULL DEFAULT 0, trusted INTEGER NOT NULL DEFAULT 0, replaces INTEGER,
  sources TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS remark (
  workspace TEXT NOT NULL REFERENCES workspace, text TEXT NOT NULL, effect TEXT NOT NULL, reason TEXT NOT NULL,
  rule INTEGER, PRIMARY KEY (workspace, text));
CREATE TABLE IF NOT EXISTS rule (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, statement TEXT NOT NULL, action TEXT NOT NULL,
  page INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 0, trial TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS saved_test (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, page INTEGER NOT NULL, words TEXT NOT NULL,
  expected TEXT NOT NULL, why TEXT NOT NULL, passed INTEGER);
CREATE TABLE IF NOT EXISTS customer (
  workspace TEXT NOT NULL REFERENCES workspace, name TEXT NOT NULL, PRIMARY KEY (workspace, name));
CREATE TABLE IF NOT EXISTS entry (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, document TEXT NOT NULL, key TEXT NOT NULL,
  page INTEGER NOT NULL, printed TEXT NOT NULL, filed TEXT NOT NULL, record TEXT NOT NULL,
  delivered TEXT, UNIQUE (workspace, document, key));
CREATE TABLE IF NOT EXISTS way (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, program TEXT NOT NULL, document TEXT NOT NULL,
  learned TEXT NOT NULL, created TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0, UNIQUE (workspace, program));
CREATE TABLE IF NOT EXISTS request (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, program TEXT NOT NULL, key TEXT NOT NULL,
  wanted TEXT NOT NULL, state TEXT NOT NULL, number TEXT NOT NULL DEFAULT '', tries INTEGER NOT NULL DEFAULT 0,
  looks INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '', page INTEGER, created TEXT NOT NULL,
  changed TEXT NOT NULL, UNIQUE (workspace, program, key));
CREATE TABLE IF NOT EXISTS bridge (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, source TEXT NOT NULL, plan TEXT NOT NULL,
  created TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0, since INTEGER NOT NULL DEFAULT 0,
  UNIQUE (workspace, source));
CREATE TABLE IF NOT EXISTS carried (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, entry INTEGER NOT NULL UNIQUE, request INTEGER,
  problem TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS event (
  id INTEGER PRIMARY KEY, workspace TEXT NOT NULL REFERENCES workspace, at TEXT NOT NULL, who TEXT NOT NULL,
  what TEXT NOT NULL, page INTEGER);
CREATE INDEX IF NOT EXISTS event_by_workspace ON event (workspace, id);
"""
JSON_COLUMNS = {
    "words",
    "cells",
    "record",
    "problems",
    "reader",
    "laws",
    "protection",
    "sources",
    "trial",
    "learned",
    "wanted",
    "plan",
}
TABLES = {
    "workspace",
    "page",
    "layout",
    "remark",
    "rule",
    "saved_test",
    "customer",
    "entry",
    "event",
    "way",
    "request",
    "bridge",
    "carried",
}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.executescript(SCHEMA)

    @contextmanager
    def together(self) -> Iterator[None]:
        """All changes inside happen, or none does."""
        with self._lock:
            if self._db.in_transaction:
                yield
                return
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def find(self, table: str, order: str = "rowid", limit: int = -1, **where: Any) -> list[dict[str, Any]]:
        condition, values = _where(table, where)
        if order.removesuffix(" DESC") not in ("rowid", "id"):
            raise ValueError(order)
        with self._lock:
            rows = self._db.execute(f"SELECT * FROM {table}{condition} ORDER BY {order} LIMIT ?", [*values, limit])
            return [{k: json.loads(r[k]) if k in JSON_COLUMNS else r[k] for k in r.keys()} for r in rows]  # noqa: SIM118

    def one(self, table: str, **where: Any) -> dict[str, Any] | None:
        return next(iter(self.find(table, limit=1, **where)), None)

    def count(self, table: str, **where: Any) -> int:
        condition, values = _where(table, where)
        with self._lock:
            return self._db.execute(f"SELECT count(*) FROM {table}{condition}", values).fetchone()[0]

    def add(self, table: str, **values: Any) -> int:
        _known(table, values)
        names, marks = ", ".join(values), ", ".join("?" * len(values))
        with self._lock:
            done = self._db.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", _packed(values))
            return done.lastrowid or 0

    def change(self, table: str, where: dict[str, Any], **values: Any) -> None:
        condition, matches = _where(table, where)
        _known(table, values)
        names = ", ".join(f"{name} = ?" for name in values)
        with self._lock:
            self._db.execute(f"UPDATE {table} SET {names}{condition}", [*_packed(values), *matches])

    def remove(self, table: str, **where: Any) -> None:
        condition, values = _where(table, where)
        with self._lock:
            self._db.execute(f"DELETE FROM {table}{condition}", values)

    def spend(self, workspace: str, tokens: int) -> None:
        with self._lock:
            self._db.execute("UPDATE workspace SET tokens = tokens + ? WHERE id = ?", (tokens, workspace))


def _known(table: str, names: dict[str, Any]) -> None:
    """Names go into the statement as text, so only plain identifiers of known tables are let through."""
    if table not in TABLES or not all(name.isidentifier() for name in names):
        raise ValueError(f"unknown table or column: {table} {list(names)}")


def _where(table: str, where: dict[str, Any]) -> tuple[str, list[Any]]:
    _known(table, where)
    parts = [f"{name} IS NULL" if value is None else f"{name} = ?" for name, value in where.items()]
    return (" WHERE " + " AND ".join(parts) if parts else ""), [v for v in where.values() if v is not None]


def _packed(values: dict[str, Any]) -> list[Any]:
    return [json.dumps(v, default=str) if k in JSON_COLUMNS else v for k, v in values.items()]
