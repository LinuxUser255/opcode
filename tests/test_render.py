# SPDX-License-Identifier: GPL-3.0-or-later
"""The markdown → HTML pipeline."""

from __future__ import annotations

import re

import pytest
from pygments.styles import get_style_by_name

from app.render import (
    CODE_STYLE,
    _ensure_gfm_list_interrupt,
    pygments_css,
    render_code,
    render_markdown,
)


def test_code_style_resolves() -> None:
    """Guards :data:`CODE_STYLE` against a Pygments upgrade dropping it,
    instead of silently falling back to another theme."""
    assert get_style_by_name(CODE_STYLE) is not None
    assert ".highlight" in pygments_css()


def test_token_css_never_targets_the_bare_container() -> None:
    """Regression: ``get_style_defs`` prefixes each rule with the string it
    is given, so a comma-separated argument emits a selector *list* whose
    first member is a bare ``.highlight``. Every token rule then applied to
    the block container, which rendered all code bold, italic, underlined,
    monochrome, and green-edged."""
    leaked = [
        line
        for line in pygments_css().split("\n")
        if line.startswith(".highlight,") or line.startswith(".highlight{")
    ]
    assert not leaked, f"token rules leaking onto the container: {leaked[:3]}"


def test_token_css_scopes_every_rule_under_highlight() -> None:
    """Exactly one rule may target the container — Pygments' own base rule
    setting the block background and foreground. Every other rule must be a
    descendant selector, or it styles the whole block instead of a token."""
    rules = [
        line
        for line in pygments_css().split("\n")
        if line.strip().startswith(".highlight")
    ]
    assert rules
    container = [line for line in rules if not line.startswith(".highlight .")]
    assert len(container) == 1, f"unexpected container rules: {container}"
    assert container[0].startswith(".highlight {")
    assert "background" in container[0] and "color" in container[0]
    for prop in ("font-weight", "font-style", "text-decoration"):
        assert prop not in container[0], f"{prop} would apply to all code"


def test_decorative_token_styling_stays_scoped() -> None:
    """Bold/italic/underline may exist in the theme, but only ever inside a
    descendant rule the stylesheet can neutralise."""
    for line in pygments_css().split("\n"):
        if any(
            prop in line for prop in ("font-weight", "font-style", "text-decoration")
        ):
            assert line.startswith(".highlight ."), line


def test_code_blocks_have_no_line_number_gutter() -> None:
    """GitHub renders markdown fences without a gutter."""
    html = render_markdown("```sql\nSELECT 1\n```\n")
    assert "highlighttable" not in html
    assert "linenos" not in html


def test_syntax_tokens_are_emitted_per_language() -> None:
    """A single colour for everything was the reported symptom."""
    html = render_markdown("```sql\nSELECT * FROM t WHERE a='b' -- c\n```\n")
    classes = set(re.findall(r'<span class="(\w+)">', html))
    assert "k" in classes, "SQL keywords not tokenised"
    assert len(classes) >= 4, f"too few distinct token types: {classes}"


def test_copy_button_carries_both_icons() -> None:
    """CSS swaps the glyphs, so the handler only toggles a class."""
    html = render_markdown("```bash\nls\n```\n")
    assert html.count('class="icon-copy"') == 1
    assert html.count('class="icon-check"') == 1
    assert 'aria-label="Copy code"' in html
    assert "<svg" in html and "</svg>" in html


def test_gfm_list_may_interrupt_a_paragraph() -> None:
    """GFM allows this; Python-Markdown alone renders it as one paragraph."""
    html = render_markdown("Some text\n- one\n- two\n")
    assert "<ul>" in html
    assert html.count("<li>") == 2


def test_ordered_list_interrupts_only_from_one() -> None:
    assert "<ol>" in render_markdown("Text\n1. first\n")
    assert "<ol>" not in render_markdown("Text\n3. third\n")


def test_interrupt_fix_leaves_fenced_content_alone() -> None:
    doc = "```\ntext\n- not a list\n```\n"
    assert _ensure_gfm_list_interrupt(doc) == doc


def test_interrupt_fix_does_not_split_a_wrapped_list_item() -> None:
    html = render_markdown("- item one\n- item two\n")
    assert html.count("<ul>") == 1


def test_task_checkboxes_render_and_are_display_only() -> None:
    html = render_markdown("- [x] done\n- [ ] todo\n")
    assert html.count("<input") == 2
    assert html.count("disabled") == 2


def test_fence_indented_inside_a_list_item_is_a_code_block() -> None:
    """The stock ``fenced_code`` extension cannot see a fence indented
    under a list item. It left the backticks as literal text, the inline
    processor turned them into one grey ``<code>`` span, and the command
    rendered with no highlighting and no copy button. 369 fences across
    49 entries in three sources hit this. ``pymdownx.superfences``
    handles it."""
    html = render_markdown(
        "- [ ] Spawn a PTY:\n\n  ```bash\n  python3 -c 'import pty'\n  ```\n"
    )
    assert html.count('class="code-block"') == 1
    assert html.count('class="copy-btn"') == 1
    assert "<span" in html, "not syntax highlighted"
    assert "```" not in html, "literal fence leaked into the output"


@pytest.mark.parametrize("indent", ["", " ", "  ", "   "])
def test_fences_at_every_legal_indent_render_as_blocks(indent: str) -> None:
    """CommonMark allows 0-3 leading spaces on a fence."""
    doc = f"text:\n\n{indent}```bash\n{indent}ls -la\n{indent}```\n"
    assert render_markdown(doc).count('class="code-block"') == 1


def test_nested_list_fence_keeps_its_language() -> None:
    html = render_markdown("1. step\n\n   ```python\n   x = 1\n   ```\n")
    assert 'class="code-block"' in html
    assert "```" not in html


def test_untagged_fence_still_gets_block_styling() -> None:
    """No language means no highlighting, but it must still be a block
    with a copy button rather than inline text."""
    html = render_markdown("```\nsome command\n```\n")
    assert html.count('class="code-block"') == 1
    assert html.count('class="copy-btn"') == 1


def test_code_blocks_get_one_copy_button_each() -> None:
    html = render_markdown("```bash\nls\n```\n\n```python\nx=1\n```\n")
    assert html.count('class="code-block"') == 2
    assert html.count('class="copy-btn"') == 2
    assert not re.search(r'code-block[^>]*>\s*<div class="code-block"', html)


def test_syntax_highlighting_is_applied() -> None:
    html = render_markdown("```python\ndef f():\n    return 1\n```\n")
    assert "highlight" in html
    assert "<span" in html


def test_heading_anchor_aliases_are_added() -> None:
    """Upstream links assume GitHub's slugify; both ids must resolve."""
    html = render_markdown("## Foo — Bar\n")
    ids = re.findall(r'id="([^"]+)"', html)
    assert len(ids) >= 2
    assert len(set(ids)) == len(ids), "duplicate anchor id"


def test_render_code_falls_back_to_plain_text_for_unknown_lexer() -> None:
    html = render_code("some text", "not-a-real-language")
    assert "code-block" in html
    assert "some text" in html


def test_empty_input_is_safe() -> None:
    assert render_markdown("") == ""
    assert "code-block" in render_code("", "bash")


def test_html_in_source_is_preserved() -> None:
    """HackTricks pages carry raw <details>/<pre> blocks."""
    html = render_markdown("<details><summary>x</summary>\n\nbody\n\n</details>\n")
    assert "<details>" in html
