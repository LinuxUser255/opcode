#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Re-sync ``content/`` against the source repositories, then reseed.

    python resync.py              # update content/ and SQLite
    python resync.py --no-seed    # update content/ only

Manual only: nothing in Opcode pulls upstream on a schedule. The run is
idempotent — with nothing changed upstream it writes no files and no rows.

An entry whose upstream file changed *after* its body was edited locally
is **flagged for manual review** and left untouched; it is listed at the
end of the run and on the About page. Resolve one by editing its file
under ``content/entries/`` and clearing ``flagged_for_review`` (set
``ingest_hash`` to empty to keep protecting it), or delete the file to
let the next sync take upstream's version.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from app.db import init_db
from app.seed import seed_content
from ingestion import todo
from ingestion.pipeline import sync


def main() -> None:
    """Re-sync the snapshot and, unless told otherwise, reseed SQLite."""
    parser = argparse.ArgumentParser(description="Re-sync content/ from upstream.")
    parser.add_argument("--content", type=Path, default=None, help="Snapshot root.")
    parser.add_argument(
        "--no-seed",
        action="store_true",
        help="Update content/ but do not touch SQLite.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    report = sync(args.content)
    print(report.summary())
    todo.write(report.deferred, Path(__file__).resolve().parent)
    if args.no_seed:
        return
    init_db()
    print(seed_content(args.content))


if __name__ == "__main__":
    main()
