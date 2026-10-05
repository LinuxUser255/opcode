# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the Waitress server: ``python -m app``.

Binds ``HOST``/``PORT`` from :mod:`app.config` (env-var driven).
"""

from __future__ import annotations

import logging

from app.config import HOST, PORT
from app.main import create_app

if __name__ == "__main__":
    from waitress import serve

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    serve(create_app(), host=HOST, port=PORT)
