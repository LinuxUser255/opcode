# SPDX-License-Identifier: GPL-3.0-or-later
"""The site-wide type scale.

The stylesheet is the single place font sizes are set, so these assert the
contract that makes that work: a 16px (12pt) root, every other size a rem
multiple of it, and no page-level px override to drift out of scale.
"""

from __future__ import annotations

import re
from pathlib import Path

CSS = (
    Path(__file__).resolve().parent.parent / "app" / "static" / "style.css"
).read_text(encoding="utf-8")

#: Strip comments so prose about font sizes is not mistaken for a rule.
RULES = re.sub(r"/\*.*?\*/", "", CSS, flags=re.DOTALL)


def _token(name: str) -> str:
    match = re.search(rf"--{name}:\s*([^;]+);", RULES)
    assert match, f"missing token --{name}"
    return match.group(1).strip()


def test_root_font_size_is_at_least_12pt() -> None:
    assert _token("fs-base") == "16px"
    assert "font-size: var(--fs-base)" in RULES


def test_body_uses_the_base_size() -> None:
    assert "font: var(--fs-body)/1.6 var(--sans)" in RULES
    assert _token("fs-body") == "1rem"


def test_no_px_font_sizes_outside_the_root() -> None:
    """Every size is a rem multiple, so one token rescales the whole app."""
    px = [
        decl
        for decl in re.findall(r"font-size:\s*[^;]+;", RULES)
        if "px" in decl and "--fs-base" not in decl
    ]
    assert not px, f"px font-size declarations found: {px}"


def test_headings_scale_above_the_body() -> None:
    """Page title, section heading, and content headings all step up."""
    for name, expected in (
        ("fs-3xl", 1.75),
        ("fs-2xl", 1.5),
        ("fs-xl", 1.3125),
        ("fs-lg", 1.25),
        ("fs-md", 1.0625),
    ):
        value = float(_token(name).removesuffix("rem"))
        assert value == expected, name
        assert value > 1.0, f"{name} must exceed the body size"


def test_page_and_content_headings_use_scale_tokens() -> None:
    for rule in (
        "h1 { font-size: var(--fs-3xl)",
        "h2 { font-size: var(--fs-lg)",
        ".md h1 { font-size: var(--fs-2xl)",
        ".md h2 { font-size: var(--fs-xl)",
        ".md h3 { font-size: var(--fs-md)",
        ".md h4, .md h5, .md h6 { font-size: var(--fs-body)",
    ):
        assert rule in RULES, rule


def test_code_is_not_stepped_down() -> None:
    """Code blocks are a common place a smaller default survives."""
    assert (
        "code, pre, kbd { font-family: var(--mono); font-size: var(--fs-body); }"
        in RULES
    )
    assert ".highlighttable td.linenos pre" in RULES
    gutter = RULES.split(".highlighttable td.linenos pre")[1].split("}")[0]
    assert "var(--fs-body)" in gutter


def test_table_cells_are_set_explicitly() -> None:
    """Table text must not fall back to a UA stylesheet's smaller size."""
    for selector in (".md table", ".md th, .md td", "table.sources"):
        block = RULES.split(selector)[1].split("}")[0]
        assert "font-size: var(--fs-body)" in block, selector


def test_nav_and_search_inherit_the_scale() -> None:
    assert ".top nav a { color: var(--fg-muted); font-size: var(--fs-sm); }" in RULES
    assert "input.search-main" in RULES, "search field needs element qualification"
    assert "font: inherit" in RULES, "controls inherit the body size"


def test_search_field_beats_the_shared_control_rule() -> None:
    """`input[type="search"] { font: inherit }` is (0,1,1); a bare
    `.search-main` is (0,1,0) and would lose, holding the field at body
    size. The element-qualified selector ties and wins on source order."""
    assert not re.search(
        r"(?<!input)\.search-main\s*\{", RULES
    ), "a bare .search-main rule would lose to the shared control rule"
    control = RULES.index('input[type="search"], select, button, .ghost')
    main = RULES.index("input.search-main")
    assert control < main, "qualified rule must come later to win the tie"


def test_code_surface_uses_github_values() -> None:
    """Block background and border come from GitHub's palette, matching the
    `github-dark` Pygments theme rather than invented colours."""
    assert _token("code-bg") == "#0d1117"
    assert _token("code-border") == "#30363d"
    block = RULES.split(".code-block {")[1].split("}")[0]
    assert "background: var(--code-bg)" in block
    assert "border: 1px solid var(--code-border)" in block


def test_wrapper_owns_the_code_surface() -> None:
    """Pygments sets its own background on .highlight; the wrapper wins so
    there is a single place to change the surface."""
    block = RULES.split(".code-block .highlight,")[1].split("}")[0]
    assert "background: transparent" in block


def test_code_text_is_not_bold_italic_or_underlined() -> None:
    """The reported symptom. Colour alone carries meaning, as on GitHub."""
    block = RULES.split(".code-block .highlight span,")[1].split("}")[0]
    assert "font-weight: 400" in block
    assert "font-style: normal" in block
    assert "text-decoration: none" in block


def test_inline_code_is_an_inset_chip() -> None:
    block = RULES.split(".md :not(pre) > code {")[1].split("}")[0]
    assert "background: var(--code-inline-bg)" in block
    assert "border-radius: var(--radius)" in block
    assert "padding: 0.2em 0.4em" in block
    assert "font-weight: 400" in block


def test_copy_button_is_visible_at_rest() -> None:
    """It existed before but sat at opacity 0 until hover, so it read as
    missing."""
    block = RULES.split(".copy-btn {")[1].split("}")[0]
    assert "position: absolute" in block
    assert "top: 8px" in block and "right: 8px" in block
    opacity = re.search(r"opacity:\s*([\d.]+)", block)
    assert opacity and float(opacity.group(1)) > 0, "button invisible at rest"


def test_long_lines_fade_out_before_the_copy_button() -> None:
    """A horizontally scrolling first line would otherwise run ragged past
    the button to the block edge."""
    block = RULES.split(".code-block::after {")[1].split("}")[0]
    assert "linear-gradient" in block
    assert "pointer-events: none" in block
    assert "z-index: 1" in block, "must sit under the button's z-index 2"


def test_copy_button_is_opaque_over_scrolling_code() -> None:
    """A translucent button lets overflowing code show through it."""
    block = RULES.split(".copy-btn {")[1].split("}")[0]
    assert "opacity: 1" in block
    assert "background: var(--canvas-subtle)" in block


def test_copy_button_swaps_icons_via_css() -> None:
    assert ".copy-btn .icon-check { display: none; }" in RULES
    assert ".copy-btn.copied .icon-copy { display: none; }" in RULES


def test_code_padding_clears_the_copy_button() -> None:
    block = RULES.split(".code-block pre {")[1].split("}")[0]
    padding = re.search(r"padding:\s*([^;]+);", block)
    assert padding, "code padding not set"
    right = padding.group(1).split()[1]
    assert int(right.removesuffix("px")) >= 40, "first line would run under the button"


def test_micro_labels_scale_up_too() -> None:
    """Chips and eyebrow labels are UI affordances, not body copy, but they
    still scale with the base rather than staying at a fixed px size."""
    assert float(_token("fs-xs").removesuffix("rem")) >= 0.8125
    assert float(_token("fs-sm").removesuffix("rem")) >= 0.9375
