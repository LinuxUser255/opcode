# SPDX-License-Identifier: GPL-3.0-or-later
"""Markdown → HTML for stored entry bodies.

Adapted from the Interview Prep renderer: the Markdown configuration,
Pygments highlighting, copy-button wrapping, heading-anchor aliasing, and
the GFM list/checkbox preprocessing fix are carried over. Branding
placeholders, honesty badges, and quiz formatting are not part of Opcode.
"""

from __future__ import annotations

import html
import re

import markdown
from markdown.extensions.codehilite import CodeHiliteExtension
from pygments.formatters import HtmlFormatter

#: Pygments style for code blocks. Chosen to sit with the GitHub Dark
#: Dimmed UI palette. ``tests/test_render.py`` asserts it resolves, so a
#: Pygments upgrade that drops it fails loudly instead of falling back.
CODE_STYLE = "github-dark"

MD = markdown.Markdown(
    extensions=[
        "extra",
        "sane_lists",
        # `pymdownx.superfences` replaces the stock `fenced_code`, which
        # cannot see a fence that is **indented inside a list item**:
        #
        #     - [ ] Spawn a PTY:
        #
        #       ```bash
        #       python3 -c 'import pty'
        #       ```
        #
        # That is valid CommonMark/GFM and is how upstream pages write
        # commands under checklist steps. `fenced_code` left the backticks
        # as literal text, the inline processor turned them into a single
        # `<code>` span, and the whole block rendered as grey inline text
        # with no highlighting and no copy button. 369 fences across 49
        # entries in three sources were affected. `extra` pulls in
        # `fenced_code`, so superfences is listed after it to win.
        "pymdownx.superfences",
        # No line numbers: GitHub renders markdown code fences without a
        # gutter, and the numbers are visual noise in a reference app whose
        # point is to be scanned quickly. Flip to True to restore them —
        # the gutter styling is still in style.css.
        CodeHiliteExtension(linenums=False, guess_lang=False, css_class="highlight"),
        "pymdownx.tasklist",
        "toc",
    ],
    extension_configs={
        "pymdownx.tasklist": {"clickable_checkbox": False},
    },
    output_format="html",
)

_TABLE_RE = re.compile(r'<table class="highlighttable">[\s\S]*?</table>')
_DIV_RE = re.compile(r'<div class="highlight">[\s\S]*?</div>')


def pygments_css() -> str:
    """Return Pygments CSS for the code theme.

    The argument is a **single** selector on purpose. ``get_style_defs``
    prefixes every token rule with whatever string it is given, so passing
    a comma-separated list like ``".highlight, .highlighttable"`` emits
    ``.highlight, .highlighttable .k { ... }`` — a selector *list* whose
    first member is a bare ``.highlight``. All 81 token rules then apply
    to the block container itself, cascading ``font-weight: bold`` (from
    keywords), ``font-style: italic`` (comments), ``text-decoration:
    underline``, a single winning ``color``, and ``.gi``'s green
    background onto the whole block. That renders every code block bold,
    italic, underlined, monochrome, and green-edged.

    Returns:
        Token CSS scoped under ``.highlight``.
    """
    return HtmlFormatter(style=CODE_STYLE).get_style_defs(".highlight")


#: Copy-to-clipboard control, GitHub's pattern: an icon button in the
#: block's top-right corner. Both glyphs ship in the markup and CSS swaps
#: them on the ``copied`` class, so the click handler only toggles a class
#: and never rewrites the button's contents.
_COPY_BUTTON = (
    '<button type="button" class="copy-btn" aria-label="Copy code">'
    '<svg class="icon-copy" width="16" height="16" viewBox="0 0 16 16"'
    ' aria-hidden="true" focusable="false">'
    '<rect x="5.5" y="5.5" width="9" height="9" rx="2" fill="none"'
    ' stroke="currentColor" stroke-width="1.5"/>'
    '<path d="M3.5 10.5h-1A1.5 1.5 0 0 1 1 9V2.5A1.5 1.5 0 0 1 2.5 1H9'
    'a1.5 1.5 0 0 1 1.5 1.5v1" fill="none" stroke="currentColor"'
    ' stroke-width="1.5" stroke-linecap="round"/></svg>'
    '<svg class="icon-check" width="16" height="16" viewBox="0 0 16 16"'
    ' aria-hidden="true" focusable="false">'
    '<path d="M2.5 8.5l3.5 3.5 7.5-7.5" fill="none" stroke="currentColor"'
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
    "</svg></button>"
)


def _wrap_code(match: re.Match[str]) -> str:
    block = match.group(0)
    if 'class="code-block"' in block:
        return block
    return f'<div class="code-block">{_COPY_BUTTON}{block}</div>'


def wrap_code_blocks(html_out: str) -> str:
    """Wrap highlighted blocks with a copy button without nesting wrappers.

    Args:
        html_out: HTML produced by Markdown or Pygments.

    Returns:
        HTML with ``div.code-block`` around each highlight table/div.
    """
    html_out = _TABLE_RE.sub(_wrap_code, html_out)
    chunks: list[str] = []
    last = 0
    for match in _DIV_RE.finditer(html_out):
        before = html_out[last : match.start()]
        chunks.append(before)
        tail = before[-240:]
        if "code-block" in tail and "</div>" not in tail.split("code-block")[-1]:
            chunks.append(match.group(0))
        elif 'class="code">' in tail[-80:]:
            chunks.append(match.group(0))
        else:
            chunks.append(_wrap_code(match))
        last = match.end()
    chunks.append(html_out[last:])
    return "".join(chunks)


def _flatten_toc(tokens: list[dict[str, object]]) -> list[dict[str, object]]:
    """Flatten the ``toc`` extension's nested token tree into one list.

    Args:
        tokens: ``Markdown.toc_tokens`` after a conversion.

    Returns:
        Every heading token, parents before children, in document order.
    """
    flat: list[dict[str, object]] = []
    for token in tokens:
        flat.append(token)
        children = token.get("children")
        if isinstance(children, list):
            flat.extend(_flatten_toc(children))
    return flat


def _github_slugify(text: str) -> str:
    """Slugify heading text the way GitHub renders a Markdown ToC link.

    Ingested pages carry intra-document links written against GitHub's
    slugify (strip punctuation, spaces to hyphens, no collapsing of
    doubled hyphens) while the ``toc`` extension uses its own. Both must
    resolve — see :func:`_add_heading_anchor_aliases`.

    Args:
        text: Heading text from a ``toc`` token (already HTML-escaped).

    Returns:
        A GitHub-style slug.
    """
    unescaped = html.unescape(text)
    stripped = re.sub(r"[^\w\- ]", "", unescaped.lower())
    return stripped.replace(" ", "-")


_HEADING_ID_RE = re.compile(r'(<h[1-6]\b[^>]*\bid=")([^"]+)(")')


def _add_heading_anchor_aliases(
    html_out: str, toc_tokens: list[dict[str, object]]
) -> str:
    """Insert an extra anchor before each heading for its GitHub-style slug.

    Upstream pages link to ``#some-heading`` assuming GitHub's slugify,
    which disagrees with the ``toc`` extension's whenever a heading holds
    punctuation. Rather than pick one and break the other, both ids
    resolve: the heading keeps its ``toc`` id and a zero-width
    ``<a id="...">`` is inserted before it when the GitHub slug differs.

    Args:
        html_out: HTML already produced by ``MD.convert``.
        toc_tokens: ``Markdown.toc_tokens`` from that same conversion.

    Returns:
        HTML with alias anchors inserted. Unchanged if no id differs.
    """
    if not toc_tokens:
        return html_out
    alt_by_id = {}
    used_ids = {tok["id"] for tok in _flatten_toc(toc_tokens)}
    for token in _flatten_toc(toc_tokens):
        alt = _github_slugify(str(token["name"]))
        if alt and alt != token["id"] and alt not in used_ids:
            alt_by_id[token["id"]] = alt
            used_ids.add(alt)
    if not alt_by_id:
        return html_out

    def _insert_alias(match: re.Match[str]) -> str:
        heading_id = match.group(2)
        alt = alt_by_id.get(heading_id)
        if not alt:
            return match.group(0)
        return f'<a id="{alt}"></a>{match.group(0)}'

    return _HEADING_ID_RE.sub(_insert_alias, html_out)


_FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
# GFM: a new list may interrupt a paragraph. Unordered markers always can;
# ordered lists only when they start at 1 (CommonMark 5.3 / GFM).
_LIST_INTERRUPT_RE = re.compile(r"^ {0,3}(?:[*+-]|1\.) +")
_LIST_ITEM_RE = re.compile(r"^ {0,3}(?:[*+-]|\d+\.) +")


def _ensure_gfm_list_interrupt(text: str) -> str:
    """Insert a blank line so a list can start after a paragraph (GFM).

    Python-Markdown splits on blank lines and only treats a block as a list
    when the *first* line matches a list marker. CommonMark/GFM allow a
    bullet list (and an ordered list starting at ``1.``) to interrupt a
    paragraph with no blank line. Neither the core list processors nor
    ``sane_lists`` / ``pymdownx.tasklist`` expose a setting for that, so
    the source is normalized here before ``MD.convert``.

    Without this, upstream pages that write a checkbox or bullet list
    directly under a sentence render as one run-on paragraph.

    Fenced code is left untouched. Lines already inside a list block are
    left untouched so a wrapped list item is not split into two lists.

    Args:
        text: Markdown body.

    Returns:
        Markdown with a blank line inserted before any interrupting list.
    """
    if not text:
        return text
    out: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    block_is_list = False
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip("\r\n")
        nl = raw[len(line) :]
        fence = _FENCE_RE.match(line)
        if fence:
            marker = fence.group(2)
            char = marker[0]
            length = len(marker)
            info = (fence.group(3) or "").strip()
            boundary = False
            if not in_fence:
                in_fence = True
                fence_char = char
                fence_len = length
                boundary = True
            elif char == fence_char and length >= fence_len and not info:
                in_fence = False
                fence_char = ""
                fence_len = 0
                boundary = True
            if boundary:
                block_is_list = False
                out.append(raw)
                continue
        if in_fence:
            out.append(raw)
            continue
        if not line.strip():
            block_is_list = False
            out.append(raw)
            continue
        is_interrupt = bool(_LIST_INTERRUPT_RE.match(line))
        is_item = bool(_LIST_ITEM_RE.match(line))
        if is_interrupt and not block_is_list and out and out[-1].strip():
            out.append(nl or "\n")
        if is_item:
            block_is_list = True
        out.append(raw)
    return "".join(out)


def render_markdown(text: str) -> str:
    """Convert a stored entry body to HTML with highlighted, copyable fences.

    Args:
        text: Stored markdown body.

    Returns:
        HTML string. Empty input yields empty HTML.
    """
    MD.reset()
    prepared = _ensure_gfm_list_interrupt(text or "")
    html_out = MD.convert(prepared)
    toc_tokens = getattr(MD, "toc_tokens", [])
    html_out = _add_heading_anchor_aliases(html_out, toc_tokens)
    return wrap_code_blocks(html_out)


def render_code(source: str, language: str) -> str:
    """Syntax-highlighted, numbered block for a raw code body.

    Args:
        source: Raw file text.
        language: Pygments lexer name (``bash``, ``python``, …). An
            unknown name falls back to the plain-text lexer, which is a
            display choice, not a data decision.

    Returns:
        HTML with line numbers and a copy button.
    """
    from pygments import highlight
    from pygments.lexers import TextLexer, get_lexer_by_name
    from pygments.util import ClassNotFound

    try:
        lexer = get_lexer_by_name(language or "text", stripall=False)
    except ClassNotFound:
        lexer = TextLexer()
    formatter = HtmlFormatter(cssclass="highlight", nowrap=False)
    inner = highlight(source or "", lexer, formatter)
    return wrap_code_blocks(inner)
