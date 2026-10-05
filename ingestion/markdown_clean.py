# SPDX-License-Identifier: GPL-3.0-or-later
"""Normalize upstream markdown into portable, self-contained content.

Two upstream dialects need flattening before the content is renderable
offline:

* **HackTricks** is an mdBook, so it carries preprocessor directives
  (``{{#include}}``, ``{{#ref}}``, ``{{#tabs}}``, ``{{#file}}``) that mean
  nothing outside its build. Every one of the 2134 ``{{#include}}``
  occurrences in the tree resolves to the same training-banner page, so
  they are dropped rather than inlined.
* **Images** are stripped from both sources. The screenshots live outside
  the ingested text, and Opcode makes no outbound requests, so a kept
  reference would render as a broken icon — visual noise in an app whose
  point is low visual noise.

Every transform runs on prose only. Payload text inside a fence may
legitimately contain ``{{...}}`` (SSTI probes) or ``![`` and must survive
byte-identical, which is why :mod:`ingestion.fences` draws the boundary.
"""

from __future__ import annotations

import re
from typing import Any

import yaml

from app.errors import IngestError
from ingestion import fences

_INCLUDE_LINE_RE = re.compile(r"^[ \t]*\{\{#include[^}]*\}\}[ \t]*$", re.MULTILINE)
_REF_BLOCK_RE = re.compile(
    r"^[ \t]*\{\{#ref\}\}[ \t]*\n(.*?)\n[ \t]*\{\{#endref\}\}[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
_TAB_NAME_RE = re.compile(r"\{\{#tab\s+name=\"(.*?)\"\}\}")
_MARKER_LINE_RE = re.compile(
    r"^[ \t]*\{\{#(?:tabs|endtabs|endtab|file|endfile)\}\}[ \t]*$",
    re.MULTILINE,
)
_RESIDUAL_MARKER_RE = re.compile(r"\{\{#/?[a-z][^}]*\}\}")

_FIGURE_RE = re.compile(r"<figure\b.*?</figure>", re.DOTALL | re.IGNORECASE)
_IMG_TAG_RE = re.compile(r"<img\b[^>]*/?>", re.IGNORECASE)
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
#: Obsidian wiki-embed (``![[file.png]]``). Not CommonMark, so the plain
#: image pattern above does not match it and it would survive ingestion to
#: render as literal ``![[file.png]]`` text. Notes written in Obsidian use
#: it routinely.
_WIKI_EMBED_RE = re.compile(r"!\[\[[^\]]*\]\]")
_BLANK_RUN_RE = re.compile(r"\n{3,}")

_H1_RE = re.compile(r"^#[ \t]+(.+?)[ \t]*$", re.MULTILINE)
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_INLINE_NOISE_RE = re.compile(r"[*_`]")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _reference_line(match: re.Match[str]) -> str:
    """Render an mdBook ``{{#ref}}`` target as a plain reference note.

    An external URL becomes a real link. A relative in-book path becomes
    inline code, not a link: it would not resolve in Opcode, and emitting
    a dead link would be worse than naming the page.
    """
    target = match.group(1).strip()
    if target.startswith(("http://", "https://")):
        return f"> Reference: [{target}]({target})"
    return f"> Reference: `{target}`"


def _strip_mdbook(text: str) -> str:
    """Flatten mdBook preprocessor directives in one prose run."""
    out = _INCLUDE_LINE_RE.sub("", text)
    out = _REF_BLOCK_RE.sub(_reference_line, out)
    out = _TAB_NAME_RE.sub(r"**\1**", out)
    out = _MARKER_LINE_RE.sub("", out)
    return _RESIDUAL_MARKER_RE.sub("", out)


def _strip_images(text: str) -> str:
    """Remove figure blocks, ``<img>`` tags, and image embeds.

    Covers both CommonMark ``![alt](src)`` and Obsidian ``![[file]]``
    syntax; the image files are not ingested, so either would render as a
    broken reference or as literal text.
    """
    out = _FIGURE_RE.sub("", text)
    out = _IMG_TAG_RE.sub("", out)
    out = _WIKI_EMBED_RE.sub("", out)
    return _MD_IMAGE_RE.sub("", out)


def _clean_prose(text: str, *, mdbook: bool, strip_images: bool) -> str:
    """Apply the prose-only transforms."""
    out = _strip_mdbook(text) if mdbook else text
    return _strip_images(out) if strip_images else out


def clean(text: str, *, mdbook: bool, strip_images: bool = True) -> str:
    """Clean one upstream document.

    Args:
        text: Raw upstream markdown.
        mdbook: True for HackTricks pages, which carry mdBook directives.
            PayloadsAllTheThings has none, and its ``{{BaseURL}}`` /
            ``{% %}`` strings are payload content, so it is never run
            through the directive stripper.
        strip_images: Remove image references. True for upstream sources,
            whose image *files* are not ingested — a kept reference there
            would render as a broken icon. Authored content sets this
            False: its images ship in ``app/static/`` alongside the page,
            so they resolve locally and need no outbound request.

    Returns:
        Cleaned markdown with runs of blank lines collapsed and no
        leading/trailing blank lines.
    """
    segments = fences.parse(text)
    for segment in segments:
        if segment.kind != fences.PROSE:
            continue
        segment.replace_text(
            _clean_prose(segment.text, mdbook=mdbook, strip_images=strip_images)
        )
    rendered = fences.render(segments)
    return _BLANK_RUN_RE.sub("\n\n", rendered).strip("\n")


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Split a leading ``---`` YAML frontmatter block from the body.

    Only authored content carries frontmatter; upstream pages have none,
    and a document that merely *starts* with a horizontal rule is left
    alone. Metadata is explicit there because an authored file has no
    upstream path to infer a title, category, or tool from.

    Args:
        text: Raw file contents.

    Returns:
        ``(metadata, body)``. Metadata is empty when there is no
        frontmatter block.

    Raises:
        IngestError: If the block is present but is not a YAML mapping.
            A malformed header is a content bug, not something to guess
            past.
    """
    if not text.startswith("---"):
        return {}, text
    rest = text[3:].lstrip("\r\n")
    end = rest.find("\n---")
    if end < 0:
        return {}, text
    raw_meta = rest[:end]
    body = rest[end + len("\n---") :].lstrip("\r\n")
    try:
        meta = yaml.safe_load(raw_meta)
    except yaml.YAMLError as exc:
        raise IngestError(f"invalid frontmatter: {exc}") from exc
    if meta is None:
        return {}, body
    if not isinstance(meta, dict):
        raise IngestError("frontmatter must be a YAML mapping")
    return meta, body


def plain_inline(text: str) -> str:
    """Reduce inline markdown/HTML to plain text for a title.

    Args:
        text: Heading source, possibly holding links, emphasis, code
            spans, or raw tags.

    Returns:
        Collapsed single-line plain text.
    """
    out = _LINK_RE.sub(r"\1", text or "")
    out = _HTML_TAG_RE.sub("", out)
    out = _INLINE_NOISE_RE.sub("", out)
    return " ".join(out.split())


def extract_title(text: str) -> str:
    """Return the document's first H1 as plain text.

    Args:
        text: Cleaned or raw markdown.

    Returns:
        The heading text, or ``""`` when the document has no H1 outside
        a code fence.
    """
    for segment in fences.parse(text):
        if segment.kind != fences.PROSE:
            continue
        match = _H1_RE.search(segment.text)
        if match:
            title = plain_inline(match.group(1))
            if title:
                return title
    return ""
