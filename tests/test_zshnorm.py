# SPDX-License-Identifier: GPL-3.0-or-later
"""The zsh normalization pass: what it fixes and what it must not touch."""

from __future__ import annotations

from ingestion import zshnorm


def test_repairs_trailing_space_after_continuation() -> None:
    """``\\`` only continues a line when it is the last character."""
    code = "curl -s x \\  \n  http://y\n"
    assert zshnorm.normalize_shell(code) == "curl -s x \\\n  http://y"


def test_strips_trailing_whitespace() -> None:
    assert zshnorm.normalize_shell("echo hi   \nls  \n") == "echo hi\nls"


def test_drops_trailing_blank_lines() -> None:
    assert zshnorm.normalize_shell("echo hi\n\n\n") == "echo hi"


def test_heredoc_body_is_untouched() -> None:
    """Whitespace inside a heredoc is data, not formatting."""
    code = "cat <<'EOF'\n  indented   \n\ttabbed  \nEOF\necho done   "
    out = zshnorm.normalize_shell(code)
    assert "  indented   \n" in out
    assert "\ttabbed  \n" in out
    assert out.endswith("echo done")


def test_unquoted_and_dash_heredocs_recognized() -> None:
    for opener in ("cat <<EOF", "cat <<-EOF", 'cat <<"EOF"'):
        out = zshnorm.normalize_shell(f"{opener}\n  keep   \nEOF")
        assert "  keep   " in out, opener


def test_herestring_is_not_a_heredoc() -> None:
    """``<<<`` is a herestring; treating it as a heredoc would stop
    normalization for the rest of the block."""
    assert zshnorm._heredoc_delimiter('grep x <<<"$v"') is None
    out = zshnorm.normalize_shell('grep x <<<"$v"\necho after   ')
    assert out.endswith("echo after")


def test_only_shell_fences_are_normalized() -> None:
    doc = "```python\nx = 1   \n```\n\n```bash\necho 1   \n```\n"
    out, changed = zshnorm.normalize_markdown(doc)
    assert changed == 1
    assert "x = 1   \n" in out, "python block must not be touched"
    assert "echo 1\n" in out


def test_prose_is_untouched() -> None:
    """Markdown hard line breaks are two trailing spaces."""
    doc = "line one  \nline two  \n"
    out, changed = zshnorm.normalize_markdown(doc)
    assert changed == 0
    assert out == doc


def test_idempotent() -> None:
    doc = "```bash\ncurl -s x \\  \n  http://y   \n```\n"
    once, first = zshnorm.normalize_markdown(doc)
    twice, second = zshnorm.normalize_markdown(once)
    assert first == 1
    assert second == 0
    assert once == twice
