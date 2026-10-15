# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end route tests against a seeded app."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote

import pytest
from flask.testing import FlaskClient

from app.main import create_app
from app.seed import seed_content

PAYLOAD_ID = "patt/SQL Injection/MySQL Injection.md"
HACKTRICKS_ID = "hacktricks/pentesting-web/thing.md"


@pytest.fixture
def client(app_content: Path, clean_db: None) -> Iterator[FlaskClient]:
    """A test client over a freshly synced and seeded corpus.

    ``create_app`` seeds from ``CONTENT_PATH``, so the corpus must live
    there rather than in a per-test temporary root.
    """
    seed_content(app_content)
    app = create_app()
    app.config.update(TESTING=True)
    with app.test_client() as test_client:
        yield test_client


def _body(client: FlaskClient, path: str) -> str:
    response = client.get(path)
    assert response.status_code == 200, f"{path} -> {response.status_code}"
    return response.get_data(as_text=True)


def test_health(client: FlaskClient) -> None:
    payload = client.get("/health").get_json()
    assert payload["ok"] is True
    assert payload["entries"] > 0


def test_search_surface_is_the_index(client: FlaskClient) -> None:
    body = _body(client, "/")
    assert "entries indexed" in body
    assert 'name="q"' in body


def test_search_returns_a_hit(client: FlaskClient) -> None:
    body = _body(client, "/?q=MySQL")
    assert "MySQL Injection" in body
    assert "match" in body


def test_search_with_no_match_says_so(client: FlaskClient) -> None:
    assert "No entries match" in _body(client, "/?q=zzzznotpresent")


def test_filters_render_as_facets(client: FlaskClient) -> None:
    body = _body(client, "/")
    assert "All categories" in body
    assert "All tools" in body
    assert "All sources" in body
    assert "sqlmap" in body


def test_source_quick_links_render_on_the_search_surface(
    client: FlaskClient,
) -> None:
    """Each source repository is one click from its content, before any
    query is typed."""
    body = _body(client, "/")
    assert 'class="source-links"' in body
    for repo in ("PayloadsAllTheThings", "HackTricks", "HTB-Scripts"):
        assert f"source={repo}" in body


def test_source_filter_lists_only_that_source(client: FlaskClient) -> None:
    """Filtering by source shows that repository's entries and excludes
    others. Titles are checked because repo names also appear in the
    always-present quick-link nav."""
    body = _body(client, "/?source=HTB-Scripts")
    assert "Reverse Shell Cheatsheet" in body
    assert "MySQL Injection" not in body


def test_entry_links_to_directory_siblings(client: FlaskClient) -> None:
    """An entry page lists the other files in its source directory as
    links — the way a directory README reaches every script beside it."""
    body = _body(client, "/entry/" + quote("htb/Exploits/Blurry/evaluate_model"))
    assert "In this directory" in body
    assert "/entry/htb/Exploits/Blurry/malicious.pth" in body


def test_entry_without_siblings_has_no_directory_section(
    client: FlaskClient,
) -> None:
    body = _body(client, "/entry/" + quote("htb/Scanning/nmapscan.sh"))
    assert "In this directory" not in body


def test_combined_filters(client: FlaskClient) -> None:
    assert "MySQL Injection" in _body(client, "/?q=MySQL&category=Payloads")
    assert "No entries match" in _body(
        client, "/?q=MySQL+Injection+notes&category=Tools"
    )


def test_browse_lists_every_category(client: FlaskClient) -> None:
    body = _body(client, "/browse")
    for category in ("Payloads", "Commands", "Tools"):
        assert category in body


def test_entry_page_renders_body_and_attribution(client: FlaskClient) -> None:
    body = _body(client, f"/entry/{quote(PAYLOAD_ID)}")
    assert "MySQL Injection" in body
    assert "PayloadsAllTheThings" in body
    assert "MIT" in body
    assert "Original path" in body
    assert "code-block" in body, "code was not highlighted"


def test_entry_page_shows_the_noncommercial_license(client: FlaskClient) -> None:
    """HackTricks is CC BY-NC; the per-entry license must say so."""
    assert "CC BY-NC 4.0" in _body(client, f"/entry/{quote(HACKTRICKS_ID)}")


def test_about_page_carries_both_licenses(client: FlaskClient) -> None:
    body = _body(client, "/about")
    assert "MIT" in body
    assert "CC BY-NC 4.0" in body
    assert "commercial use is not permitted" in body


def test_syntax_css_is_served(client: FlaskClient) -> None:
    response = client.get("/css/syntax.css")
    assert response.status_code == 200
    assert response.mimetype == "text/css"
    assert ".highlight" in response.get_data(as_text=True)


def test_unknown_entry_is_404(client: FlaskClient) -> None:
    assert client.get("/entry/nope/missing.md").status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "/entry/../../etc/passwd",
        "/entry/%2e%2e%2f%2e%2e%2fetc%2fpasswd",
        "/entry//etc/passwd",
    ],
)
def test_path_traversal_is_rejected(client: FlaskClient, path: str) -> None:
    assert client.get(path).status_code in (308, 404)


def test_no_outbound_asset_references(client: FlaskClient) -> None:
    """The app is self-contained: no third-party scripts or styles."""
    body = _body(client, "/")
    for marker in ("http://cdn", "https://cdn", "googleapis", "unpkg", "jsdelivr"):
        assert marker not in body


def test_favicon_is_linked_in_the_page_head(client: FlaskClient) -> None:
    """Both the ICO fallback and the SVG are declared, SVG last.

    Browsers that understand ``image/svg+xml`` take the later, typed link;
    the rest fall back to the ICO. Reversing the order loses the SVG.
    """
    head = _body(client, "/").split("</head>")[0]
    ico = head.index('rel="icon" href="/static/favicon.ico"')
    svg = head.index('href="/static/favicon.svg"')
    assert ico < svg
    assert 'type="image/svg+xml"' in head


def test_favicon_is_served_from_the_root_path(client: FlaskClient) -> None:
    """Bookmarking hits /favicon.ico directly, without reading the HTML."""
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.get_data()[:4] == b"\x00\x00\x01\x00"


def test_favicon_assets_ship_with_the_app(client: FlaskClient) -> None:
    for filename in ("favicon.ico", "favicon.svg"):
        assert client.get(f"/static/{filename}").status_code == 200


def test_every_page_titles_the_tab_with_the_app_name(client: FlaskClient) -> None:
    """The tab and bookmark label is the app name on every page.

    ``base.html`` carries no ``title`` block, so a page cannot prefix its
    own context back in — a child ``{% block title %}`` would be ignored
    silently, which is exactly the drift this asserts against.
    """
    paths = [
        "/",
        f"/?q={quote('nmap')}",
        "/browse",
        "/about",
        f"/entry/{quote(PAYLOAD_ID)}",
    ]
    for path in paths:
        assert "<title>Opcode</title>" in _body(client, path), path
