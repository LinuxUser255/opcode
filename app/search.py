# SPDX-License-Identifier: GPL-3.0-or-later
"""Full-text search over seeded entries, with category and tool filters.

Substring (``LIKE``) matching is deliberate. Payload text is dense with
punctuation — ``'; DROP``, ``${jndi:ldap://}``, ``{{7*7}}`` — which an
FTS5 ``MATCH`` query would treat as operators and reject or silently
mis-parse. Substring search is predictable for exactly the queries this
corpus invites.
"""

from __future__ import annotations

from sqlite3 import Row
from typing import TypedDict

from app.db import db


class SearchHit(TypedDict):
    """One search-result row.

    Carries the entry ``id``, not a URL: building the link is the
    template's job via ``url_for``. Keeping routing out of here means
    search is callable — and testable — without a Flask app context.
    """

    id: str
    title: str
    snippet: str
    category: str
    tool: str
    source_repo: str
    canonical: bool


class Facet(TypedDict):
    """One filter value with its result count."""

    value: str
    count: int


def snippet(body: str, needle: str, width: int = 160) -> str:
    """Return a one-line excerpt around ``needle`` for search results.

    Args:
        body: Source text.
        needle: Lowercased query string. Empty returns a leading excerpt.
        width: Maximum excerpt length.

    Returns:
        A single-line excerpt, possibly ellipsized.
    """
    text = body or ""
    if not needle:
        head = " ".join(text[: width * 2].split())
        return head[:width] + ("…" if len(head) > width else "")
    idx = text.lower().find(needle)
    if idx < 0:
        return " ".join(text[:width].split())
    start = max(0, idx - width // 3)
    end = min(len(text), idx + width)
    chunk = " ".join(text[start:end].split())
    if start:
        chunk = "…" + chunk
    if end < len(text):
        chunk = chunk + "…"
    return chunk


#: Columns scanned by a text query, in rank order (lower rank sorts first).
#: ``source_repo`` is included so typing a source name — ``HTB-Scripts``,
#: ``HackTricks`` — returns that source's entries, not zero hits. The
#: Source filter and quick links are the precise way to select a source;
#: this makes the obvious free-text query work too.
_MATCH_COLUMNS = ("title", "tool", "vuln_class", "tags", "source_repo", "body_md")

#: Escape character for LIKE patterns. Backslash is not special to
#: SQLite's LIKE by default, so it has to be declared per clause.
_ESC = "\\"

#: Fixed projection for every entry query.
_SELECT = (
    "SELECT id, title, category, tool, vuln_class, body_md, source_repo, "
    "canonical FROM entries"
)

#: Canonical pages sort ahead of everything else at equal relevance. A
#: tool can attract several entries that are *about* different things —
#: for nmap: the reference page, a wrapper script, and a technique page
#: that merely uses it. Without this, filtering by a tool ordered them
#: alphabetically by category, which put the least representative entry
#: first. This is a tiebreaker, never an override: a title match still
#: outranks a canonical page that only matched in its body.
_CANONICAL_FIRST = "canonical DESC"


def like_pattern(query: str) -> str:
    """Wrap ``query`` as a literal substring LIKE pattern.

    ``%`` and ``_`` are LIKE metacharacters, and in this corpus they are
    also ordinary search terms — ``%27`` for URL encoding, ``_`` in
    column and function names. Unescaped, a search for ``%`` matches
    every row and a search for ``a_c`` matches ``abc``. Both are escaped
    here, and every clause that uses the result declares ``ESCAPE``.

    Args:
        query: Raw user query.

    Returns:
        A pattern matching ``query`` as a literal substring.
    """
    return f"%{_escape_like(query)}%"


def _text_clause(like: str) -> tuple[str, list[str]]:
    """Build the OR-clause and args that match ``like`` in any column."""
    ors = " OR ".join(f"{col} LIKE ? ESCAPE '{_ESC}'" for col in _MATCH_COLUMNS)
    return f"({ors})", [like] * len(_MATCH_COLUMNS)


def _rank_sql() -> str:
    """Rank a title hit above a tool/class hit above a body-only hit."""
    return (
        f"CASE WHEN title LIKE ? ESCAPE '{_ESC}' THEN 0 "
        f"WHEN tool LIKE ? ESCAPE '{_ESC}' "
        f"  OR vuln_class LIKE ? ESCAPE '{_ESC}' THEN 1 "
        "ELSE 2 END"
    )


def _build_query(
    query: str, category: str, tool: str, source: str
) -> tuple[str, list[str | int]] | None:
    """Assemble the entry SELECT for a query plus optional filters.

    Args:
        query: Trimmed search text. May be empty when a filter is set.
        category: Exact category filter, or empty.
        tool: Exact tool filter, or empty.
        source: Exact source-repository filter, or empty.

    Returns:
        ``(sql, args)``, or None when there is nothing to search for.
        ``args`` is ordered WHERE-first then ORDER BY, matching the order
        the placeholders appear in the statement — SQLite binds by
        position, not by name.
    """
    if not query and not category and not tool and not source:
        return None
    where: list[str] = []
    args: list[str | int] = []
    order_args: list[str | int] = []
    if query:
        like = like_pattern(query)
        clause, clause_args = _text_clause(like)
        where.append(clause)
        args.extend(clause_args)
        order_args = [like, like, like]
        order = f"{_rank_sql()}, {_CANONICAL_FIRST}, title"
    else:
        order = f"{_CANONICAL_FIRST}, category, tool, title"
    if category:
        where.append("category = ?")
        args.append(category)
    if tool:
        where.append("tool = ?")
        args.append(tool)
    if source:
        where.append("source_repo = ?")
        args.append(source)
    # Only internal fragments are interpolated: `where` holds fixed column
    # names with `?` placeholders, and `order` is one of two literals. Every
    # user-supplied value (query, category, tool) is a bind parameter.
    conditions = " AND ".join(where)
    sql = f"{_SELECT} WHERE {conditions} ORDER BY {order}"  # nosec B608
    return sql, args + order_args


def search_entries(
    query: str,
    *,
    category: str = "",
    tool: str = "",
    source: str = "",
    limit: int | None = None,
) -> list[SearchHit]:
    """Search entry text, optionally narrowed by category, tool, and source.

    All filters narrow together: a query plus a category plus a tool plus
    a source is an AND. With an empty query but a filter set, every entry
    matching the filter is listed — this is how a source quick link shows
    all of one repository's content.

    Args:
        query: Search text. Empty with no filters returns no hits.
        category: One of :data:`app.config.CATEGORIES`, or empty.
        tool: Exact tool tag, or empty.
        source: Exact source repository (``source_repo``), or empty.
        limit: Optional cap on the number of hits.

    Returns:
        Hit dicts with id, title, snippet, category, tool, and repo.
    """
    built = _build_query((query or "").strip(), category, tool, source)
    if built is None:
        return []
    sql, args = built
    if limit is not None:
        sql += " LIMIT ?"
        args = [*args, limit]
    with db() as conn:
        rows = conn.execute(sql, args).fetchall()
    needle = (query or "").strip().lower()
    return [_to_hit(row, needle) for row in rows]


def _to_hit(row: Row, needle: str = "") -> SearchHit:
    """Map a DB row from the :data:`_SELECT` projection to a SearchHit.

    Args:
        row: A row carrying the ``_SELECT`` columns.
        needle: Lowercased query for snippet centring; empty gives a
            leading excerpt.

    Returns:
        The hit dict the search and entry templates render.
    """
    return {
        "id": row["id"],
        "title": row["title"],
        "snippet": snippet(row["body_md"], needle),
        "category": row["category"],
        "tool": row["tool"] or "",
        "source_repo": row["source_repo"],
        "canonical": bool(row["canonical"]),
    }


def _escape_like(literal: str) -> str:
    """Escape LIKE metacharacters in a string meant to match literally.

    Mirrors :func:`like_pattern` without wrapping in ``%`` — the caller
    appends its own wildcards. Every clause using the result must declare
    ``ESCAPE``.

    Args:
        literal: The text to match literally inside a LIKE pattern.

    Returns:
        The text with ``\\``, ``%``, and ``_`` escaped.
    """
    return (
        literal.replace(_ESC, _ESC * 2)
        .replace("%", f"{_ESC}%")
        .replace("_", f"{_ESC}_")
    )


def directory_siblings(entry_id: str) -> list[SearchHit]:
    """Return entries in the same source directory as ``entry_id``.

    Siblings share the id's directory prefix and are its direct children —
    a deeper subdirectory is excluded — with ``entry_id`` itself removed.
    This backs the "In this directory" section, so a reference page like a
    directory's ``README`` links to every script beside it. Ordered
    canonical-first, then by title, so a directory's reference page leads.

    Directory names can contain ``_`` (``jwt_forge_template.py``), a LIKE
    wildcard, so the prefix is escaped and the clause declares ``ESCAPE``.

    Args:
        entry_id: The stable id of the entry whose siblings are wanted.

    Returns:
        Sibling hits, possibly empty. An id with no directory part (no
        ``/``) has no siblings.
    """
    if "/" not in entry_id:
        return []
    prefix = entry_id.rsplit("/", 1)[0] + "/"
    esc = _escape_like(prefix)
    sql = (
        f"{_SELECT} WHERE id LIKE ? ESCAPE '{_ESC}' "
        f"AND id NOT LIKE ? ESCAPE '{_ESC}' AND id != ? "
        f"ORDER BY {_CANONICAL_FIRST}, title"
    )
    with db() as conn:
        rows = conn.execute(sql, [f"{esc}%", f"{esc}%/%", entry_id]).fetchall()
    return [_to_hit(row) for row in rows]


def _facet(column: str) -> list[Facet]:
    """Return distinct non-empty values of ``column`` with counts.

    Args:
        column: A validated column name from this module only — never
            user input.

    Returns:
        Facet rows ordered by descending count, then value.
    """
    sql = (
        f"SELECT {column} AS value, COUNT(*) AS n FROM entries "  # nosec B608
        f"WHERE {column} IS NOT NULL AND {column} != '' "
        f"GROUP BY {column} ORDER BY n DESC, value"
    )
    with db() as conn:
        rows = conn.execute(sql).fetchall()
    return [{"value": row["value"], "count": int(row["n"])} for row in rows]


def category_facets() -> list[Facet]:
    """Return categories present in the corpus, with entry counts."""
    return _facet("category")


def tool_facets() -> list[Facet]:
    """Return tool tags present in the corpus, with entry counts.

    Populated from whatever ingestion actually tagged — there is no fixed
    tool list in the app.
    """
    return _facet("tool")


def vuln_class_facets() -> list[Facet]:
    """Return vulnerability classes present in the corpus, with counts."""
    return _facet("vuln_class")


def source_facets() -> list[Facet]:
    """Return source repositories present in the corpus, with entry counts.

    Drives the Source filter and the per-source quick links. Like every
    facet it is ``SELECT DISTINCT`` over the corpus, so it lists only the
    repositories actually seeded — never a hardcoded source list.
    """
    return _facet("source_repo")
