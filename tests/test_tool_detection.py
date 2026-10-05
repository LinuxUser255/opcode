# SPDX-License-Identifier: GPL-3.0-or-later
"""Tool tagging: what counts as a page being *about* a tool."""

from __future__ import annotations

from ingestion import sources


def test_filename_is_the_strongest_signal() -> None:
    assert sources.detect_tool("web/sqlmap.md", "", "") == "sqlmap"
    assert sources.detect_tool("Tools/nmap-cheatsheet.md", "", "") == "nmap"


def test_tool_name_embedded_in_a_longer_word_is_not_a_match() -> None:
    """``supernmap`` is a wrapper script, not nmap; ``nmapscan`` likewise.
    Word boundaries keep both from matching on the filename alone."""
    assert sources._first_tool("supernmap") is None
    assert sources._first_tool("nmapscan") is None


def test_path_and_title_are_used_next() -> None:
    assert sources.detect_tool("x/y.md", "Using gobuster", "") == "gobuster"


def test_single_mention_does_not_tag() -> None:
    assert sources.detect_tool("a/b.md", "Notes", "we used ffuf once") is None


def test_repeated_dominant_mention_tags() -> None:
    body = "wfuzz " * sources.BODY_TOOL_MIN
    assert sources.detect_tool("a/b.md", "Fuzzing", body) == "wfuzz"


def test_many_tools_mentioned_tags_none() -> None:
    """A page that name-drops a dozen tools is not a cheat sheet."""
    body = " ".join(["nmap", "burp", "sqlmap", "hydra", "nikto"] * 3)
    assert sources.detect_tool("a/b.md", "Toolbox", body) is None


# --- locator false positives --------------------------------------------


def test_hostname_containing_a_tool_name_is_not_a_mention() -> None:
    """``scanme.nmap.org`` is nmap's public test host, used as an
    out-of-band target in SQL-injection payloads. Ten of them tagged an
    Oracle injection page as an nmap page."""
    body = "SELECT DBMS_LDAP.INIT('scanme.nmap.org',80) FROM dual; " * 10
    assert sources.detect_tool("sql/oracle.md", "Oracle injection", body) is None


def test_package_path_containing_a_tool_name_is_not_a_mention() -> None:
    """A Burp extension import is not a Burp cheat sheet."""
    body = "import burp.api.montoya.http.message.params.HttpParameter; " * 10
    assert sources.detect_tool("web/ws.md", "WebSocket attacks", body) is None


def test_filename_in_body_is_not_a_mention() -> None:
    body = "see gitleaks.json for config\n" * 10
    assert sources.detect_tool("web/git.md", "Git", body) is None


def test_url_containing_a_tool_name_is_not_a_mention() -> None:
    body = "https://github.com/projectdiscovery/nuclei-templates\n" * 10
    assert sources.detect_tool("a/b.md", "Templates", body) is None


def test_a_real_mention_outweighs_a_locator_only_mention() -> None:
    """Stripping locators must not suppress a genuine mention. Here ffuf
    is used for real while sqlmap appears only as a filename, so the page
    is about ffuf — before the fix the filename diluted dominance."""
    body = "ffuf -u http://x/FUZZ -w list  # cf. sqlmap.py\n" * 9
    assert sources.detect_tool("web/iis.md", "IIS", body) == "ffuf"


def test_strip_locators_keeps_ordinary_prose() -> None:
    assert "nmap" in sources._strip_locators("then run nmap. it is fast")
    assert "nmap" not in sources._strip_locators("see scanme.nmap.org for tests")
