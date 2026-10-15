# SPDX-License-Identifier: GPL-3.0-or-later
"""Flask app factory and routes.

Opcode has two surfaces: search and browse. Everything else is an entry
page, the attribution page, and a health check. Routes read SQLite only —
they never open ``content/`` or a source repository.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from sqlite3 import Row

import click
from flask import (
    Flask,
    Response,
    abort,
    render_template,
    request,
    send_from_directory,
)

from app.config import APP_NAME, CATEGORIES, PORT
from app.db import db, entry_count, get_pref, init_db
from app.errors import InvalidPathError
from app.paths import safe_relpath
from app.render import pygments_css, render_markdown
from app.search import (
    category_facets,
    directory_siblings,
    search_entries,
    source_facets,
    tool_facets,
    vuln_class_facets,
)
from app.seed import seed_content

logger = logging.getLogger(__name__)

#: Hits rendered on one search page. The count of total matches is always
#: shown, so a truncated result set is visible rather than misleading.
RESULT_LIMIT = 200

#: Related entries listed on an entry page.
RELATED_LIMIT = 10


def create_app() -> Flask:
    """Build the Flask app, initialize SQLite, and seed from ``content/``.

    Seeding runs on every boot and is an idempotent upsert — see
    :mod:`app.seed` for why it is not gated on an empty table.

    Returns:
        Configured Flask application.
    """
    app = Flask(__name__)
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    init_db()
    seed_content()

    @app.cli.command("seed")
    def seed_cli() -> None:
        """Upsert content/ into SQLite."""
        click.echo(seed_content())

    @app.context_processor
    def inject_chrome() -> dict[str, object]:
        """Expose the product name and corpus size to every template."""
        return {
            "app_name": APP_NAME,
            "categories": CATEGORIES,
            "total_entries": entry_count(),
        }

    @app.get("/favicon.ico")
    def favicon() -> Response:
        """Serve the icon at the root path.

        The templates link it from ``/static/``, but browsers and feed
        readers request ``/favicon.ico`` directly when bookmarking, so
        the bare path must resolve rather than 404.
        """
        return send_from_directory(
            app.static_folder or "static",
            "favicon.ico",
            mimetype="image/x-icon",
        )

    @app.get("/css/syntax.css")
    def syntax_css() -> Response:
        """Serve the Pygments stylesheet."""
        return Response(pygments_css(), mimetype="text/css")

    @app.get("/")
    def search_view() -> str:
        """Search entries by text, category, and tool, combined.

        Returns:
            The search surface, with results when a query or filter is set.
        """
        query = request.args.get("q", "").strip()
        category = request.args.get("category", "").strip()
        tool = request.args.get("tool", "").strip()
        source = request.args.get("source", "").strip()
        hits = search_entries(query, category=category, tool=tool, source=source)
        return render_template(
            "search.html",
            q=query,
            category=category,
            tool=tool,
            source=source,
            hits=hits[:RESULT_LIMIT],
            total=len(hits),
            limit=RESULT_LIMIT,
            tools=tool_facets(),
            cats=category_facets(),
            sources=source_facets(),
        )

    @app.get("/browse")
    def browse_view() -> str:
        """List the corpus grouped by category and classification.

        Returns:
            The browse surface.
        """
        with db() as conn:
            rows = conn.execute(
                """
                SELECT category, vuln_class, tool, COUNT(*) AS n
                FROM entries
                GROUP BY category, vuln_class, tool
                ORDER BY category, vuln_class, tool
                """
            ).fetchall()
        groups: dict[str, list[Row]] = defaultdict(list)
        for row in rows:
            groups[row["category"]].append(row)
        return render_template(
            "browse.html",
            groups=dict(groups),
            cats=category_facets(),
            tools=tool_facets(),
            classes=vuln_class_facets(),
        )

    @app.get("/entry/<path:entry_id>")
    def entry_view(entry_id: str) -> str:
        """Render one entry with its attribution.

        Args:
            entry_id: Stable entry id.

        Returns:
            The entry page.
        """
        try:
            entry_id = safe_relpath(entry_id)
        except InvalidPathError:
            abort(404)
        with db() as conn:
            entry = conn.execute(
                "SELECT * FROM entries WHERE id = ?", (entry_id,)
            ).fetchone()
            if not entry:
                abort(404)
            related = conn.execute(
                """
                SELECT id, title FROM entries
                WHERE id != ?
                  AND ((vuln_class IS NOT NULL AND vuln_class = ?)
                       OR (tool IS NOT NULL AND tool = ?))
                ORDER BY title
                LIMIT ?
                """,
                (entry_id, entry["vuln_class"], entry["tool"], RELATED_LIMIT),
            ).fetchall()
        return render_template(
            "entry.html",
            entry=entry,
            body_html=render_markdown(entry["body_md"]),
            tags=[tag for tag in (entry["tags"] or "").split(",") if tag],
            related=related,
            siblings=directory_siblings(entry_id),
        )

    @app.get("/about")
    def about_view() -> str:
        """Show per-source attribution, licenses, and corpus stats.

        Returns:
            The attribution page.
        """
        with db() as conn:
            repos = conn.execute(
                """
                SELECT source_repo, source_license, COUNT(*) AS n
                FROM entries GROUP BY source_repo, source_license
                ORDER BY n DESC
                """
            ).fetchall()
            flagged = conn.execute(
                "SELECT id, title FROM entries WHERE flagged_for_review = 1 "
                "ORDER BY id"
            ).fetchall()
        return render_template(
            "about.html",
            repos=repos,
            flagged=flagged,
            last_seed=get_pref("last_seed", "never"),
        )

    @app.get("/health")
    def health() -> dict[str, object]:
        """Liveness probe with the seeded entry count."""
        return {"ok": True, "entries": entry_count()}

    @app.errorhandler(404)
    def not_found(_exc: object) -> tuple[str, int]:
        """Render a minimal 404."""
        return render_template("404.html"), 404

    logger.info("%s ready on port %s", APP_NAME, PORT)
    return app
