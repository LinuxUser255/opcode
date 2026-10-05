# SPDX-License-Identifier: GPL-3.0-or-later
"""Path sanitization for stored ids used in URLs and queries."""

from __future__ import annotations

from pathlib import Path

from app.errors import InvalidPathError


def safe_relpath(relpath: str) -> str:
    """Normalize a relative id and reject traversal.

    Args:
        relpath: Entry id from a URL or content file.

    Returns:
        POSIX-style relative path with no ``..`` segments.

    Raises:
        InvalidPathError: If the path is empty, absolute, or contains ``..``.
    """
    if not relpath or relpath.startswith("/") or "\x00" in relpath:
        raise InvalidPathError(f"invalid path: {relpath!r}")
    cleaned = relpath.replace("\\", "/")
    parts = Path(cleaned).parts
    if any(part in ("..", "") for part in parts):
        raise InvalidPathError(f"path traversal rejected: {relpath!r}")
    return Path(*parts).as_posix()
