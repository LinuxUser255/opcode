# SPDX-License-Identifier: GPL-3.0-or-later
"""SQLite store for seeded content under ``DATA_PATH``.

The web app treats this database as a read cache of ``content/``. The only
writer is :mod:`app.seed`, which upserts by stable id. Nothing the user
types is stored here — Opcode has no personal state.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from app.config import DATA_PATH, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    tool TEXT,
    vuln_class TEXT,
    tags TEXT NOT NULL DEFAULT '',
    body_md TEXT NOT NULL DEFAULT '',
    source_repo TEXT NOT NULL,
    source_path TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    source_license TEXT NOT NULL DEFAULT '',
    canonical INTEGER NOT NULL DEFAULT 0,
    flagged_for_review INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_entries_category ON entries(category);
CREATE INDEX IF NOT EXISTS idx_entries_tool ON entries(tool);
CREATE INDEX IF NOT EXISTS idx_entries_title ON entries(title);

CREATE TABLE IF NOT EXISTS preferences (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    """Open the app SQLite file with Row factory and WAL.

    Returns:
        An open connection. Caller must close it (prefer :func:`db`).
    """
    DATA_PATH.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """Return whether ``name`` is a table on this connection."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return bool(row)


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    """Return column names for ``table``, or empty if it does not exist."""
    if not _table_exists(conn, table):
        return []
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def _ensure_column(
    conn: sqlite3.Connection, table: str, column: str, decl: str
) -> None:
    """Add ``column`` to ``table`` when an existing database predates it.

    ``CREATE TABLE IF NOT EXISTS`` is a no-op against a database created
    by an earlier schema, so a new column has to be added explicitly or
    every later insert fails on a volume that already exists.

    Args and ``decl`` are module-internal literals, never user input.
    """
    if column not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")  # nosec B608


def init_db() -> None:
    """Create tables and indexes, and migrate an older database forward."""
    with connect() as conn:
        conn.executescript(SCHEMA)
        _ensure_column(conn, "entries", "canonical", "INTEGER NOT NULL DEFAULT 0")


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    """Yield a connection that commits on success and rolls back on error.

    Rollback applies to any exception so a failed seed cannot leave a
    half-written transaction. The exception is always re-raised.

    Yields:
        Open SQLite connection with Row factory.
    """
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_pref(key: str, default: str = "") -> str:
    """Read a preferences row.

    Args:
        key: Preference name.
        default: Returned when the key is absent.

    Returns:
        Stored value or ``default``.
    """
    with db() as conn:
        row = conn.execute(
            "SELECT value FROM preferences WHERE key = ?", (key,)
        ).fetchone()
    return row["value"] if row else default


def set_pref(key: str, value: str) -> None:
    """Insert or replace a preferences row.

    Args:
        key: Preference name.
        value: Stored string.
    """
    with db() as conn:
        conn.execute(
            "INSERT INTO preferences(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def entry_count() -> int:
    """Return the number of seeded entries."""
    with db() as conn:
        row = conn.execute("SELECT COUNT(*) AS n FROM entries").fetchone()
    return int(row["n"]) if row else 0
