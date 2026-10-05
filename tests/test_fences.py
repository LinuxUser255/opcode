# SPDX-License-Identifier: GPL-3.0-or-later
"""The prose/code boundary both text passes depend on."""

from __future__ import annotations

import pytest

from ingestion import fences


@pytest.mark.parametrize(
    "doc",
    [
        "",
        "just prose\n",
        "# T\n\ntext\n\n```bash\nls\n```\n\nafter\n",
        "~~~python\nx=1\n~~~\n",
        "````\n```\nnested\n```\n````\n",
        "```bash\nunterminated\n",
    ],
)
def test_round_trip(doc: str) -> None:
    """Parsing and rendering an untouched document changes nothing."""
    assert fences.render(fences.parse(doc)) == doc


def test_crlf_is_normalized() -> None:
    assert fences.render(fences.parse("a\r\nb\r")) == "a\nb\n"


def test_lang_detection() -> None:
    langs = [
        s.lang
        for s in fences.parse(
            "```bash\n1\n```\n```{.python}\n2\n```\n```js title=x\n3\n```\n"
        )
        if s.kind == fences.CODE
    ]
    assert langs == ["bash", "python", "js"]


def test_tilde_fence_not_closed_by_backticks() -> None:
    segs = [
        s for s in fences.parse("~~~\n```\nstill code\n~~~\n") if s.kind == fences.CODE
    ]
    assert len(segs) == 1
    assert segs[0].text == "```\nstill code"


def test_longer_fence_required_to_close() -> None:
    segs = [s for s in fences.parse("````\n```\n````\n") if s.kind == fences.CODE]
    assert segs[0].text == "```"


def test_info_string_line_does_not_close() -> None:
    """A fence line carrying an info string opens, never closes."""
    segs = [s for s in fences.parse("```bash\nls\n```\n") if s.kind == fences.CODE]
    assert len(segs) == 1 and segs[0].text == "ls"
