# SPDX-License-Identifier: GPL-3.0-or-later
"""The web-only scope filter and the deferred-content inventory."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from app import store
from app.contract import content_hash
from ingestion import sources, todo, webscope
from ingestion.pipeline import sync


def test_payload_web_classes_are_in_scope() -> None:
    assert webscope.in_scope(sources.PAYLOADS, "SQL Injection/MySQL Injection.md")
    assert webscope.in_scope(sources.PAYLOADS, "XSS Injection/README.md")


def test_payload_non_web_classes_are_deferred() -> None:
    for rel in (
        "Java RMI/README.md",
        "Methodology and Resources/Linux - Privilege Escalation.md",
        "Denial of Service/README.md",
    ):
        assert not webscope.in_scope(sources.PAYLOADS, rel), rel


def test_unknown_payload_class_defaults_to_deferred() -> None:
    """Allowlists mean a new upstream directory is reported, not absorbed."""
    assert not webscope.in_scope(sources.PAYLOADS, "Brand New Vuln/README.md")


def test_hacktricks_web_prefixes_are_in_scope() -> None:
    assert webscope.in_scope(
        sources.HACKTRICKS, "pentesting-web/sql-injection/README.md"
    )
    assert webscope.in_scope(
        sources.HACKTRICKS, "network-services-pentesting/pentesting-web/tomcat.md"
    )


def test_hacktricks_non_web_chapters_are_deferred() -> None:
    for rel in (
        "windows-hardening/active-directory-methodology/kerb.md",
        "binary-exploitation/stack-overflow/README.md",
        "mobile-pentesting/ios-pentesting/x.md",
        "network-services-pentesting/pentesting-smb.md",
    ):
        assert not webscope.in_scope(sources.HACKTRICKS, rel), rel


def test_deferred_area_groups_by_a_movable_unit() -> None:
    assert webscope.deferred_area(sources.PAYLOADS, "Java RMI/README.md") == "Java RMI"
    assert (
        webscope.deferred_area(
            sources.HACKTRICKS, "windows-hardening/active-directory-methodology/k.md"
        )
        == "windows-hardening/active-directory-methodology"
    )
    assert webscope.deferred_area(sources.HACKTRICKS, "privacy/x.md") == "privacy"


def test_htb_scripts_is_ingested_whole(content_root: Path) -> None:
    """The six HTB-Scripts directories are all web material, so nothing
    from that source is scope-filtered."""
    for rel in (
        "Web/checklist.md",
        "Exploits/Unrested/blind-sqli.py",
        "Utils/anything.sh",
        "Shells/notes.md",
        "Cloud/k8s.sh",
        "Scanning/nmapscan.sh",
    ):
        assert webscope.in_scope(sources.HTB_SCRIPTS, rel), rel


def test_htb_scripts_is_never_deferred(content_root: Path) -> None:
    report = sync(content_root)
    deferred_sources = {src for src, _area in report.deferred}
    assert sources.HTB_SCRIPTS.label() not in deferred_sources


def test_wsa_is_ingested_whole(content_root: Path) -> None:
    """The Web Security Academy series is a curated web-app corpus, so
    every file it admits is in scope and nothing is deferred."""
    for rel in (
        "sql-injection/lab-01/notes.txt",
        "sql-injection/lab-01/sqli_lab_01.py",
        "csrf/lab-01/csrf-lab01.html",
        "xxe-injection/lab-08/test.svg",
    ):
        assert webscope.in_scope(sources.WSA, rel), rel


def test_wsa_is_never_deferred(content_root: Path) -> None:
    report = sync(content_root)
    deferred_sources = {src for src, _area in report.deferred}
    assert sources.WSA.label() not in deferred_sources


def test_wsa_drops_binaries_by_suffix(content_root: Path) -> None:
    """Slide PDFs and other binaries never enter the corpus."""
    sync(content_root)
    ids = set(store.load_index(content_root))
    assert not any(i.endswith(".pdf") for i in ids)
    assert "wsa/README.md" not in ids


def test_no_two_entries_share_a_body(content_root: Path) -> None:
    """Two sources once carried copies of the same tree, which put
    identical bodies in the corpus under different ids. The duplicate
    source is gone; this guards the regression."""
    sync(content_root)
    bodies: dict[str, list[str]] = {}
    for entry in store.iter_entries(content_root):
        bodies.setdefault(content_hash(entry.body_md), []).append(entry.id)
    dupes = {h: ids for h, ids in bodies.items() if len(ids) > 1}
    assert not dupes, f"duplicate entry bodies: {list(dupes.values())[:3]}"


def test_sync_defers_out_of_scope_files(content_root: Path) -> None:
    report = sync(content_root)
    ids = set(store.load_index(content_root))
    assert "patt/Java RMI/README.md" not in ids
    assert not any("active-directory" in i for i in ids)
    assert sum(report.deferred.values()) >= 2


def test_deferred_inventory_is_grouped_and_counted(content_root: Path) -> None:
    report = sync(content_root)
    assert report.deferred[("PayloadsAllTheThings", "Java RMI")] == 1
    assert (
        report.deferred[
            ("HackTricks", "windows-hardening/active-directory-methodology")
        ]
        == 1
    )


def test_excluded_assets_are_not_reported_as_deferred(content_root: Path) -> None:
    """Banners and nav indexes are not content, so they are not TODO items."""
    report = sync(content_root)
    areas = {area for _src, area in report.deferred}
    assert "banners" not in areas
    assert "SUMMARY.md" not in areas


def test_todo_document_lists_every_area() -> None:
    inventory: Counter[todo.DeferredKey] = Counter(
        {
            ("HackTricks", "binary-exploitation"): 40,
            ("HackTricks", "privacy"): 21,
            ("PayloadsAllTheThings", "Java RMI"): 1,
        }
    )
    text = todo.render(inventory)
    assert "**62 files**" in text
    assert "## HackTricks — 61 files deferred" in text
    assert "| binary-exploitation | 40 |" in text
    assert "| Java RMI | 1 |" in text
    assert text.index("binary-exploitation") < text.index("privacy"), "sort by count"


def test_todo_document_handles_an_empty_inventory() -> None:
    assert "Nothing was deferred" in todo.render(Counter())


def test_todo_is_written_to_disk(content_root: Path) -> None:
    report = sync(content_root)
    path = todo.write(report.deferred, content_root)
    assert path.name == "TODO.md"
    assert "deferred content" in path.read_text(encoding="utf-8")
