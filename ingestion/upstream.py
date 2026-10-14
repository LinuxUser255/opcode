# SPDX-License-Identifier: GPL-3.0-or-later
"""Pull the source-repository clones forward before a re-sync.

    python -m ingestion.upstream        # pull every registered clone

This is the only code in Opcode that touches the network. It runs on the
host, by hand, through ``resync.py`` or the command above — never in the
container, which has no outbound access of any kind, and never on a
schedule.

Each clone is brought up to date on its current branch with a
fast-forward only, under rules that mirror the re-sync contract in
:mod:`ingestion.pipeline`:

* **Never destroys local work.** A clone with uncommitted or untracked
  changes is skipped and reported. It is not stashed, reset, or pulled
  over. A stray file in a clone would otherwise be ingested as if it
  were upstream content.
* **Never merges or rebases.** Only a fast-forward is accepted. A branch
  that has diverged from its upstream is reported and left alone.
* **Pulls from the registered remote only.** ``origin`` must point at the
  repository named by :attr:`ingestion.sources.Source.clone_url`. A clone
  whose origin is somewhere else — the GitHub mirror of a GitLab
  repository, say — is reported and skipped rather than updated from the
  wrong place.
* **Reports every outcome.** A missing directory, a directory that is not
  a git checkout, a wrong remote, and a failed fetch are each a distinct
  status in the report. Nothing is skipped silently.
"""

from __future__ import annotations

import logging
import os
import re
import shutil

# bandit B404: git is run with a fixed argv and shell=False, never a shell.
import subprocess  # nosec B404
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from ingestion import sources
from ingestion.sources import Source

logger = logging.getLogger(__name__)

#: Every outcome a pull can have. ``updated`` and ``up-to-date`` are the
#: two successes; ``local`` is an authored source with nothing to pull;
#: everything else is a reason the clone was left as it was.
PullStatus = Literal[
    "updated",
    "up-to-date",
    "local",
    "dirty",
    "diverged",
    "wrong-remote",
    "not-a-checkout",
    "missing",
    "failed",
]

#: Statuses that mean a clone that *should* have been pulled was not.
BLOCKED: frozenset[str] = frozenset(
    {"dirty", "diverged", "wrong-remote", "not-a-checkout", "missing", "failed"}
)


class GitError(Exception):
    """A git command failed, or git is not installed."""


@dataclass(frozen=True)
class PullResult:
    """What happened to one source's clone.

    Attributes:
        source: The source's report label.
        root: The clone's directory.
        status: One of :data:`PullStatus`.
        detail: Human-readable explanation, always set for a blocked status.
        before: Commit the clone was at before the pull (``""`` if unknown).
        after: Commit the clone is at now (``""`` if unknown).
    """

    source: str
    root: Path
    status: PullStatus
    detail: str = ""
    before: str = ""
    after: str = ""

    def line(self) -> str:
        """Render this result as one report line."""
        if self.status == "updated":
            return (
                f"  {self.source}: updated {self.before[:7]} -> "
                f"{self.after[:7]} ({self.detail})"
            )
        if self.status == "up-to-date":
            return f"  {self.source}: up to date at {self.after[:7]}"
        return f"  {self.source}: {self.status} - {self.detail}"


@dataclass
class PullReport:
    """Every clone's outcome from one run, in source order."""

    results: list[PullResult] = field(default_factory=list)

    def blocked(self) -> list[PullResult]:
        """Return the results for clones that should have moved but did not."""
        return [result for result in self.results if result.status in BLOCKED]

    def summary(self) -> str:
        """Return a multi-line human summary with one line per source."""
        counts = Counter(result.status for result in self.results)
        header = "pull: " + ", ".join(f"{key}={n}" for key, n in sorted(counts.items()))
        return "\n".join([header, *(result.line() for result in self.results)])


_SCP_LIKE_RE = re.compile(r"^(?:[\w.-]+@)?(?P<host>[\w.-]+):(?P<path>[^/].*)$")


def repo_identity(url: str) -> tuple[str, str]:
    """Reduce a git URL to ``(host, path)`` so transport does not matter.

    ``git@gitlab.com:User/Repo.git``, ``ssh://git@gitlab.com/User/Repo.git``
    and ``https://gitlab.com/User/Repo.git`` all name the same repository
    and all reduce to ``("gitlab.com", "user/repo")``. A local path reduces
    to an empty host and the path itself.

    Args:
        url: A git remote URL in any syntax git accepts.

    Returns:
        A lowercase ``(host, path)`` pair with any ``.git`` suffix removed.
    """
    url = url.strip()
    match = _SCP_LIKE_RE.match(url) if "://" not in url else None
    if match:
        host, path = match.group("host"), match.group("path")
    else:
        parts = urlsplit(url)
        host, path = parts.hostname or "", parts.path
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[: -len(".git")]
    return host.lower(), path.lower()


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run one git command in ``root`` and return the completed process.

    Raises:
        GitError: If git is not installed.
    """
    git = shutil.which("git")
    if git is None:
        raise GitError("git is not installed")
    # GIT_TERMINAL_PROMPT=0 turns a credential prompt into a failure, so a
    # private repository without access is reported instead of hanging.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    # bandit B603: the argv is built here from a resolved binary and
    # literal arguments; nothing is interpolated and shell=False.
    return subprocess.run(  # nosec B603
        [git, "-C", str(root), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _git(root: Path, *args: str) -> str:
    """Run one git command and return its stdout, stripped.

    Raises:
        GitError: If the command exits non-zero, with git's stderr.
    """
    proc = _run(root, *args)
    if proc.returncode != 0:
        raise GitError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout.strip()


def _is_ancestor(root: Path, commit: str, of: str) -> bool:
    """Return whether ``commit`` is reachable from ``of``.

    Raises:
        GitError: On any exit status other than git's documented 0 or 1.
    """
    proc = _run(root, "merge-base", "--is-ancestor", commit, of)
    if proc.returncode not in (0, 1):
        raise GitError(proc.stderr.strip() or "git merge-base failed")
    return proc.returncode == 0


def _dirty_detail(status_lines: str) -> str:
    """Summarize ``git status --porcelain`` output for the report.

    Each line is a two-character status, a space, and the path. The
    status is split off rather than sliced because :func:`_git` strips
    the output, which removes a leading space from the first line.
    """
    paths = [line.strip().split(None, 1)[-1] for line in status_lines.splitlines()]
    shown = ", ".join(paths[:5])
    if len(paths) > 5:
        shown += f", ... ({len(paths)} paths)"
    return f"uncommitted changes ({shown}); commit, stash, or discard them first"


def _fast_forward(source: Source, root: Path) -> PullResult:
    """Fetch ``origin`` and fast-forward the current branch to its upstream.

    Raises:
        GitError: If any git step fails, including a branch with no
            upstream configured.
    """
    label = source.label()
    before = _git(root, "rev-parse", "HEAD")
    _git(root, "fetch", "--quiet", "origin")
    upstream = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    target = _git(root, "rev-parse", "@{u}")
    if target == before:
        return PullResult(label, root, "up-to-date", before=before, after=before)
    if not _is_ancestor(root, before, target):
        ahead = _git(root, "rev-list", "--count", f"{target}..{before}")
        return PullResult(
            label,
            root,
            "diverged",
            f"{ahead} local commit(s) not on {upstream}; not merged",
            before=before,
            after=before,
        )
    _git(root, "merge", "--ff-only", "--quiet", target)
    count = _git(root, "rev-list", "--count", f"{before}..{target}")
    return PullResult(
        label,
        root,
        "updated",
        f"{count} commit(s) from {upstream}",
        before=before,
        after=target,
    )


def _pull_checkout(source: Source, root: Path) -> PullResult:
    """Apply the safety checks to a git checkout, then fast-forward it."""
    label = source.label()
    origin = _git(root, "remote", "get-url", "origin")
    if repo_identity(origin) != repo_identity(source.clone_url):
        return PullResult(
            label,
            root,
            "wrong-remote",
            f"origin is {origin}, expected {source.clone_url}; not pulled",
        )
    status = _git(root, "status", "--porcelain", "--untracked-files=normal")
    if status:
        return PullResult(label, root, "dirty", _dirty_detail(status))
    return _fast_forward(source, root)


def pull_source(source: Source) -> PullResult:
    """Bring one source's clone up to date, or report why it was left alone.

    Args:
        source: The source whose ``root`` is the clone to update.

    Returns:
        The outcome. Never raises for a git failure; that is a ``failed``
        result carrying git's message.
    """
    root = source.root
    label = source.label()
    if not source.clone_url:
        return PullResult(label, root, "local", "not a clone; nothing to pull")
    if not root.is_dir():
        return PullResult(label, root, "missing", f"{root} does not exist")
    if not (root / ".git").exists():
        return PullResult(label, root, "not-a-checkout", f"{root} has no .git")
    try:
        return _pull_checkout(source, root)
    except GitError as exc:
        logger.warning("pull failed for %s: %s", label, exc)
        return PullResult(label, root, "failed", str(exc))


def pull_all(targets: Iterable[Source] = sources.ALL_SOURCES) -> PullReport:
    """Pull every registered clone, in source order.

    Args:
        targets: The sources to pull. Defaults to every registered source;
            tests pass synthetic ones.

    Returns:
        One result per source, blocked clones included.
    """
    report = PullReport()
    for source in targets:
        result = pull_source(source)
        logger.info("%s: %s", result.source, result.status)
        report.results.append(result)
    return report


def main() -> None:
    """CLI: pull every clone and print the report; exit 1 if any was blocked."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    report = pull_all()
    print(report.summary())
    if report.blocked():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
