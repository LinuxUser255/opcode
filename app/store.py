# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and write the git-tracked ``content/`` entry snapshot.

One YAML file per entry, at ``content/entries/<id>.yaml``. The id already
begins with its source key, so the tree mirrors upstream layout and a
diff of ``content/`` after a re-sync is reviewable.

``.yaml`` is appended to the full upstream filename rather than replacing
its suffix (``README.md.yaml``, not ``README.yaml``) so a directory
holding both ``foo.md`` and ``foo.txt`` upstream cannot collide here.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from app.contract import Entry
from app.errors import IngestError
from app.paths import safe_relpath

ENTRIES_DIRNAME = "entries"


class _BlockDumper(yaml.SafeDumper):
    """SafeDumper that writes multi-line strings as block literals."""


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    """Emit multi-line strings as ``|`` blocks so bodies stay readable.

    PyYAML falls back to a quoted style on its own when a string cannot
    round-trip as a literal block (for example a line with trailing
    whitespace, which markdown uses as a hard line break). That is
    correct, just less pretty, and is why bodies are never whitespace
    stripped to force the nicer style.
    """
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_BlockDumper.add_representer(str, _represent_str)


def entries_root(content_path: Path) -> Path:
    """Return the directory holding entry YAML files."""
    return content_path / ENTRIES_DIRNAME


def entry_path(content_path: Path, entry_id: str) -> Path:
    """Map an entry id to its content file.

    Args:
        content_path: The ``content/`` root.
        entry_id: Stable entry id.

    Returns:
        Absolute path to the entry's YAML file.

    Raises:
        InvalidPathError: If the id is absolute or contains ``..``.
    """
    return entries_root(content_path) / f"{safe_relpath(entry_id)}.yaml"


def write_entry(content_path: Path, entry: Entry) -> Path:
    """Write one entry to ``content/``, creating parent directories.

    Args:
        content_path: The ``content/`` root.
        entry: Entry to serialize.

    Returns:
        The path written.
    """
    path = entry_path(content_path, entry.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = yaml.dump(
        entry.to_dict(),
        Dumper=_BlockDumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=10_000,
    )
    path.write_text(payload, encoding="utf-8")
    return path


def read_entry(path: Path) -> Entry:
    """Parse one entry YAML file.

    Args:
        path: File to read.

    Returns:
        The parsed entry.

    Raises:
        IngestError: If the file is not a mapping or lacks a required
            field.
    """
    with path.open(encoding="utf-8") as handle:
        data: Any = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise IngestError(f"{path}: expected a YAML mapping")
    try:
        return Entry.from_dict(data)
    except KeyError as exc:
        raise IngestError(f"{path}: missing required field {exc}") from exc


def iter_entries(content_path: Path) -> Iterator[Entry]:
    """Yield every stored entry in deterministic order.

    Args:
        content_path: The ``content/`` root.

    Returns:
        Parsed entries, sorted by file path. Yields nothing when the
        snapshot does not exist yet.
    """
    root = entries_root(content_path)
    if not root.is_dir():
        return
    for path in sorted(root.rglob("*.yaml")):
        if path.is_file():
            yield read_entry(path)


def load_index(content_path: Path) -> dict[str, Entry]:
    """Load the whole snapshot keyed by entry id.

    Args:
        content_path: The ``content/`` root.

    Returns:
        Mapping of entry id to entry.

    Raises:
        IngestError: If two files declare the same id.
    """
    index: dict[str, Entry] = {}
    for entry in iter_entries(content_path):
        if entry.id in index:
            raise IngestError(f"duplicate entry id in content/: {entry.id}")
        index[entry.id] = entry
    return index
