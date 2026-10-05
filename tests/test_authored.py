# SPDX-License-Identifier: GPL-3.0-or-later
"""Content authored for Opcode itself.

Authored pages are ingestion *input* and declare their own metadata in
frontmatter, because unlike an upstream page there is no source path to
infer a title, category, or tool from.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app import store
from app.errors import IngestError
from ingestion import markdown_clean, sources, webscope
from ingestion.pipeline import sync

ENTRY_ID = "opcode/Tools/ffuf-cheatsheet.md"


# --- frontmatter parsing -------------------------------------------------


def test_frontmatter_is_split_from_the_body() -> None:
    meta, body = markdown_clean.split_frontmatter(
        "---\ntitle: ffuf\ntool: ffuf\n---\n\n# ffuf\n\nBody.\n"
    )
    assert meta == {"title": "ffuf", "tool": "ffuf"}
    assert body.startswith("# ffuf")
    assert "---" not in body


def test_document_without_frontmatter_is_untouched() -> None:
    assert markdown_clean.split_frontmatter("# Title\n\nBody\n") == (
        {},
        "# Title\n\nBody\n",
    )


def test_leading_horizontal_rule_is_not_frontmatter() -> None:
    """An upstream page may legitimately open with a rule."""
    text = "---\n\nnot metadata, just a rule\n"
    meta, _body = markdown_clean.split_frontmatter(text)
    assert meta == {}


def test_malformed_frontmatter_fails_loudly() -> None:
    """A broken header is a content bug, not something to guess past."""
    with pytest.raises(IngestError):
        markdown_clean.split_frontmatter("---\njust a string\n---\n\nbody\n")


# --- the source ----------------------------------------------------------


def test_authored_content_is_always_in_scope() -> None:
    assert webscope.in_scope(sources.AUTHORED, "Tools/anything.md")
    assert webscope.in_scope(sources.AUTHORED, "Commands/deep/page.md")


def test_authored_source_is_never_deferred(content_root: Path) -> None:
    report = sync(content_root)
    assert sources.AUTHORED.label() not in {src for src, _ in report.deferred}


def test_authored_path_is_outside_the_generated_snapshot() -> None:
    """`content/` is rebuilt from scratch by ingest; authored input must
    not live inside it or a rebuild would destroy it."""
    from app.config import AUTHORED_PATH, CONTENT_PATH

    assert not str(AUTHORED_PATH).startswith(str(CONTENT_PATH))


# --- the ingested entry --------------------------------------------------


def test_frontmatter_drives_the_entry_metadata(content_root: Path) -> None:
    sync(content_root)
    entry = store.load_index(content_root)[ENTRY_ID]
    assert entry.title == "ffuf"
    assert entry.category == "Tools"
    assert entry.tool == "ffuf"
    assert entry.vuln_class == "Content Discovery"
    assert "fuzzing" in entry.tags and "recon" in entry.tags


def test_authored_entry_is_attributed_as_original(content_root: Path) -> None:
    """Not PayloadsAllTheThings or HackTricks — written here."""
    sync(content_root)
    entry = store.load_index(content_root)[ENTRY_ID]
    assert entry.source_repo == "Opcode (authored)"
    assert entry.source_license == "GPL-3.0-or-later"
    assert entry.source_url == "", "authored content has no upstream link"


def test_frontmatter_is_not_rendered_into_the_body(content_root: Path) -> None:
    sync(content_root)
    body = store.load_index(content_root)[ENTRY_ID].body_md
    assert not body.lstrip().startswith("---")
    assert "category: Tools" not in body
    assert body.lstrip().startswith("# ffuf")


def test_authored_page_without_frontmatter_falls_back_to_the_path(
    content_root: Path,
) -> None:
    sync(content_root)
    entry = store.load_index(content_root)["opcode/Commands/plain.md"]
    assert entry.title == "Plain Authored Page", "H1 used when no frontmatter"
    assert entry.category == "Tools", "source default category"


def test_shell_blocks_are_examined_by_the_zsh_pass(content_root: Path) -> None:
    """A fence with no language is skipped by both normalization and
    highlighting, so authored shell must be tagged."""
    from ingestion import fences, zshnorm

    sync(content_root)
    body = store.load_index(content_root)[ENTRY_ID].body_md
    code = [s for s in fences.parse(body) if s.kind == fences.CODE]
    assert code, "no code blocks found"
    assert all(s.lang in zshnorm.SHELL_LANGS for s in code)
    assert all(
        zshnorm.normalize_shell(s.text) == s.text for s in code
    ), "authored shell should already be zsh-clean"


# --- contract over the real authored/ directory -------------------------
#
# These lint the repository's own authored pages rather than the synthetic
# fixtures. They read repo files only — no external clone — so they stay
# deterministic.

REPO_AUTHORED = Path(__file__).resolve().parent.parent / "authored"


def _authored_pages() -> list[Path]:
    """Every authored content page.

    ``README.md`` is the authoring guide, not a content page: it is
    excluded from ingestion by the source and so is excluded here too.
    """
    return [
        path
        for path in sorted(REPO_AUTHORED.rglob("*.md"))
        if path.name not in sources.AUTHORED.skip_rel
    ]


def test_repo_has_authored_pages() -> None:
    assert _authored_pages(), "authored/ is empty"


@pytest.mark.parametrize("page", _authored_pages(), ids=lambda p: p.name)
def test_every_authored_page_declares_its_metadata(page: Path) -> None:
    """Without frontmatter a page falls back to path inference and can
    quietly drop out of the tool filter."""
    meta, body = markdown_clean.split_frontmatter(page.read_text(encoding="utf-8"))
    assert meta, f"{page.name} has no frontmatter"
    for field in ("title", "category"):
        assert meta.get(field), f"{page.name} is missing '{field}'"
    assert meta["category"] in ("Payloads", "Commands", "Tools")
    # `tool` drives the tool filter, so a Tools page without one would be
    # unreachable there. Other categories cover techniques and
    # methodology, which are not about a particular binary.
    if meta["category"] == "Tools":
        assert meta.get("tool"), f"{page.name} is a Tools page with no 'tool'"
    assert body.lstrip().startswith("#"), "body should open with a heading"


@pytest.mark.parametrize("page", _authored_pages(), ids=lambda p: p.name)
def test_authored_shell_fences_are_tagged(page: Path) -> None:
    """An untagged fence is skipped by both the zsh pass and highlighting,
    so it silently renders as a plain grey block."""
    from ingestion import fences

    _meta, body = markdown_clean.split_frontmatter(page.read_text(encoding="utf-8"))
    untagged = [s for s in fences.parse(body) if s.kind == fences.CODE and not s.lang]
    assert not untagged, f"{page.name} has {len(untagged)} untagged fence(s)"


@pytest.mark.parametrize("page", _authored_pages(), ids=lambda p: p.name)
def test_authored_shell_is_already_zsh_clean(page: Path) -> None:
    """Authored content is written by hand, so the normalization pass
    should have nothing to do."""
    from ingestion import fences, zshnorm

    _meta, body = markdown_clean.split_frontmatter(page.read_text(encoding="utf-8"))
    dirty = [
        s
        for s in fences.parse(body)
        if s.kind == fences.CODE
        and s.lang in zshnorm.SHELL_LANGS
        and zshnorm.normalize_shell(s.text) != s.text
    ]
    assert not dirty, f"{page.name} has {len(dirty)} block(s) needing zsh cleanup"


@pytest.mark.parametrize("page", _authored_pages(), ids=lambda p: p.name)
def test_authored_image_references_resolve(page: Path) -> None:
    """Authored images are kept at ingest, so a reference to a file that
    was never shipped would render as a broken icon in the app."""
    import re

    static = REPO_AUTHORED.parent / "app" / "static"
    _meta, body = markdown_clean.split_frontmatter(page.read_text(encoding="utf-8"))
    missing = []
    for src in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", body, re.S):
        assert src.startswith("/static/"), f"{page.name}: {src} is not local"
        if not (static / src[len("/static/") :]).is_file():
            missing.append(src)
    assert not missing, f"{page.name} references missing images: {missing}"


def test_authored_tools_have_distinct_tool_tags() -> None:
    """Two pages sharing a tool tag would collapse in the tool filter."""
    tools = []
    for page in _authored_pages():
        meta, _body = markdown_clean.split_frontmatter(page.read_text(encoding="utf-8"))
        if meta.get("category") == "Tools":
            tools.append(meta.get("tool"))
    assert len(tools) == len(set(tools)), f"duplicate tool tags: {tools}"


def test_line_continuations_survive_ingestion(content_root: Path) -> None:
    sync(content_root)
    body = store.load_index(content_root)[ENTRY_ID].body_md
    assert "\\\n" in body, "line continuation lost"
    assert " \\ \n" not in body, "trailing space after a continuation"
