# SPDX-License-Identifier: GPL-3.0-or-later
"""Source-repository definitions, file selection, and taxonomy.

Each upstream tree gets a :class:`Source` describing where its ingestable
files live, how to attribute them, and which default category its pages
belong to. Nothing here reads or writes content — :mod:`ingestion.pipeline`
does that.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from app.config import (
    AUTHORED_PATH,
    HACKTRICKS_SRC,
    HTB_SCRIPTS_SRC,
    PAYLOADS_SRC,
    WSA_SRC,
)

logger = logging.getLogger(__name__)

#: Suffixes ingested from a prose source.
MARKDOWN_SUFFIXES = frozenset({".md", ".txt"})


@dataclass(frozen=True)
class Source:
    """One upstream tree and how to attribute and classify it.

    Attributes:
        key: Short stable id prefix used in entry ids and content paths.
        repo: Display name shown on every entry.
        license: License shown on every entry. Both upstream projects
            require attribution, so this is surfaced per entry.
        url_base: Prefix for building a link to the original file. Empty
            for locally authored content.
        clone_url: The URL ``git clone`` fetches this repository from, and
            the only remote :mod:`ingestion.upstream` will pull from. Empty
            for locally authored content, which has no upstream. The two
            personal repositories are hosted on GitLab; their GitHub copies
            are mirrors and are deliberately not named here.
        root: Repository root on disk.
        content_root: Directory under ``root`` holding ingestable files.
        default_category: Category assigned to this source's pages.
        mdbook: Whether pages carry mdBook preprocessor directives.
        skip_dirs: Directory names pruned anywhere in the walk.
        skip_rel: Exact ``content_root``-relative paths to skip.
        only_dirs: When non-empty, only these top-level directories under
            ``content_root`` are ingested (an allowlist).
        suffixes: File suffixes ingested from this source. An **empty**
            set means no suffix filter — every file under ``content_root``
            is ingestable, and anything that is not valid UTF-8 is
            reported by the pipeline rather than quietly dropped.
        report_name: Label used in the deferred-content inventory. Defaults
            to ``repo``; set it where two sources share a display name so
            their deferred areas do not merge in ``TODO.md``.
    """

    key: str
    repo: str
    license: str
    url_base: str
    root: Path
    content_root: Path
    default_category: str
    clone_url: str = ""
    mdbook: bool = False
    skip_dirs: frozenset[str] = frozenset()
    skip_rel: frozenset[str] = frozenset()
    only_dirs: frozenset[str] = frozenset()
    suffixes: frozenset[str] = MARKDOWN_SUFFIXES
    report_name: str = ""

    def label(self) -> str:
        """Return the name used when reporting this source."""
        return self.report_name or self.repo

    def source_url(self, rel: str) -> str:
        """Build a link to the original file.

        Args:
            rel: ``content_root``-relative POSIX path.

        Returns:
            An absolute URL, or ``""`` for locally authored content.
        """
        if not self.url_base:
            return ""
        return self.url_base + quote(rel)


#: Shared with the UI's About page. Both upstream licenses require
#: attribution, and HackTricks additionally restricts commercial use.
PAYLOADS_LICENSE = "MIT"
HACKTRICKS_LICENSE = "CC BY-NC 4.0"
LOCAL_LICENSE = "Local notes (author's own)"

PAYLOADS = Source(
    key="patt",
    repo="PayloadsAllTheThings",
    license=PAYLOADS_LICENSE,
    url_base="https://github.com/swisskyrepo/PayloadsAllTheThings/blob/master/",
    root=PAYLOADS_SRC,
    content_root=PAYLOADS_SRC,
    default_category="Payloads",
    clone_url="https://github.com/swisskyrepo/PayloadsAllTheThings.git",
    skip_dirs=frozenset({"Images", ".github", ".git", "Intruder", "Files"}),
    # "_template_vuln" is the contribution boilerplate, not content, so it
    # is excluded here rather than reported as deferred web scope.
    skip_rel=frozenset(
        {
            "README.md",
            "CONTRIBUTING.md",
            "DISCLAIMER.md",
            "_LEARNING_AND_SOCIALS",
            "_template_vuln",
        }
    ),
)

HACKTRICKS = Source(
    key="hacktricks",
    repo="HackTricks",
    license=HACKTRICKS_LICENSE,
    url_base="https://github.com/HackTricks-wiki/hacktricks/blob/master/src/",
    root=HACKTRICKS_SRC,
    content_root=HACKTRICKS_SRC / "src",
    default_category="Commands",
    clone_url="https://github.com/HackTricks-wiki/hacktricks.git",
    mdbook=True,
    # "files" holds binary attachments (zip/pdf/tarballs), not pages.
    skip_dirs=frozenset({"banners", "images", ".git", "welcome", "todo", "files"}),
    skip_rel=frozenset({"SUMMARY.md", "README.md", "LICENSE.md"}),
)

#: The author's own HTB script and cheat-sheet repository. Ingested whole:
#: every file under the six listed directories is web-app material, so no
#: web-scope filter and no TODO deferral apply to it (see
#: :mod:`ingestion.webscope`). ``suffixes`` is empty, meaning no extension
#: filter — the tree holds shell scripts with no extension at all and a
#: ``.pth`` file that is really Python, so the contents decide, not the
#: filename.
#:
#: The repository lives on GitLab; that is where it is cloned from and
#: pulled from. ``url_base`` still points at the GitHub mirror because the
#: committed snapshot's ``source_url`` values were built with it, and a
#: change here is only picked up by entries that are rebuilt.
HTB_SCRIPTS = Source(
    key="htb",
    repo="HTB-Scripts",
    license="GPL-3.0-or-later",
    url_base="https://github.com/LinuxUser255/HTB-Scripts/blob/main/",
    root=HTB_SCRIPTS_SRC,
    content_root=HTB_SCRIPTS_SRC,
    default_category="Tools",
    clone_url="https://gitlab.com/LinuxUser255/HTB-Scripts.git",
    skip_dirs=frozenset({".git", ".idea"}),
    only_dirs=frozenset({"Cloud", "Exploits", "Scanning", "Shells", "Utils", "Web"}),
    suffixes=frozenset(),
)

#: Suffixes ingested from the Web Security Academy series. Unlike
#: HTB-Scripts (whose ``suffixes`` is empty, meaning no extension filter),
#: this tree mixes notes and lab code with real binaries — the per-topic
#: ``theory/`` directories carry slide PDFs and a ``.pptx``, and ``extra/``
#: holds a ``.png``. An allowlist keeps those out without having to name
#: each ``theory`` directory, while still admitting the text notes that
#: sit beside them. Everything listed here is UTF-8 text: prose notes
#: (``.md``/``.txt``), lab solvers and proof-of-concept payloads (Python,
#: HTML, PHP, XML/SVG, JavaScript, shell, and the ``scripts/`` urlencode
#: ports in C, Go, Java, and Rust).
WSA_SUFFIXES = frozenset(
    {
        ".md",
        ".txt",
        ".py",
        ".html",
        ".php",
        ".xml",
        ".svg",
        ".js",
        ".sh",
        ".c",
        ".go",
        ".java",
        ".rs",
    }
)

#: The author's fork of the PortSwigger Web Security Academy series:
#: per-topic notes plus refactored lab-solver scripts and PoC payloads,
#: organized one directory per vulnerability class. Curated for web-app
#: work, so — like HTB-Scripts and ``authored/`` — it is ingested whole
#: and never deferred to ``TODO.md`` (see :mod:`ingestion.webscope`). Its
#: top-level directory is the vulnerability class, which lands these pages
#: under the Payloads category alongside PayloadsAllTheThings. Hosted on
#: GitLab, like HTB-Scripts; see the note there about ``url_base``.
WSA = Source(
    key="wsa",
    repo="Web-Security-Academy-Series",
    license="GPL-3.0-or-later",
    url_base="https://github.com/LinuxUser255/Web-Security-Academy-Series/blob/main/",
    root=WSA_SRC,
    content_root=WSA_SRC,
    default_category="Payloads",
    clone_url="https://gitlab.com/LinuxUser255/Web-Security-Academy-Series.git",
    skip_dirs=frozenset({".git", ".idea"}),
    # Root-level repo guidance and link lists, not reference content —
    # excluded the same way each source's README is.
    skip_rel=frozenset({"README.md", "AGENTS.md", "CLAUDE.md", "TODO.md"}),
    suffixes=WSA_SUFFIXES,
)

#: Content written for Opcode itself, not ingested from anywhere. It lives
#: in ``authored/`` — ingestion *input*, kept out of ``content/`` because
#: that directory is generated and gets rebuilt from scratch.
#:
#: These files carry YAML frontmatter (title, category, tool, …). Authored
#: content has no upstream path to infer metadata from, so it declares it
#: explicitly instead; the containing directory is the fallback category.
#: Always in scope, and never deferred to ``TODO.md``.
AUTHORED = Source(
    key="opcode",
    repo="Opcode (authored)",
    license="GPL-3.0-or-later",
    url_base="",
    root=AUTHORED_PATH,
    content_root=AUTHORED_PATH,
    default_category="Tools",
    skip_dirs=frozenset({".git"}),
    # authored/README.md documents how to write these pages. It is
    # guidance for authors, not reference content, so it is not ingested.
    skip_rel=frozenset({"README.md"}),
)

#: Suffixes rendered as markdown documents. Everything else from a
#: script source is wrapped in a fenced code block.
DOC_SUFFIXES = frozenset({".md", ".txt"})

#: Pygments lexer names by file extension.
LANGUAGE_BY_SUFFIX = {
    ".py": "python",
    ".pth": "python",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "zsh",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".rb": "ruby",
    ".pl": "perl",
    ".ps1": "powershell",
    ".php": "php",
    ".js": "javascript",
    ".sql": "sql",
    ".c": "c",
    ".go": "go",
    ".html": "html",
    ".xml": "xml",
    ".svg": "xml",
    ".java": "java",
    ".rs": "rust",
}

_SHEBANG_LANGUAGES = (
    ("python", "python"),
    ("bash", "bash"),
    ("zsh", "zsh"),
    ("sh", "bash"),
    ("perl", "perl"),
    ("ruby", "ruby"),
    ("node", "javascript"),
)


def language_for(rel: str, body: str) -> str:
    """Infer a Pygments lexer name for a raw script.

    The extension decides when there is one. Otherwise the shebang does —
    this tree contains an executable shell script with no extension at
    all, and a ``.pth`` file whose contents are Python.

    Args:
        rel: ``content_root``-relative POSIX path.
        body: File contents.

    Returns:
        A lexer name, or ``"text"`` when nothing identifies the file.
    """
    suffix = Path(rel).suffix.lower()
    if suffix in LANGUAGE_BY_SUFFIX:
        return LANGUAGE_BY_SUFFIX[suffix]
    first = (body or "").lstrip().split("\n", 1)[0]
    if first.startswith("#!"):
        lowered = first.lower()
        for needle, language in _SHEBANG_LANGUAGES:
            if needle in lowered:
                return language
    return "text"


#: Every tree ingested, in a deterministic order.
ALL_SOURCES = (
    AUTHORED,
    PAYLOADS,
    HACKTRICKS,
    HTB_SCRIPTS,
    WSA,
)


def _is_skipped(source: Source, path: Path) -> bool:
    """Return whether ``path`` is excluded by this source's rules."""
    rel = path.relative_to(source.content_root)
    parts = rel.parts
    if any(part in source.skip_dirs for part in parts):
        return True
    if rel.as_posix() in source.skip_rel or parts[0] in source.skip_rel:
        return True
    if source.only_dirs and parts[0] not in source.only_dirs:
        return True
    return False


def iter_files(source: Source) -> Iterator[Path]:
    """Yield ingestable files under a source, in deterministic order.

    Args:
        source: The tree to walk.

    Returns:
        Matching paths, sorted, with this source's exclusions applied.
        Yields nothing when the source is not present on disk.
    """
    if not source.content_root.is_dir():
        return
    for path in sorted(source.content_root.rglob("*")):
        if not path.is_file():
            continue
        if source.suffixes and path.suffix.lower() not in source.suffixes:
            continue
        if _is_skipped(source, path):
            continue
        yield path


#: HackTricks top-level directories mapped to the engagement context the
#: brief asks Commands to be organized by. Unmapped directories are
#: humanized and logged, so a new upstream section is visible rather than
#: silently absorbed.
HACKTRICKS_CONTEXT = {
    "generic-methodologies-and-resources": "Methodology",
    "generic-hacking": "Methodology",
    "network-services-pentesting": "Service Enumeration",
    "pentesting-web": "Web",
    "linux-hardening": "Linux Privilege Escalation",
    "windows-hardening": "Windows Privilege Escalation",
    "macos-hardening": "macOS",
    "mobile-pentesting": "Mobile",
    "binary-exploitation": "Binary Exploitation",
    "reversing": "Reversing",
    "crypto": "Cryptography",
    "stego": "Steganography",
    "blockchain": "Blockchain",
    "AI": "AI",
    "hardware-physical-access": "Hardware",
    "privacy": "Privacy",
    "forensics": "Forensics",
}

#: More specific HackTricks prefixes, checked before the top-level map.
#: The ``pentesting-web`` subtree under network services is per-server and
#: per-stack material (IIS, Tomcat, WordPress, …). Inheriting its parent's
#: "Service Enumeration" label would misfile 89 web pages in a web-only
#: corpus, so it gets its own context.
HACKTRICKS_SUBCONTEXT = (
    ("network-services-pentesting/pentesting-web/", "Web Servers and Stacks"),
)

_unmapped_contexts: set[str] = set()


def humanize(name: str) -> str:
    """Turn a directory slug into a readable label."""
    return " ".join(word.capitalize() for word in re.split(r"[-_]+", name) if word)


def vuln_class_for(source: Source, rel: str) -> str | None:
    """Classify an entry by its top-level directory.

    For PayloadsAllTheThings that directory *is* the vulnerability class
    ("SQL Injection"). For HackTricks it is the engagement context.

    Args:
        source: Owning source.
        rel: ``content_root``-relative POSIX path.

    Returns:
        A display label, or None for a file sitting at the content root.
    """
    parts = Path(rel).parts
    if len(parts) < 2:
        return None
    top = parts[0]
    if source is HACKTRICKS:
        for prefix, label in HACKTRICKS_SUBCONTEXT:
            if rel.startswith(prefix):
                return label
        mapped = HACKTRICKS_CONTEXT.get(top)
        if mapped:
            return mapped
        if top not in _unmapped_contexts:
            _unmapped_contexts.add(top)
            logger.info("unmapped HackTricks section %r -> humanized", top)
        return humanize(top)
    return top if source is PAYLOADS else humanize(top)


#: Tool vocabulary used to *tag* entries. The UI's tool filter is built
#: from the tags that ingestion actually assigned, so it never shows a
#: tool the corpus does not mention.
#:
#: Service and protocol names (ssh, smb, mysql, ldap, …) are deliberately
#: absent: HackTricks has a page per service, and admitting them would
#: flood a filter meant for "which binary do I run" with transport names.
TOOL_KEYWORDS = frozenset(
    {
        "adidnsdump",
        "aircrack-ng",
        "amass",
        "apktool",
        "arpspoof",
        "autopsy",
        "bettercap",
        "binwalk",
        "bloodhound",
        "bloodyad",
        "burp",
        "certify",
        "certipy",
        "cewl",
        "checksec",
        "chisel",
        "coercer",
        "crackmapexec",
        "crunch",
        "cupp",
        "cyberchef",
        "dirb",
        "dirbuster",
        "dnsenum",
        "dnsrecon",
        "enum4linux",
        "ettercap",
        "evil-winrm",
        "feroxbuster",
        "ffuf",
        "fierce",
        "frida",
        "gdb",
        "ghidra",
        "gitleaks",
        "gobuster",
        "gowitness",
        "hashcat",
        "hashid",
        "hcxdumptool",
        "hydra",
        "ike-scan",
        "impacket",
        "jadx",
        "john",
        "joomscan",
        "kerbrute",
        "ldapsearch",
        "linpeas",
        "masscan",
        "medusa",
        "metasploit",
        "mimikatz",
        "mitmproxy",
        "msfvenom",
        "netexec",
        "nikto",
        "nmap",
        "ntlmrelayx",
        "nuclei",
        "objection",
        "onesixtyone",
        "patator",
        "petitpotam",
        "powerup",
        "powerview",
        "proxychains",
        "pspy",
        "pwntools",
        "radare2",
        "reaver",
        "recon-ng",
        "responder",
        "ropper",
        "rubeus",
        "rustscan",
        "scoutsuite",
        "seatbelt",
        "seclists",
        "secretsdump",
        "semgrep",
        "sharphound",
        "shodan",
        "smbmap",
        "snmpwalk",
        "socat",
        "sqlmap",
        "sslscan",
        "strace",
        "sublist3r",
        "subfinder",
        "testssl",
        "theharvester",
        "trivy",
        "trufflehog",
        "tshark",
        "volatility",
        "wfuzz",
        "winpeas",
        "wireshark",
        "wpscan",
        "yara",
        "zaproxy",
    }
)

#: Spellings that mean the same tool.
TOOL_ALIASES = {
    "nxc": "netexec",
    "john-the-ripper": "john",
    "hash-identifier": "hashid",
    "msfconsole": "metasploit",
    "burpsuite": "burp",
    "zap": "zaproxy",
}

_TOOL_RE = re.compile(
    r"\b(?:"
    + "|".join(
        re.escape(name)
        for name in sorted(TOOL_KEYWORDS | set(TOOL_ALIASES), key=len, reverse=True)
    )
    + r")\b",
    re.IGNORECASE,
)

#: Body-text tool detection is deliberately strict. A page that merely
#: *mentions* a tool is not a cheat sheet for it, and a loose threshold
#: made the tool filter untrustworthy in practice: an AI/MCP page picked
#: up "burp" and a general Linux-commands page picked up "nmap" off three
#: incidental mentions each. Recall is not lost by being strict here —
#: full-text search still finds every mention. The filter is for "which
#: tool is this page about", so it demands both volume and dominance.
BODY_TOOL_MIN = 8

#: Share of all tool mentions on the page the winner must account for.
BODY_TOOL_DOMINANCE = 0.6


def _canonical(name: str) -> str:
    """Resolve an alias to its canonical tool name."""
    lowered = name.lower()
    return TOOL_ALIASES.get(lowered, lowered)


def _first_tool(text: str) -> str | None:
    """Return the first tool mentioned in ``text``, canonicalized."""
    match = _TOOL_RE.search(text or "")
    return _canonical(match.group(0)) if match else None


#: Dotted tokens — hostnames, domains, and filenames. A tool name inside
#: one is not a mention of the tool: an Oracle SQL-injection page scored
#: ten "nmap" hits purely from ``scanme.nmap.org``, nmap's public test
#: host used as an out-of-band exfiltration target, and was tagged as an
#: nmap page. ``\b`` does not help, because ``.`` is a non-word character
#: and so there *is* a boundary before ``nmap`` in ``scanme.nmap.org``.
#: These spans are removed before counting. A sentence-final "run nmap."
#: is untouched, since a dot must sit *between* word characters to match.
_DOTTED_TOKEN_RE = re.compile(r"\b[\w-]+(?:\.[\w-]+)+\b")
_URL_RE = re.compile(r"\w+://\S+")


def _strip_locators(text: str) -> str:
    """Remove URLs and dotted hostnames/filenames from ``text``."""
    return _DOTTED_TOKEN_RE.sub(" ", _URL_RE.sub(" ", text or ""))


def _dominant_tool(body: str) -> str | None:
    """Return the tool a body is plausibly *about*, or None.

    Requires both at least :data:`BODY_TOOL_MIN` mentions and at least
    :data:`BODY_TOOL_DOMINANCE` of every tool mention on the page, so a
    page that name-drops a dozen tools tags none of them. Mentions inside
    a URL or hostname are not counted at all — see
    :data:`_DOTTED_TOKEN_RE`.
    """
    counts = Counter(
        _canonical(name) for name in _TOOL_RE.findall(_strip_locators(body))
    )
    if not counts:
        return None
    tool, hits = counts.most_common(1)[0]
    if hits < BODY_TOOL_MIN:
        return None
    if hits / sum(counts.values()) < BODY_TOOL_DOMINANCE:
        return None
    return tool


def detect_tool(rel: str, title: str, body: str) -> str | None:
    """Infer which tool an entry is about.

    Checked in descending order of confidence: the filename, then the
    rest of the path and the title, then repeated mentions in the body.

    Args:
        rel: ``content_root``-relative POSIX path.
        title: Entry title.
        body: Cleaned entry body.

    Returns:
        A canonical tool name, or None when the page is not tool-specific.
    """
    stem = Path(rel).stem.replace("_", "-")
    return (
        _first_tool(stem)
        or _first_tool(f"{Path(rel).parent.as_posix()} {title}")
        or _dominant_tool(body)
    )


def _slug(text: str) -> str:
    """Lowercase, hyphenated token for a tag."""
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def tags_for(
    source: Source, vuln_class: str | None, tool: str | None, extra: list[str]
) -> list[str]:
    """Build the entry's tag list, deduplicated and order-stable.

    Args:
        source: Owning source.
        vuln_class: Classification label, if any.
        tool: Detected tool, if any.
        extra: Additional raw tags (language, folder names).

    Returns:
        Lowercase hyphenated tags.
    """
    raw = [source.key, vuln_class or "", tool or "", *extra]
    seen: dict[str, None] = {}
    for item in raw:
        slug = _slug(item)
        if slug:
            seen.setdefault(slug, None)
    return list(seen)
