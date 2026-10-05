# SPDX-License-Identifier: GPL-3.0-or-later
"""The shared Entry contract and its sync-hash semantics."""

from __future__ import annotations

from app.contract import FIELD_ORDER, Entry, content_hash


def _entry(**kw: object) -> Entry:
    base = {
        "id": "patt/a.md",
        "title": "A",
        "category": "Payloads",
        "source_repo": "PayloadsAllTheThings",
        "source_path": "a.md",
        "source_license": "MIT",
        "body_md": "body",
    }
    base.update(kw)
    return Entry(**base)  # type: ignore[arg-type]


def test_hash_ignores_line_endings() -> None:
    assert content_hash("a\r\nb") == content_hash("a\nb")


def test_round_trip_through_dict() -> None:
    entry = _entry(tool="ffuf", vuln_class="SQLi", tags=["a", "b"]).with_ingest_hash()
    assert Entry.from_dict(entry.to_dict()) == entry


def test_to_dict_uses_declared_field_order() -> None:
    assert tuple(_entry().to_dict()) == FIELD_ORDER


def test_hand_edited_detects_a_changed_body() -> None:
    entry = _entry().with_ingest_hash()
    assert not entry.hand_edited()
    entry.body_md += "\nlocal note"
    assert entry.hand_edited()


def test_missing_ingest_hash_is_treated_as_hand_edited() -> None:
    """An entry predating hash tracking is protected, not guessed at."""
    assert _entry(ingest_hash="").hand_edited()


def test_from_dict_requires_attribution() -> None:
    data = _entry().to_dict()
    del data["source_license"]
    try:
        Entry.from_dict(data)
    except KeyError:
        return
    raise AssertionError("missing source_license should raise")
