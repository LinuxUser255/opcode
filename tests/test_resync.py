# SPDX-License-Identifier: GPL-3.0-or-later
"""``resync.py``'s up-front check that the seed step can succeed.

The script's default ``DATA_PATH`` is the container volume, which does
not exist on a host. Without this check a host run did the whole pull
and sync and then died on ``mkdir('/data')`` with no hint of the fix.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import resync


def test_writable_existing_directory_is_fine(tmp_path: Path) -> None:
    assert resync.unwritable_reason(tmp_path) is None


def test_missing_directory_under_a_writable_parent_is_fine(tmp_path: Path) -> None:
    """``app.db.connect`` creates the directory, so only the parent matters."""
    assert resync.unwritable_reason(tmp_path / "data" / "deeper") is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_unwritable_ancestor_is_named(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        reason = resync.unwritable_reason(locked / "data")
    finally:
        locked.chmod(0o700)
    assert reason is not None
    assert str(locked) in reason and "not writable" in reason


def test_a_file_in_the_way_is_named(tmp_path: Path) -> None:
    blocker = tmp_path / "data"
    blocker.write_text("not a directory\n", encoding="utf-8")
    reason = resync.unwritable_reason(blocker / "opcode")
    assert reason is not None
    assert "not a directory" in reason
