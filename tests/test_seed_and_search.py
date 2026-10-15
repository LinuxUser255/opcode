# SPDX-License-Identifier: GPL-3.0-or-later
"""Integration tests for the read path: ``content/`` → SQLite → search."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import store
from app.db import db
from app.errors import SeedError
from app.search import (
    category_facets,
    directory_siblings,
    like_pattern,
    search_entries,
    snippet,
    source_facets,
    tool_facets,
)
from app.seed import seed_content
from ingestion.pipeline import sync


@pytest.fixture
def seeded(content_root: Path, clean_db: None) -> Path:
    """A synced snapshot loaded into an empty database."""
    sync(content_root)
    seed_content(content_root)
    return content_root


def test_seed_counts_match_the_snapshot(seeded: Path) -> None:
    expected = len(store.load_index(seeded))
    with db() as conn:
        rows = conn.execute("SELECT COUNT(*) AS n FROM entries").fetchone()["n"]
    assert rows == expected


def test_seed_is_idempotent(seeded: Path) -> None:
    """Re-seeding upserts; it must not duplicate rows."""
    first = seed_content(seeded)
    second = seed_content(seeded)
    assert first == second
    with db() as conn:
        dupes = conn.execute(
            "SELECT id, COUNT(*) AS n FROM entries GROUP BY id HAVING n > 1"
        ).fetchall()
    assert not dupes


def test_seed_prunes_entries_removed_from_content(seeded: Path) -> None:
    """SQLite is a cache of content/, so a removed entry must not linger."""
    entry_id = "htb/Scanning/nmapscan.sh"
    store.entry_path(seeded, entry_id).unlink()
    counts = seed_content(seeded)
    assert counts["pruned"] == 1
    with db() as conn:
        assert not conn.execute(
            "SELECT 1 FROM entries WHERE id = ?", (entry_id,)
        ).fetchone()


def test_seed_without_a_snapshot_fails_loudly(
    content_root: Path, clean_db: None
) -> None:
    """A missing snapshot must not look like a working app with no content."""
    with pytest.raises(SeedError):
        seed_content(content_root)


def test_seed_with_an_empty_snapshot_fails_loudly(
    content_root: Path, clean_db: None
) -> None:
    store.entries_root(content_root).mkdir(parents=True)
    with pytest.raises(SeedError):
        seed_content(content_root)


def test_flag_survives_into_the_database(content_root: Path, clean_db: None) -> None:
    sync(content_root)
    entry_id = "patt/SQL Injection/MySQL Injection.md"
    entry = store.load_index(content_root)[entry_id]
    entry.flagged_for_review = True
    store.write_entry(content_root, entry)
    assert seed_content(content_root)["flagged"] == 1


# --- search -------------------------------------------------------------


def test_empty_query_with_no_filter_returns_nothing(seeded: Path) -> None:
    assert search_entries("") == []


def test_text_search_matches_body(seeded: Path) -> None:
    hits = search_entries("Notes about MySQL")
    assert [h["title"] for h in hits] == ["MySQL Injection"]


def test_title_hits_rank_above_body_hits(seeded: Path) -> None:
    hits = search_entries("sqlmap")
    assert hits[0]["title"] == "SQLMap Summary"


def test_category_filter_alone_lists_the_category(seeded: Path) -> None:
    hits = search_entries("", category="Tools")
    assert hits
    assert {h["category"] for h in hits} == {"Tools"}


def test_tool_filter_alone(seeded: Path) -> None:
    hits = search_entries("", tool="sqlmap")
    assert hits
    assert {h["tool"] for h in hits} == {"sqlmap"}


def test_filters_and_query_combine_as_and(seeded: Path) -> None:
    assert search_entries("MySQL", category="Payloads")
    assert search_entries("MySQL Injection notes", category="Commands") == []
    assert search_entries("MySQL", category="Payloads", tool="sqlmap") == []


def test_source_filter_alone_lists_the_source(seeded: Path) -> None:
    """A source quick link lists every entry from one repository."""
    hits = search_entries("", source="HTB-Scripts")
    assert hits
    assert {h["source_repo"] for h in hits} == {"HTB-Scripts"}


def test_source_filter_combines_with_other_filters(seeded: Path) -> None:
    htb = search_entries("", source="HTB-Scripts")
    assert htb
    category = htb[0]["category"]
    narrowed = search_entries("", source="HTB-Scripts", category=category)
    assert narrowed
    assert all(
        h["source_repo"] == "HTB-Scripts" and h["category"] == category
        for h in narrowed
    )
    assert search_entries("", source="HTB-Scripts", tool="no-such-tool") == []
    assert search_entries("", source="no-such-repo") == []


def test_typing_a_source_name_returns_its_entries(seeded: Path) -> None:
    """The reported gap: ``HTB-Scripts`` in the box returned zero hits
    because ``source_repo`` was not a matched column."""
    hits = search_entries("HTB-Scripts")
    assert hits
    assert {h["source_repo"] for h in hits} == {"HTB-Scripts"}


def test_limit_caps_results(seeded: Path) -> None:
    assert len(search_entries("", category="Payloads", limit=1)) == 1


def test_punctuation_heavy_queries_are_literal(seeded: Path) -> None:
    """The reason this is substring search and not FTS5 MATCH."""
    for query in ("'; DROP", "${jndi:ldap://}", "{{7*7}}", "-- comment", "a%b_c"):
        search_entries(query)  # must not raise


def test_like_wildcards_are_escaped(seeded: Path) -> None:
    """``%`` and ``_`` are search terms here, not LIKE metacharacters.

    Unescaped, ``%`` matches every row and ``a_c`` matches ``abc``.
    """
    everything = len(search_entries("", category="Payloads")) + len(
        search_entries("", category="Commands")
    )
    assert len(search_entries("%")) < everything
    assert search_entries("MySQL") != []
    assert search_entries("M_SQL") == [], "underscore behaved as a wildcard"


def test_like_pattern_escapes_metacharacters() -> None:
    assert like_pattern("100%") == "%100\\%%"
    assert like_pattern("a_b") == "%a\\_b%"
    assert like_pattern("c:\\x") == "%c:\\\\x%"


def test_facets_come_from_the_corpus(seeded: Path) -> None:
    cats = {f["value"] for f in category_facets()}
    assert cats <= {"Payloads", "Commands", "Tools"}
    tools = {f["value"] for f in tool_facets()}
    assert "sqlmap" in tools and "wfuzz" in tools
    assert all(f["count"] > 0 for f in tool_facets())


_BLURRY_A = "htb/Exploits/Blurry/evaluate_model"
_BLURRY_B = "htb/Exploits/Blurry/malicious.pth"


def test_directory_siblings_lists_the_same_folder(seeded: Path) -> None:
    """Each file in a directory is a sibling of the others, itself
    excluded, and nothing from another directory leaks in."""
    sibs = directory_siblings(_BLURRY_A)
    ids = {h["id"] for h in sibs}
    assert _BLURRY_A not in ids
    assert _BLURRY_B in ids
    assert all(h["id"].startswith("htb/Exploits/Blurry/") for h in sibs)


def test_directory_siblings_empty_when_alone(seeded: Path) -> None:
    """An entry that is the only file in its directory has no siblings."""
    assert directory_siblings("htb/Scanning/nmapscan.sh") == []


def test_directory_siblings_ignores_a_bare_id(seeded: Path) -> None:
    """An id with no directory part cannot have siblings."""
    assert directory_siblings("toplevel") == []


def test_source_facets_come_from_the_corpus(seeded: Path) -> None:
    """Source facets drive the filter and quick links, and list only
    repositories actually seeded — never a hardcoded set."""
    sources = {f["value"] for f in source_facets()}
    assert {"PayloadsAllTheThings", "HackTricks", "HTB-Scripts"} <= sources
    assert all(f["count"] > 0 for f in source_facets())


def test_snippet_centers_on_the_match() -> None:
    body = "x" * 200 + "NEEDLE" + "y" * 200
    out = snippet(body, "needle")
    assert "NEEDLE" in out
    assert out.startswith("…") and out.endswith("…")


def test_snippet_without_a_needle_returns_a_head() -> None:
    assert snippet("hello world", "").startswith("hello")


def test_snippet_handles_a_missing_needle() -> None:
    assert snippet("abc", "zzz") == "abc"
