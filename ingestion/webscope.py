# SPDX-License-Identifier: GPL-3.0-or-later
"""Web-application scope filter for this build pass.

This pass ingests web-app material only. Everything else the walk finds
is **not** silently dropped: it is inventoried by
:mod:`ingestion.todo`, which writes ``TODO.md`` naming each deferred
area and how much of it exists upstream. That keeps the decision
reviewable and makes widening the scope a matter of moving a name from
a deferred set into an allowed one.

Scope is expressed as an allowlist per source rather than a denylist, so
a new upstream directory is deferred and reported by default instead of
quietly entering the corpus.
"""

from __future__ import annotations

from pathlib import Path

from ingestion.sources import (
    AUTHORED,
    HACKTRICKS,
    HTB_SCRIPTS,
    NOTES_CODE,
    NOTES_LIBRARY,
    PAYLOADS,
    Source,
)

#: PayloadsAllTheThings directories that are web-application vulnerability
#: classes. Each is one top-level directory in that repository.
WEB_PAYLOAD_CLASSES = frozenset(
    {
        "Account Takeover",
        "API Key Leaks",
        "Brute Force Rate Limit",
        "Business Logic Errors",
        "Clickjacking",
        "Client Side Path Traversal",
        "Command Injection",
        "CORS Misconfiguration",
        "CRLF Injection",
        "Cross-Site Request Forgery",
        "CSS Injection",
        "CSV Injection",
        "Directory Traversal",
        "DNS Rebinding",
        "DOM Clobbering",
        "Encoding Transformations",
        "External Variable Modification",
        "File Inclusion",
        "Google Web Toolkit",
        "GraphQL Injection",
        "Headless Browser",
        "Hidden Parameters",
        "HTTP Parameter Pollution",
        "Insecure Deserialization",
        "Insecure Direct Object References",
        "Insecure Management Interface",
        "Insecure Randomness",
        "Insecure Source Code Management",
        "JSON Web Token",
        "LaTeX Injection",
        "LDAP Injection",
        "Mass Assignment",
        "NoSQL Injection",
        "OAuth Misconfiguration",
        "Open Redirect",
        "ORM Leak",
        "Prototype Pollution",
        "Race Condition",
        "Regular Expression",
        "Request Smuggling",
        "Reverse Proxy Misconfigurations",
        "SAML Injection",
        "Server Side Include Injection",
        "Server Side Request Forgery",
        "Server Side Template Injection",
        "SQL Injection",
        "Tabnabbing",
        "Type Juggling",
        "Upload Insecure Files",
        "Virtual Hosts",
        "Web Cache Deception",
        "Web Sockets",
        "XPATH Injection",
        "XS-Leak",
        "XSLT Injection",
        "XSS Injection",
        "XXE Injection",
        "Zip Slip",
    }
)

#: HackTricks path prefixes that are web material. ``pentesting-web`` is
#: the web chapter; the ``network-services-pentesting/pentesting-web``
#: subtree covers web servers and stacks (IIS, Tomcat, WordPress, …).
WEB_HACKTRICKS_PREFIXES = (
    "pentesting-web/",
    "network-services-pentesting/pentesting-web/",
)

#: Locally authored paths that are web material, relative to each notes
#: source's content root.
#:
#: Both are empty because :data:`ingestion.sources.HTB_SCRIPTS` supersedes
#: them. The Interview Prep tree carries *copies* of that repository —
#: ``content/code`` holds its scripts re-wrapped as YAML artifacts and
#: ``content/library/HTB-Scripts`` holds its docs — so ingesting both put
#: the same script in the corpus twice, with two byte-identical bodies
#: under different ids. Reading the originals directly is strictly better:
#: same content, real upstream paths, and a working source link.
#:
#: The sources stay registered so their remaining material (the LLM notes,
#: which HTB-Scripts does not contain) is still inventoried in TODO.md and
#: can be admitted later. If you re-add a prefix here, check it is not
#: also reachable through HTB-Scripts first.
WEB_NOTES_PREFIXES: dict[str, tuple[str, ...]] = {
    NOTES_LIBRARY.key: (),
    NOTES_CODE.key: (),
}


def in_scope(source: Source, rel: str) -> bool:
    """Return whether one source file belongs in this web-only pass.

    Args:
        source: Owning source.
        rel: ``content_root``-relative POSIX path.

    Returns:
        True to ingest, False to defer and inventory.
    """
    if source in (AUTHORED, HTB_SCRIPTS):
        # Both are ingested whole. Authored content was written for Opcode
        # on purpose, and the six directories HTB-Scripts admits are all
        # web-app material, so nothing from either is deferred.
        return True
    if source is PAYLOADS:
        parts = Path(rel).parts
        return len(parts) > 1 and parts[0] in WEB_PAYLOAD_CLASSES
    if source is HACKTRICKS:
        return rel.startswith(WEB_HACKTRICKS_PREFIXES)
    return rel.startswith(WEB_NOTES_PREFIXES.get(source.key, ()))


def deferred_area(source: Source, rel: str) -> str:
    """Name the area a deferred file belongs to, for the TODO inventory.

    Grouping is by the unit a future scope widening would move: a
    top-level vulnerability class for PayloadsAllTheThings, a chapter
    (and its first subsection, where the chapter is large) for
    HackTricks, and a directory for local notes.

    Args:
        source: Owning source.
        rel: ``content_root``-relative POSIX path.

    Returns:
        A human-readable area label.
    """
    parts = Path(rel).parts
    if len(parts) < 2:
        return "(top-level files)"
    if source is HACKTRICKS and len(parts) > 2:
        return f"{parts[0]}/{parts[1]}"
    return parts[0]
