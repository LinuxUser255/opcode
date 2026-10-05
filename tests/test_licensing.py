# SPDX-License-Identifier: GPL-3.0-or-later
"""Licensing and attribution compliance.

Opcode is GPLv3, but it ships third-party content under other terms — one
of which (CC BY-NC 4.0) requires attribution and an indication of
modification. These are license obligations, so they are asserted rather
than left to a reviewer's memory.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SPDX = "SPDX-License-Identifier: GPL-3.0-or-later"


def test_license_file_is_the_gpl() -> None:
    text = (REPO / "LICENSE").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in text
    assert "Version 3, 29 June 2007" in text
    assert "TERMS AND CONDITIONS" in text


def test_license_text_is_unaltered() -> None:
    """GPLv3's own header forbids changing the license document, so the
    bundled-content notices live in NOTICE instead."""
    text = (REPO / "LICENSE").read_text(encoding="utf-8")
    assert "copy and distribute verbatim copies" in text
    assert "HackTricks" not in text
    assert "PayloadsAllTheThings" not in text


def test_license_no_longer_claims_mit() -> None:
    text = (REPO / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" not in text
    assert "Permission is hereby granted, free of charge" not in text


def test_notice_covers_code_and_bundled_content() -> None:
    text = (REPO / "NOTICE").read_text(encoding="utf-8")
    assert SPDX in text
    assert "GNU General Public License" in text
    assert "CC BY-NC 4.0" in text
    assert "COMMERCIAL USE IS NOT PERMITTED" in text
    assert "PayloadsAllTheThings" in text


def test_notice_states_the_modifications() -> None:
    """CC BY-NC 4.0 section 3(a) requires indicating modification."""
    text = (REPO / "NOTICE").read_text(encoding="utf-8")
    assert "Statement of modification" in text
    assert "normalized for zsh" in text


def test_notice_explains_the_gpl_vs_noncommercial_tension() -> None:
    text = (REPO / "NOTICE").read_text(encoding="utf-8")
    assert "aggregate" in text


def test_readme_explains_copyleft() -> None:
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "GPLv3" in text
    assert "copyleft" in text.lower()
    assert "Derivative works must also be GPLv3" in text


def test_readme_keeps_upstream_mit_attribution() -> None:
    """The MIT references that remain are PayloadsAllTheThings', not ours."""
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "**PayloadsAllTheThings** — MIT" in text


def test_every_source_file_carries_the_spdx_tag() -> None:
    missing = [
        path.relative_to(REPO).as_posix()
        for directory in ("app", "ingestion", "tests")
        for path in sorted((REPO / directory).rglob("*.py"))
        if SPDX not in path.read_text(encoding="utf-8")
    ]
    missing += [
        name
        for name in ("ingest.py", "resync.py")
        if SPDX not in (REPO / name).read_text(encoding="utf-8")
    ]
    assert not missing, f"files without an SPDX tag: {missing}"


def test_shebang_stays_on_the_first_line() -> None:
    """An SPDX tag inserted above a shebang would break execution."""
    for name in ("ingest.py", "resync.py"):
        first = (REPO / name).read_text(encoding="utf-8").split("\n", 1)[0]
        assert first == "#!/usr/bin/env python3", name
