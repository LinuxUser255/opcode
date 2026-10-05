# SPDX-License-Identifier: GPL-3.0-or-later
"""Upstream-dialect flattening, and the fence boundary it must respect."""

from __future__ import annotations

from ingestion import fences, markdown_clean


def test_strips_mdbook_include() -> None:
    out = markdown_clean.clean(
        "# T\n\n{{#include ../../banners/hacktricks-training.md}}\n\nBody\n",
        mdbook=True,
    )
    assert "{{#include" not in out
    assert "Body" in out


def test_ref_block_becomes_reference_line() -> None:
    out = markdown_clean.clean(
        "{{#ref}}\nhttps://example.com/x\n{{#endref}}\n", mdbook=True
    )
    assert out == "> Reference: [https://example.com/x](https://example.com/x)"


def test_internal_ref_is_code_not_a_dead_link() -> None:
    out = markdown_clean.clean("{{#ref}}\nother-page.md\n{{#endref}}\n", mdbook=True)
    assert out == "> Reference: `other-page.md`"
    assert "](" not in out


def test_tabs_become_labels() -> None:
    out = markdown_clean.clean(
        '{{#tabs}}\n{{#tab name="Linux"}}\nbody\n{{#endtab}}\n{{#endtabs}}\n',
        mdbook=True,
    )
    assert "**Linux**" in out
    assert "{{#" not in out


def test_images_are_stripped() -> None:
    out = markdown_clean.clean(
        'a ![shot](../images/x.png) b\n\n<figure><img src="y.png"></figure>\n',
        mdbook=True,
    )
    assert "![" not in out
    assert "<img" not in out
    assert "<figure" not in out
    assert "a  b" in out


def test_fenced_payload_content_survives_byte_identical() -> None:
    """SSTI probes and image-like syntax inside a fence are content."""
    doc = (
        "# T\n\nprose\n\n```\n{{#include evil}}\n{{7*7}}\n![x](y)\n"
        "{% for x in y %}\n```\n"
    )
    out = markdown_clean.clean(doc, mdbook=True)
    code = [s for s in fences.parse(out) if s.kind == fences.CODE][0]
    assert code.text == "{{#include evil}}\n{{7*7}}\n![x](y)\n{% for x in y %}"


def test_authored_images_are_kept() -> None:
    """Upstream images are stripped because their files are not ingested.
    Authored pages ship theirs under app/static/, so they resolve."""
    doc = "text\n\n![a tree](/static/img/x.png)\n\nmore\n"
    assert "/static/img/x.png" in markdown_clean.clean(
        doc, mdbook=False, strip_images=False
    )
    assert "/static/img/x.png" not in markdown_clean.clean(doc, mdbook=False)


def test_obsidian_wiki_embeds_are_stripped() -> None:
    """``![[file.png]]`` is Obsidian syntax, not CommonMark, so the plain
    image pattern misses it and it would survive as literal text."""
    out = markdown_clean.clean("before\n\n![[sqli-tree.png]]\n\nafter\n", mdbook=False)
    assert "![[" not in out
    assert "sqli-tree.png" not in out
    assert "before" in out and "after" in out


def test_payloads_source_keeps_template_syntax_in_prose() -> None:
    """PayloadsAllTheThings has no mdBook directives; its ``{{...}}``
    strings are payload text and must not be stripped."""
    out = markdown_clean.clean("Use {{BaseURL}} and {{7*7}}\n", mdbook=False)
    assert out == "Use {{BaseURL}} and {{7*7}}"


def test_collapses_blank_runs() -> None:
    assert markdown_clean.clean("a\n\n\n\n\nb\n", mdbook=False) == "a\n\nb"


def test_extract_title() -> None:
    assert markdown_clean.extract_title("# Hello **World**\n") == "Hello World"
    assert markdown_clean.extract_title("## only h2\n") == ""


def test_extract_title_ignores_fenced_heading() -> None:
    assert markdown_clean.extract_title("```\n# not a title\n```\n\n# Real\n") == "Real"


def test_plain_inline_flattens_links_and_tags() -> None:
    assert markdown_clean.plain_inline("[a](http://x) `b` <em>c</em>") == "a b c"
