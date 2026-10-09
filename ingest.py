#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the ``content/`` snapshot from the source repositories.

    python ingest.py

Reads the clones named by ``PAYLOADS_SRC``, ``HACKTRICKS_SRC``,
``HTB_SCRIPTS_SRC``, and ``WSA_SRC`` (see :mod:`app.config`) and writes
one YAML entry
per page under ``content/entries/``. Safe to re-run; identical to
``resync.py`` in mechanism, and kept as a separate name because the first
build and a later refresh are different intents.
"""

from __future__ import annotations

from ingestion.pipeline import main

if __name__ == "__main__":
    main()
