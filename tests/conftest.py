# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared fixtures.

``app.config`` resolves its paths from the environment at import time, so
the environment is redirected at module scope here — before any ``app``
module is imported — to a throwaway directory. That also points the three
source-repo paths at synthetic trees, so no test ever reads the real
PayloadsAllTheThings / HackTricks clones and results do not depend on
whatever happens to be checked out.

The synthetic tree deliberately straddles the web-scope boundary: some
files sit in allowed areas and some in deferred ones, so the scope filter
and the ``TODO.md`` inventory are both exercised.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="opcode-tests-"))

os.environ["DATA_PATH"] = str(_TMP / "data")
os.environ["CONTENT_PATH"] = str(_TMP / "content")
os.environ["PAYLOADS_SRC"] = str(_TMP / "src-payloads")
os.environ["HACKTRICKS_SRC"] = str(_TMP / "src-hacktricks")
os.environ["INTERVIEWPREP_SRC"] = str(_TMP / "src-notes")
os.environ["HTB_SCRIPTS_SRC"] = str(_TMP / "src-htb")
os.environ["AUTHORED_PATH"] = str(_TMP / "authored")

import pytest  # noqa: E402

from app.config import CONTENT_PATH  # noqa: E402
from app.db import db, init_db  # noqa: E402
from ingestion import sources  # noqa: E402

# --- in-scope (web) source pages ---------------------------------------

PAYLOAD_PAGE = """# MySQL Injection

Notes about MySQL.

## Comments
```sql
-- comment
```

## Shell
```bash
mysql -u root -p \\
  -e 'select 1'
```
"""

HACKTRICKS_PAGE = """# Pentesting Something

{{#include ../../banners/hacktricks-training.md}}

Intro text.
- bullet interrupting a paragraph

![screenshot](../images/shot.png)

{{#ref}}
other-page.md
{{#endref}}

{{#tabs}}
{{#tab name="Linux"}}
```bash
ffuf -w list -u http://x/FUZZ
```
{{#endtab}}
{{#endtabs}}
"""

# Filename names the tool, which is the highest-confidence signal.
HACKTRICKS_TOOL_PAGE = """# SQLMap Summary

Running sqlmap against a target.

```bash
sqlmap -u http://x/?id=1 --batch
```
"""

# No tool in the filename; the body must carry it on repetition alone.
HACKTRICKS_BODY_TOOL_PAGE = (
    "# Fuzzing Notes\n\n"
    + ("Use wfuzz for this. " * 12)
    + "\n```bash\nwfuzz -w list http://x/FUZZ\n```\n"
)

WEB_SERVER_PAGE = "# Tomcat\n\nTomcat notes.\n"

CODE_ARTIFACT = """id: HTB-Scripts/Exploits/blind-sqli.py
title: blind-sqli.py
category: Exploits
language: bash
description: ''
tags: Exploits,bash
relpath: HTB-Scripts/Exploits/blind-sqli.py
body: |
  #!/usr/bin/env bash
  echo hi
"""

WEB_CHECKLIST = "# Web App Pentest Checklist\n\n- [ ] map the app\n"

# --- out-of-scope (deferred) source pages -------------------------------

DEFERRED_PAYLOAD = "# Java RMI\n\nNot web.\n"
DEFERRED_HACKTRICKS = "# Kerberoast\n\nActive Directory, not web.\n"
DEFERRED_NOTES_DOC = "# LLM direct prompt injection\n\nNot classic web.\n"

HTB_SHELL_SCRIPT = "#!/usr/bin/env bash\n# scan helper\nnmap -sV target   \n"
HTB_NO_EXTENSION = "#!/bin/bash\necho model\n"
HTB_PYTHON_PTH = "import torch\nprint(1)\n"
HTB_DOC = "# Reverse Shell Cheatsheet\n\nCommands for shells.\n"
HTB_WEB_DOC = "# Web App Pentest Checklist\n\n- [ ] map the app\n"

AUTHORED_FFUF = """---
title: ffuf
category: Tools
tool: ffuf
vuln_class: Content Discovery
canonical: true
tags: [fuzzing, recon]
---

# ffuf

Fast web fuzzer.

```bash
ffuf -u http://x/FUZZ \\
  -w list.txt
```
"""

AUTHORED_NO_FRONTMATTER = "# Plain Authored Page\n\nNo frontmatter here.\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_sources() -> None:
    """Create the synthetic upstream trees the ingestion tests read."""
    payloads = sources.PAYLOADS.content_root
    _write(payloads / "SQL Injection" / "MySQL Injection.md", PAYLOAD_PAGE)
    _write(payloads / "README.md", "# index\nskip me\n")
    _write(payloads / "XSS Injection" / "Images" / "a.md", "# asset\n")
    _write(payloads / "Java RMI" / "README.md", DEFERRED_PAYLOAD)

    ht = sources.HACKTRICKS.content_root
    _write(ht / "pentesting-web" / "thing.md", HACKTRICKS_PAGE)
    _write(ht / "pentesting-web" / "sqlmap.md", HACKTRICKS_TOOL_PAGE)
    _write(ht / "pentesting-web" / "fuzzing.md", HACKTRICKS_BODY_TOOL_PAGE)
    _write(
        ht / "network-services-pentesting" / "pentesting-web" / "tomcat.md",
        WEB_SERVER_PAGE,
    )
    _write(ht / "SUMMARY.md", "# nav\nskip\n")
    _write(ht / "banners" / "ad.md", "# ad\nskip\n")
    _write(
        ht / "windows-hardening" / "active-directory-methodology" / "kerb.md",
        DEFERRED_HACKTRICKS,
    )

    code = sources.NOTES_CODE.content_root
    _write(code / "Exploits" / "Unrested" / "blind-sqli.py.yaml", CODE_ARTIFACT)
    _write(code / "Utils" / "codesearch.sh.yaml", CODE_ARTIFACT)

    authored = sources.AUTHORED.content_root
    _write(authored / "Tools" / "ffuf-cheatsheet.md", AUTHORED_FFUF)
    _write(authored / "Commands" / "plain.md", AUTHORED_NO_FRONTMATTER)

    htb = sources.HTB_SCRIPTS.content_root
    _write(htb / "Scanning" / "nmapscan.sh", HTB_SHELL_SCRIPT)
    _write(htb / "Shells" / "reverse-shell-cheatsheet.md", HTB_DOC)
    _write(htb / "Web" / "WebAppPentest_Checklist.md", HTB_WEB_DOC)
    _write(htb / "Exploits" / "Blurry" / "evaluate_model", HTB_NO_EXTENSION)
    _write(htb / "Exploits" / "Blurry" / "malicious.pth", HTB_PYTHON_PTH)
    _write(htb / "Utils" / "codesearch.sh", HTB_SHELL_SCRIPT)
    _write(htb / "Cloud" / "k8s-dump.sh", HTB_SHELL_SCRIPT)
    # Outside the six admitted directories: never reaches the corpus.
    _write(htb / "Windows" / "smb.sh", HTB_SHELL_SCRIPT)
    _write(htb / "README.md", "# repo readme\n")

    library = sources.NOTES_LIBRARY.content_root
    _write(library / "HTB-Scripts" / "Web" / "checklist.md", WEB_CHECKLIST)
    _write(library / "Vuln-Reference" / "LLM" / "01-direct.md", DEFERRED_NOTES_DOC)
    _write(library / "00-job-and-process" / "jd.md", "# job\nnever ingested\n")


@pytest.fixture(scope="session", autouse=True)
def _tree() -> Iterator[None]:
    """Build the synthetic sources once and clean up at the end."""
    build_sources()
    yield
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture
def content_root() -> Iterator[Path]:
    """An empty, per-test ``content/`` snapshot root."""
    root = Path(tempfile.mkdtemp(prefix="opcode-content-", dir=_TMP))
    yield root
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def clean_db() -> Iterator[None]:
    """Initialize SQLite and empty the entries table."""
    init_db()
    with db() as conn:
        conn.execute("DELETE FROM entries")
    yield


@pytest.fixture
def app_content() -> Path:
    """Sync into ``CONTENT_PATH``, which is what ``create_app`` seeds from."""
    from ingestion.pipeline import sync

    sync(CONTENT_PATH)
    return CONTENT_PATH
