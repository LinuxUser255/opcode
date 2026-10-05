# SPDX-License-Identifier: GPL-3.0-or-later
"""Integration tests for the write pipeline: sources → ``content/``.

These drive :func:`ingestion.pipeline.sync` against the synthetic source
trees built in ``conftest`` and assert the re-sync contract the brief
specifies: idempotent, never silently overwriting a local edit, never
deleting.
"""

from __future__ import annotations

from pathlib import Path

from app import store
from app.contract import content_hash
from ingestion import sources
from ingestion.pipeline import sync


def test_first_run_creates_entries(content_root: Path) -> None:
    report = sync(content_root)
    assert report.created
    assert not report.updated
    assert not report.flagged
    assert not report.stale
    index = store.load_index(content_root)
    assert "patt/SQL Injection/MySQL Injection.md" in index
    assert "hacktricks/pentesting-web/thing.md" in index
    assert "htb/Web/WebAppPentest_Checklist.md" in index
    assert "htb/Scanning/nmapscan.sh" in index


def test_exclusions_are_honored(content_root: Path) -> None:
    ids = set(sync(content_root) and store.load_index(content_root))
    assert "patt/README.md" not in ids, "root index page"
    assert not any("Images" in i for i in ids), "asset directory"
    assert "hacktricks/SUMMARY.md" not in ids, "nav page"
    assert not any("banners" in i for i in ids), "ad banner"
    assert not any("00-job-and-process" in i for i in ids), "interview meta"


def test_second_run_is_a_no_op(content_root: Path) -> None:
    """The core idempotency guarantee: no writes, no duplicates."""
    first = sync(content_root)
    mtimes = {
        p: p.stat().st_mtime_ns
        for p in store.entries_root(content_root).rglob("*.yaml")
    }
    second = sync(content_root)
    assert second.unchanged == len(first.created)
    assert not second.created and not second.updated
    assert second.normalized_blocks == 0, "normalization re-ran on unchanged content"
    after = {
        p: p.stat().st_mtime_ns
        for p in store.entries_root(content_root).rglob("*.yaml")
    }
    assert mtimes == after, "a no-op sync rewrote files"


def test_upstream_change_updates_an_untouched_entry(content_root: Path) -> None:
    sync(content_root)
    page = sources.HACKTRICKS.content_root / "pentesting-web" / "thing.md"
    page.write_text(
        page.read_text(encoding="utf-8") + "\nNew upstream line.\n", encoding="utf-8"
    )
    report = sync(content_root)
    assert report.updated == ["hacktricks/pentesting-web/thing.md"]
    assert not report.flagged
    entry = store.load_index(content_root)["hacktricks/pentesting-web/thing.md"]
    assert "New upstream line." in entry.body_md


def test_local_edit_plus_upstream_change_is_flagged_not_overwritten(
    content_root: Path,
) -> None:
    sync(content_root)
    entry_id = "patt/SQL Injection/MySQL Injection.md"
    entry = store.load_index(content_root)[entry_id]
    entry.body_md += "\n## my own note\n"
    store.write_entry(content_root, entry)

    page = sources.PAYLOADS.content_root / "SQL Injection" / "MySQL Injection.md"
    page.write_text(
        page.read_text(encoding="utf-8") + "\nupstream moved\n", encoding="utf-8"
    )

    report = sync(content_root)
    assert report.flagged == [entry_id]
    assert not report.updated

    stored = store.load_index(content_root)[entry_id]
    assert stored.flagged_for_review is True
    assert "my own note" in stored.body_md, "local edit was overwritten"
    assert "upstream moved" not in stored.body_md
    assert stored.pending_upstream_hash == content_hash(
        page.read_text(encoding="utf-8")
    )


def test_reflagging_does_not_rewrite_the_file(content_root: Path) -> None:
    sync(content_root)
    entry_id = "patt/SQL Injection/MySQL Injection.md"
    entry = store.load_index(content_root)[entry_id]
    entry.body_md += "\nedit\n"
    store.write_entry(content_root, entry)
    page = sources.PAYLOADS.content_root / "SQL Injection" / "MySQL Injection.md"
    page.write_text(page.read_text(encoding="utf-8") + "\nmoved\n", encoding="utf-8")
    sync(content_root)

    path = store.entry_path(content_root, entry_id)
    before = path.stat().st_mtime_ns
    report = sync(content_root)
    assert report.flagged == [entry_id]
    assert path.stat().st_mtime_ns == before, "re-flagging churned the file"


def test_deleting_an_entry_lets_the_next_sync_take_upstream(
    content_root: Path,
) -> None:
    """The documented recovery path for a flagged conflict."""
    sync(content_root)
    entry_id = "patt/SQL Injection/MySQL Injection.md"
    store.entry_path(content_root, entry_id).unlink()
    report = sync(content_root)
    assert entry_id in report.created


def test_removed_upstream_file_is_reported_stale_not_deleted(
    content_root: Path,
) -> None:
    sync(content_root)
    page = sources.HACKTRICKS.content_root / "pentesting-web" / "sqlmap.md"
    body = page.read_text(encoding="utf-8")
    page.unlink()
    try:
        report = sync(content_root)
        assert report.stale == ["hacktricks/pentesting-web/sqlmap.md"]
        assert store.entry_path(
            content_root, "hacktricks/pentesting-web/sqlmap.md"
        ).exists(), "stale entry was deleted"
    finally:
        page.write_text(body, encoding="utf-8")


def test_taxonomy_and_attribution(content_root: Path) -> None:
    sync(content_root)
    index = store.load_index(content_root)

    payload = index["patt/SQL Injection/MySQL Injection.md"]
    assert payload.category == "Payloads"
    assert payload.vuln_class == "SQL Injection"
    assert payload.source_license == "MIT"
    assert payload.source_url.endswith("SQL%20Injection/MySQL%20Injection.md")
    assert payload.title == "MySQL Injection"

    page = index["hacktricks/pentesting-web/thing.md"]
    assert page.category == "Commands"
    assert page.vuln_class == "Web"
    assert page.source_license == "CC BY-NC 4.0"
    assert "{{#" not in page.body_md

    script = index["htb/Scanning/nmapscan.sh"]
    assert script.category == "Tools", "an executable is tooling"
    assert script.vuln_class == "Scanning"
    assert script.source_license == "GPL-3.0-or-later"
    assert script.source_url.endswith("/blob/main/Scanning/nmapscan.sh")
    assert "```bash" in script.body_md

    doc = index["htb/Shells/reverse-shell-cheatsheet.md"]
    assert doc.category == "Commands", "a markdown cheat sheet is a command ref"


def test_tool_detection_from_filename(content_root: Path) -> None:
    sync(content_root)
    index = store.load_index(content_root)
    assert index["hacktricks/pentesting-web/sqlmap.md"].tool == "sqlmap"


def test_tool_detection_from_a_dominant_body(content_root: Path) -> None:
    """No tool in the path; repetition in the body carries it."""
    sync(content_root)
    index = store.load_index(content_root)
    assert index["hacktricks/pentesting-web/fuzzing.md"].tool == "wfuzz"


def test_incidental_mentions_do_not_tag_a_tool(content_root: Path) -> None:
    """One ffuf mention in a fence is not a cheat sheet for ffuf."""
    sync(content_root)
    index = store.load_index(content_root)
    assert index["hacktricks/pentesting-web/thing.md"].tool is None


def test_zsh_normalization_applied_to_ingested_shell(content_root: Path) -> None:
    sync(content_root)
    index = store.load_index(content_root)
    body = index["patt/SQL Injection/MySQL Injection.md"].body_md
    assert "-p \\\n" in body, "broken line continuation was not repaired"
    assert "-p \\  \n" not in body
    script = index["htb/Scanning/nmapscan.sh"].body_md
    assert "nmap -sV target\n" in script, "trailing whitespace not stripped"
