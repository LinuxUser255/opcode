# SPDX-License-Identifier: GPL-3.0-or-later
"""The shared Entry contract.

One entry is one ingested reference page. This module is the single
definition of that shape, used by the ingestion tools that *write*
``content/`` and by :mod:`app.seed`, which *reads* it into SQLite. Neither
side defines its own field list.

Hash fields drive re-sync conflict detection:

``upstream_hash``
    sha256 of the raw upstream file as it was when this entry was built.
    An unchanged value means upstream has not moved — re-sync is a no-op.

``ingest_hash``
    sha256 of the ``body_md`` the ingest pipeline produced. If the stored
    body no longer hashes to this, a human edited it by hand, so re-sync
    must not overwrite it.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

#: Keys written to, and read from, each ``content/`` YAML file, in order.
FIELD_ORDER = (
    "id",
    "title",
    "category",
    "tool",
    "vuln_class",
    "tags",
    "source_repo",
    "source_path",
    "source_url",
    "source_license",
    "upstream_hash",
    "ingest_hash",
    "canonical",
    "flagged_for_review",
    "pending_upstream_hash",
    "body_md",
)


def content_hash(text: str) -> str:
    """Return the sha256 hex digest of ``text`` (UTF-8, newline-normalized).

    Newlines are normalized first so a checkout with different line
    endings does not read as an upstream change.

    Args:
        text: Any source or body text.

    Returns:
        64-character lowercase hex digest.
    """
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@dataclass
class Entry:
    """One reference page: content, taxonomy, attribution, sync hashes."""

    id: str
    title: str
    category: str
    source_repo: str
    source_path: str
    source_license: str
    body_md: str = ""
    tool: str | None = None
    vuln_class: str | None = None
    tags: list[str] = field(default_factory=list)
    source_url: str = ""
    canonical: bool = False
    upstream_hash: str = ""
    ingest_hash: str = ""
    flagged_for_review: bool = False
    pending_upstream_hash: str = ""

    def with_ingest_hash(self) -> Entry:
        """Return this entry with ``ingest_hash`` set from its body."""
        self.ingest_hash = content_hash(self.body_md)
        return self

    def hand_edited(self) -> bool:
        """Return whether the stored body diverges from what ingest wrote.

        An entry with no recorded ``ingest_hash`` predates hash tracking
        and is treated as hand-edited, so re-sync protects it rather than
        guessing.
        """
        if not self.ingest_hash:
            return True
        return content_hash(self.body_md) != self.ingest_hash

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a YAML-ready dict in :data:`FIELD_ORDER`."""
        raw: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "category": self.category,
            "tool": self.tool,
            "vuln_class": self.vuln_class,
            "tags": list(self.tags),
            "source_repo": self.source_repo,
            "source_path": self.source_path,
            "source_url": self.source_url,
            "source_license": self.source_license,
            "canonical": self.canonical,
            "upstream_hash": self.upstream_hash,
            "ingest_hash": self.ingest_hash,
            "flagged_for_review": self.flagged_for_review,
            "pending_upstream_hash": self.pending_upstream_hash,
            "body_md": self.body_md,
        }
        return {key: raw[key] for key in FIELD_ORDER}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Entry:
        """Build an Entry from a parsed ``content/`` YAML mapping.

        Args:
            data: Parsed mapping. Missing optional keys take defaults.

        Returns:
            The reconstructed entry.

        Raises:
            KeyError: If a required identity/attribution field is absent.
        """
        tags = data.get("tags") or []
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            category=str(data["category"]),
            source_repo=str(data["source_repo"]),
            source_path=str(data["source_path"]),
            source_license=str(data["source_license"]),
            body_md=str(data.get("body_md") or ""),
            tool=data.get("tool") or None,
            vuln_class=data.get("vuln_class") or None,
            tags=[str(tag) for tag in tags],
            source_url=str(data.get("source_url") or ""),
            canonical=bool(data.get("canonical")),
            upstream_hash=str(data.get("upstream_hash") or ""),
            ingest_hash=str(data.get("ingest_hash") or ""),
            flagged_for_review=bool(data.get("flagged_for_review")),
            pending_upstream_hash=str(data.get("pending_upstream_hash") or ""),
        )
