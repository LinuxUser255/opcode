# SPDX-License-Identifier: GPL-3.0-or-later
"""Canonical reference pages.

Several entries can legitimately share a tool tag while being about
different things — for nmap: the reference page, a wrapper script, and
(before the detector was fixed) a technique page that merely used it.
``canonical`` marks which one is the actual cheat sheet so a tool filter
leads with it instead of sorting alphabetically.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app import store
from app.contract import Entry
from app.db import connect, db, init_db
from app.search import search_entries
from app.seed import seed_content
from ingestion import markdown_clean
from ingestion.pipeline import sync
from tests.test_authored import _authored_pages  # noqa: E402


@pytest.fixture
def seeded(content_root: Path, clean_db: None) -> Path:
    sync(content_root)
    seed_content(content_root)
    return content_root


def test_contract_round_trips_the_flag() -> None:
    entry = Entry(
        id="a/b.md",
        title="t",
        category="Tools",
        source_repo="r",
        source_path="b.md",
        source_license="x",
        canonical=True,
    )
    assert Entry.from_dict(entry.to_dict()).canonical is True


def test_flag_defaults_to_false() -> None:
    assert not Entry(
        id="a/b.md",
        title="t",
        category="Tools",
        source_repo="r",
        source_path="b.md",
        source_license="x",
    ).canonical


def test_frontmatter_sets_the_flag(content_root: Path) -> None:
    sync(content_root)
    entry = store.load_index(content_root)["opcode/Tools/ffuf-cheatsheet.md"]
    assert entry.canonical is True


def test_pages_without_the_key_are_not_canonical(content_root: Path) -> None:
    sync(content_root)
    entry = store.load_index(content_root)["opcode/Commands/plain.md"]
    assert entry.canonical is False


def test_flag_survives_into_the_database(seeded: Path) -> None:
    with db() as conn:
        row = conn.execute(
            "SELECT canonical FROM entries WHERE id = ?",
            ("opcode/Tools/ffuf-cheatsheet.md",),
        ).fetchone()
    assert row["canonical"] == 1


def test_canonical_leads_a_tool_filter(seeded: Path) -> None:
    """The point of the flag: filtering a tool shows its reference first."""
    hits = search_entries("", tool="ffuf")
    assert hits, "no ffuf entries"
    assert hits[0]["canonical"] is True


def test_canonical_is_a_tiebreaker_not_an_override(seeded: Path) -> None:
    """A title match still outranks a canonical page that matched only in
    its body, so the flag cannot drag an irrelevant page to the top."""
    hits = search_entries("nmapscan")
    assert hits
    assert hits[0]["title"] == "nmapscan.sh"
    assert hits[0]["canonical"] is False


def test_search_hit_exposes_the_flag(seeded: Path) -> None:
    assert "canonical" in search_entries("", tool="ffuf")[0]


# --- schema migration ----------------------------------------------------


def test_init_db_adds_the_column_to_an_older_database(tmp_path: Path) -> None:
    """`CREATE TABLE IF NOT EXISTS` is a no-op against an existing volume,
    so a new column has to be added explicitly or every insert fails."""
    import app.db as db_module

    # app.db binds these at import time, so patching app.config is not
    # enough — the module's own references are what connect() reads.
    old_data, old_db = db_module.DATA_PATH, db_module.DB_PATH
    db_module.DATA_PATH = tmp_path
    db_module.DB_PATH = tmp_path / "opcode.db"
    try:
        conn = sqlite3.connect(db_module.DB_PATH)
        conn.executescript(
            "CREATE TABLE entries (id TEXT PRIMARY KEY, title TEXT NOT NULL,"
            " category TEXT NOT NULL, tool TEXT, vuln_class TEXT,"
            " tags TEXT NOT NULL DEFAULT '', body_md TEXT NOT NULL DEFAULT '',"
            " source_repo TEXT NOT NULL, source_path TEXT NOT NULL,"
            " source_url TEXT NOT NULL DEFAULT '',"
            " source_license TEXT NOT NULL DEFAULT '',"
            " flagged_for_review INTEGER NOT NULL DEFAULT 0);"
        )
        conn.commit()
        conn.close()
        before = [r[1] for r in connect().execute("PRAGMA table_info(entries)")]
        assert "canonical" not in before
        init_db()
        after = [r[1] for r in connect().execute("PRAGMA table_info(entries)")]
        assert "canonical" in after
    finally:
        db_module.DATA_PATH, db_module.DB_PATH = old_data, old_db


# --- contract over the repository's own authored pages -------------------


def test_every_authored_tool_page_is_marked_canonical() -> None:
    """An authored cheat sheet is by definition the reference for its
    tool; unmarked, it would not lead its own tool filter."""
    unmarked = []
    for page in _authored_pages():
        meta, _body = markdown_clean.split_frontmatter(page.read_text(encoding="utf-8"))
        if meta.get("category") == "Tools" and not meta.get("canonical"):
            unmarked.append(page.name)
    assert not unmarked, f"authored Tools pages not marked canonical: {unmarked}"


def test_one_canonical_page_per_tool() -> None:
    """Two canonical pages for one tool would make the lead arbitrary."""
    seen: dict[str, str] = {}
    for page in _authored_pages():
        meta, _body = markdown_clean.split_frontmatter(page.read_text(encoding="utf-8"))
        if not meta.get("canonical"):
            continue
        tool = str(meta.get("tool") or "")
        assert tool not in seen, f"{tool}: {seen.get(tool)} and {page.name}"
        seen[tool] = page.name
