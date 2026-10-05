# SPDX-License-Identifier: GPL-3.0-or-later
"""Domain exceptions."""

from __future__ import annotations


class InvalidPathError(Exception):
    """Raised when a URL or stored id is empty, absolute, or contains ``..``."""


class SeedError(Exception):
    """Raised when bundled content cannot be loaded into SQLite."""


class IngestError(Exception):
    """Raised when a source repository cannot be ingested."""
