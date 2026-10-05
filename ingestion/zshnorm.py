# SPDX-License-Identifier: GPL-3.0-or-later
"""zsh-compatibility normalization for shell code blocks.

A dedicated pass over fenced code, run separately from markdown rendering.

**What it fixes.** The upstream corpus is full of commands that were
pasted out of terminals and HTML, and the recurring breakage is
whitespace, not syntax:

* Trailing whitespace after a line-continuation ``\\``. In zsh (as in
  bash) ``\\`` only continues a line when it is the *last* character;
  ``curl -s \\ `` silently ends the command and the next line runs on its
  own. This is the single most common copy-paste failure in the corpus.
* Trailing whitespace generally, and CRLF line endings, which produce
  ``command not found`` on a ``\\r``-terminated token.

**What it deliberately does not do.** It never rewrites quoting, never
translates bash-only constructs, and never re-indents. Those are semantic
edits, and a wrong one silently changes what a payload *means* — a
corrupted payload that still runs is far worse than one that fails
loudly. Heredoc bodies are passed through untouched for the same reason:
whitespace inside a heredoc is data.

The pass reports what it changed so re-sync can record which entries were
normalized rather than re-running it blindly over everything.
"""

from __future__ import annotations

import re

from ingestion import fences

#: Fence languages treated as shell. Anything else is left untouched.
SHELL_LANGS = frozenset(
    {
        "bash",
        "sh",
        "shell",
        "zsh",
        "console",
        "shell-session",
        "terminal",
    }
)

#: ``<<WORD`` / ``<<-WORD`` / ``<<'WORD'`` / ``<<"WORD"``. A herestring
#: (``<<<``) does not match: after ``<<`` the next char must open a quote
#: or start a word, and ``<`` does neither.
_HEREDOC_RE = re.compile(
    r"<<-?\s*(?:(['\"])([A-Za-z_]\w*)\1|([A-Za-z_]\w*))",
)


def _heredoc_delimiter(line: str) -> str | None:
    """Return the heredoc delimiter opened on ``line``, if any."""
    match = _HEREDOC_RE.search(line)
    if not match:
        return None
    return match.group(2) or match.group(3)


def normalize_shell(code: str) -> str:
    """Normalize one shell snippet for zsh.

    Strips trailing whitespace from each line, which repairs broken ``\\``
    continuations, and drops trailing blank lines. Lines inside a heredoc
    are returned byte-for-byte.

    Args:
        code: Raw code-block body (already newline-normalized).

    Returns:
        The normalized body. Equal to the input when nothing needed
        fixing.
    """
    out: list[str] = []
    delimiter: str | None = None
    for line in code.split("\n"):
        if delimiter is not None:
            out.append(line)
            if line.strip() == delimiter:
                delimiter = None
            continue
        out.append(line.rstrip())
        delimiter = _heredoc_delimiter(line)
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out)


def normalize_markdown(text: str) -> tuple[str, int]:
    """Run :func:`normalize_shell` over every shell fence in a document.

    Prose and non-shell fences are untouched.

    Args:
        text: Entry body markdown.

    Returns:
        ``(normalized_text, blocks_changed)``. A zero count means the
        document already conformed.
    """
    segments = fences.parse(text)
    changed = 0
    for segment in segments:
        if segment.kind != fences.CODE or segment.lang not in SHELL_LANGS:
            continue
        before = segment.text
        after = normalize_shell(before)
        if after != before:
            segment.replace_text(after)
            changed += 1
    return fences.render(segments), changed
