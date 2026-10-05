# SPDX-License-Identifier: GPL-3.0-or-later
"""Load the ``content/`` snapshot into SQLite.

Deliberately **not** gated on an empty table. An earlier project of the
author's seeded only when its first table was empty, which meant a
content edit silently did nothing on an existing volume until someone
remembered a separate ``--refresh``. Opcode has no personal state in
SQLite — the database is a read cache of ``content/`` — so every boot
upserts by stable id. Running it twice with no content change writes the
same rows and creates no duplicates.

Rows whose entry no longer exists in ``content/`` are deleted. That is
safe precisely because nothing user-authored lives here; leaving them
would return search hits for pages that are no longer in the corpus.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import CONTENT_PATH
from app.contract import Entry
from app.db import db, init_db, set_pref
from app.errors import SeedError
from app.store import entries_root, iter_entries

logger = logging.getLogger(__name__)

_UPSERT = """
INSERT INTO entries (
    id, title, category, tool, vuln_class, tags, body_md,
    source_repo, source_path, source_url, source_license, canonical,
    flagged_for_review
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(id) DO UPDATE SET
    title = excluded.title,
    category = excluded.category,
    tool = excluded.tool,
    vuln_class = excluded.vuln_class,
    tags = excluded.tags,
    body_md = excluded.body_md,
    source_repo = excluded.source_repo,
    source_path = excluded.source_path,
    source_url = excluded.source_url,
    source_license = excluded.source_license,
    canonical = excluded.canonical,
    flagged_for_review = excluded.flagged_for_review
"""


def _now() -> str:
    """Return the current UTC time as a compact ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _upsert(conn: sqlite3.Connection, entry: Entry) -> None:
    """Insert or update one entry row by stable id."""
    conn.execute(
        _UPSERT,
        (
            entry.id,
            entry.title,
            entry.category,
            entry.tool,
            entry.vuln_class,
            ",".join(entry.tags),
            entry.body_md,
            entry.source_repo,
            entry.source_path,
            entry.source_url,
            entry.source_license,
            int(entry.canonical),
            int(entry.flagged_for_review),
        ),
    )


def _prune(conn: sqlite3.Connection, keep: set[str]) -> int:
    """Delete rows whose entry is no longer in ``content/``.

    Args:
        conn: Open connection inside the seed transaction.
        keep: Entry ids present in the snapshot.

    Returns:
        Number of rows deleted.
    """
    rows = conn.execute("SELECT id FROM entries").fetchall()
    gone = [row["id"] for row in rows if row["id"] not in keep]
    for entry_id in gone:
        conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
    return len(gone)


def seed_content(content_path: Path | None = None) -> dict[str, int]:
    """Upsert every entry in ``content/`` into SQLite.

    Args:
        content_path: Snapshot root. Defaults to
            :data:`app.config.CONTENT_PATH`.

    Returns:
        ``{"entries": n, "pruned": n, "flagged": n}``.

    Raises:
        SeedError: If the snapshot directory does not exist. An empty
            snapshot is an error too: it means ingestion has not run, and
            silently serving zero entries would look like a working app
            with no content.
    """
    root = content_path or CONTENT_PATH
    if not entries_root(root).is_dir():
        raise SeedError(
            f"no content snapshot at {entries_root(root)} — run `python ingest.py`"
        )
    seen: set[str] = set()
    flagged = 0
    with db() as conn:
        for entry in iter_entries(root):
            _upsert(conn, entry)
            seen.add(entry.id)
            flagged += int(entry.flagged_for_review)
        if not seen:
            raise SeedError(f"content snapshot at {entries_root(root)} is empty")
        pruned = _prune(conn, seen)
    set_pref("last_seed", _now())
    counts = {"entries": len(seen), "pruned": pruned, "flagged": flagged}
    logger.info("seeded %s from %s", counts, root)
    return counts


def main() -> None:
    """CLI: ``python -m app.seed``."""
    parser = argparse.ArgumentParser(
        description="Load content/ into SQLite (idempotent upsert)."
    )
    parser.add_argument("--content", type=Path, default=None, help="Snapshot root.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    init_db()
    print(seed_content(args.content))


if __name__ == "__main__":
    main()
