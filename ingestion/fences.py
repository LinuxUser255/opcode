# SPDX-License-Identifier: GPL-3.0-or-later
"""Split markdown into prose and fenced-code segments.

Both the zsh normalizer and the markdown cleaner need to touch exactly one
side of that boundary and leave the other byte-identical: the normalizer
rewrites shell code and must not reflow prose; the cleaner strips mdBook
directives and must not corrupt a payload that happens to contain
``{{#...}}`` or ``![`` inside a fence. One parser serves both.

Line endings are normalized to ``\\n`` at parse time; that is the only
change :func:`render` can introduce on an untouched document.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")

PROSE = "prose"
CODE = "code"


@dataclass
class Segment:
    """A run of prose lines, or one fenced code block.

    Attributes:
        kind: :data:`PROSE` or :data:`CODE`.
        lines: Prose lines, or the code body without its fence lines.
        lang: Lowercased first token of a code fence's info string.
        open_line: The opening fence line (code only).
        close_line: The closing fence line, or ``""`` if unterminated.
    """

    kind: str
    lines: list[str] = field(default_factory=list)
    lang: str = ""
    open_line: str = ""
    close_line: str = ""

    @property
    def text(self) -> str:
        """The segment's lines joined with newlines."""
        return "\n".join(self.lines)

    def replace_text(self, new_text: str) -> None:
        """Replace this segment's lines from a newline-joined string."""
        self.lines = new_text.split("\n")


def _info_lang(info: str) -> str:
    """Return the lowercased language token from a fence info string."""
    cleaned = info.strip().strip("{}").lstrip(".")
    if not cleaned:
        return ""
    return cleaned.split()[0].split(":")[0].lower()


def parse(text: str) -> list[Segment]:
    """Split ``text`` into alternating prose and code segments.

    Args:
        text: Markdown source. Any line endings.

    Returns:
        Segments in document order. Joining them with :func:`render`
        reproduces the input with newlines normalized to ``\\n``.
    """
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    segments: list[Segment] = []
    current = Segment(PROSE)
    fence_char = ""
    fence_len = 0
    for line in normalized.split("\n"):
        match = _FENCE_RE.match(line)
        if current.kind == PROSE:
            if match:
                segments.append(current)
                marker = match.group(2)
                fence_char, fence_len = marker[0], len(marker)
                current = Segment(CODE, lang=_info_lang(match.group(3)), open_line=line)
            else:
                current.lines.append(line)
            continue
        if match and _closes(match, fence_char, fence_len):
            current.close_line = line
            segments.append(current)
            current = Segment(PROSE)
            continue
        current.lines.append(line)
    segments.append(current)
    return segments


def _closes(match: re.Match[str], fence_char: str, fence_len: int) -> bool:
    """Return whether this fence line closes an open fence."""
    marker = match.group(2)
    if marker[0] != fence_char or len(marker) < fence_len:
        return False
    return not match.group(3).strip()


def render(segments: list[Segment]) -> str:
    """Rejoin segments into markdown.

    Args:
        segments: Segments from :func:`parse`, possibly edited in place.

    Returns:
        The reassembled document.
    """
    out: list[str] = []
    for segment in segments:
        if segment.kind == PROSE:
            out.extend(segment.lines)
            continue
        out.append(segment.open_line)
        out.extend(segment.lines)
        if segment.close_line:
            out.append(segment.close_line)
    return "\n".join(out)
