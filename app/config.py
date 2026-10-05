# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment-driven paths and source metadata.

``HOST`` defaults to bind-all (0.0.0.0) because this process runs in a
container network namespace and Compose publishes ``PORT`` on the host.
Binding 127.0.0.1 inside the container would make that mapping
unreachable. There is no auth; nothing is exposed beyond what the operator
already has locally. See the ``# nosec B104`` on the default.

Source repositories are only read by the ingestion tools (build/sync time),
never by the running web app. Their paths are env-overridable so ingestion
works on any machine regardless of clone location.
"""

from __future__ import annotations

import os
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent

DATA_PATH = Path(os.environ.get("DATA_PATH", "/data")).resolve()
DB_PATH = DATA_PATH / "opcode.db"
HOST = os.environ.get("HOST", "0.0.0.0")  # nosec B104
PORT = int(os.environ.get("PORT", "8775"))

_content = os.environ.get("CONTENT_PATH", "").strip()
CONTENT_PATH = Path(_content).resolve() if _content else (_REPO_ROOT / "content")

#: Hand-written content authored for Opcode itself. This is ingestion
#: *input*, deliberately kept outside ``content/`` — that directory is
#: generated output and is routinely deleted and rebuilt, which would
#: destroy anything authored inside it.
_authored = os.environ.get("AUTHORED_PATH", "").strip()
AUTHORED_PATH = Path(_authored).resolve() if _authored else (_REPO_ROOT / "authored")

APP_NAME = "Opcode"

#: The three top-level content categories. Search and browse filter on these.
CATEGORIES = ("Payloads", "Commands", "Tools")

_HACKING_ROOT = Path(os.environ.get("HACKING_ROOT", str(_REPO_ROOT.parent))).resolve()


def _source_path(env_key: str, default_name: str) -> Path:
    """Resolve a source-repo path from the env or the sibling default."""
    raw = os.environ.get(env_key, "").strip()
    return Path(raw).resolve() if raw else (_HACKING_ROOT / default_name)


#: Clone locations read only by the ingestion tools.
#: Each default is the directory name a plain ``git clone`` of that
#: repository produces, so sibling checkouts resolve with no
#: configuration. These are matched **case-sensitively** on Linux, so the
#: spelling has to track the upstream slug exactly — ``interviewprep`` is
#: lowercase upstream (gitlab.com/LinuxUser255/interviewprep), and a
#: default of ``InterviewPrep`` would never match a fresh clone.
PAYLOADS_SRC = _source_path("PAYLOADS_SRC", "PayloadsAllTheThings")
HACKTRICKS_SRC = _source_path("HACKTRICKS_SRC", "hacktricks")
INTERVIEWPREP_SRC = _source_path("INTERVIEWPREP_SRC", "interviewprep")
HTB_SCRIPTS_SRC = _source_path("HTB_SCRIPTS_SRC", "HTB-Scripts")
