# SPDX-License-Identifier: GPL-3.0-or-later
"""The pull step: source clones → up to date, under the safety rules.

These build real git repositories under a temporary directory — a bare
"remote", an "author" clone that pushes to it, and the "clone" Opcode
would read — and drive :mod:`ingestion.upstream` against them. No test
here touches the network or the real source checkouts.
"""

from __future__ import annotations

import dataclasses
import os
import re
import subprocess  # nosec B404
from collections.abc import Iterator
from pathlib import Path

import pytest

from ingestion import sources, upstream
from ingestion.sources import Source

REPO = Path(__file__).resolve().parent.parent

_GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(  # nosec B603 B607
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        env=_GIT_ENV,
        check=True,
    )
    return proc.stdout.strip()


def _commit(repo: Path, name: str, text: str) -> str:
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", f"add {name}")
    return _git(repo, "rev-parse", "HEAD")


@dataclasses.dataclass(frozen=True)
class Repos:
    """The three repositories one test works with."""

    remote: Path
    author: Path
    clone: Path


@pytest.fixture
def repos(tmp_path: Path) -> Iterator[Repos]:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "--initial-branch=main", str(remote))
    author = tmp_path / "author"
    _git(tmp_path, "clone", "-q", str(remote), str(author))
    _git(author, "checkout", "-q", "-b", "main")
    _commit(author, "one.md", "# one\n")
    _git(author, "push", "-q", "-u", "origin", "main")
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", str(remote), str(clone))
    yield Repos(remote, author, clone)


def _source(repos: Repos, clone_url: str | None = None) -> Source:
    """A synthetic source rooted at the test clone."""
    return dataclasses.replace(
        sources.HTB_SCRIPTS,
        root=repos.clone,
        content_root=repos.clone,
        clone_url=clone_url if clone_url is not None else str(repos.remote),
    )


# --- the two successes ---------------------------------------------------


def test_pull_fast_forwards_a_clean_clone(repos: Repos) -> None:
    before = _git(repos.clone, "rev-parse", "HEAD")
    pushed = _commit(repos.author, "two.md", "# two\n")
    _git(repos.author, "push", "-q")

    result = upstream.pull_source(_source(repos))

    assert result.status == "updated"
    assert (result.before, result.after) == (before, pushed)
    assert "1 commit" in result.detail
    assert (repos.clone / "two.md").read_text(encoding="utf-8") == "# two\n"


def test_pull_is_a_no_op_when_current(repos: Repos) -> None:
    head = _git(repos.clone, "rev-parse", "HEAD")
    result = upstream.pull_source(_source(repos))
    assert result.status == "up-to-date"
    assert result.before == result.after == head


# --- the safety rules ----------------------------------------------------


def test_dirty_clone_is_skipped_and_untouched(repos: Repos) -> None:
    """Local changes — tracked or untracked — are never pulled over."""
    _commit(repos.author, "two.md", "# two\n")
    _git(repos.author, "push", "-q")
    head = _git(repos.clone, "rev-parse", "HEAD")
    (repos.clone / "one.md").write_text("# edited locally\n", encoding="utf-8")
    (repos.clone / "stray.pdf").write_text("%PDF-1.4 stray\n", encoding="utf-8")

    result = upstream.pull_source(_source(repos))

    assert result.status == "dirty"
    assert "one.md" in result.detail and "stray.pdf" in result.detail
    assert _git(repos.clone, "rev-parse", "HEAD") == head, "pulled over local work"
    assert (repos.clone / "one.md").read_text(encoding="utf-8") == "# edited locally\n"
    assert not (repos.clone / "two.md").exists()


def test_diverged_clone_is_left_alone(repos: Repos) -> None:
    """A local commit not on the remote is never merged or rebased."""
    local = _commit(repos.clone, "mine.md", "# mine\n")
    _commit(repos.author, "two.md", "# two\n")
    _git(repos.author, "push", "-q")

    result = upstream.pull_source(_source(repos))

    assert result.status == "diverged"
    assert "1 local commit" in result.detail
    assert _git(repos.clone, "rev-parse", "HEAD") == local
    assert not (repos.clone / "two.md").exists()


def test_wrong_remote_is_refused(repos: Repos) -> None:
    """A clone of the mirror is not pulled, even though it would succeed."""
    _commit(repos.author, "two.md", "# two\n")
    _git(repos.author, "push", "-q")
    head = _git(repos.clone, "rev-parse", "HEAD")

    result = upstream.pull_source(
        _source(repos, clone_url="https://gitlab.com/LinuxUser255/HTB-Scripts.git")
    )

    assert result.status == "wrong-remote"
    assert "gitlab.com/LinuxUser255/HTB-Scripts" in result.detail
    assert _git(repos.clone, "rev-parse", "HEAD") == head


def test_missing_and_non_checkout_directories_are_reported(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    base = dataclasses.replace(sources.HTB_SCRIPTS, clone_url="https://x/y.git")
    missing = dataclasses.replace(base, root=tmp_path / "nope")
    not_git = dataclasses.replace(base, root=plain)
    assert upstream.pull_source(missing).status == "missing"
    assert upstream.pull_source(not_git).status == "not-a-checkout"


def test_a_local_source_is_not_pulled() -> None:
    result = upstream.pull_source(sources.AUTHORED)
    assert result.status == "local"
    assert result not in upstream.PullReport([result]).blocked()


def test_pull_all_reports_every_source_in_order(repos: Repos, tmp_path: Path) -> None:
    good = _source(repos)
    gone = dataclasses.replace(good, root=tmp_path / "gone", report_name="Gone")
    report = upstream.pull_all([sources.AUTHORED, good, gone])

    assert [r.status for r in report.results] == ["local", "up-to-date", "missing"]
    assert [r.source for r in report.blocked()] == ["Gone"]
    summary = report.summary()
    assert summary.startswith("pull: local=1, missing=1, up-to-date=1")
    assert "Gone: missing" in summary


# --- remote identity -----------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "git@gitlab.com:LinuxUser255/HTB-Scripts.git",
        "ssh://git@gitlab.com/LinuxUser255/HTB-Scripts.git",
        "https://gitlab.com/LinuxUser255/HTB-Scripts.git",
        "https://GitLab.com/linuxuser255/htb-scripts",
    ],
)
def test_repo_identity_ignores_transport_and_case(url: str) -> None:
    assert upstream.repo_identity(url) == ("gitlab.com", "linuxuser255/htb-scripts")


def test_repo_identity_separates_hosts() -> None:
    github = upstream.repo_identity("git@github.com:LinuxUser255/HTB-Scripts.git")
    gitlab = upstream.repo_identity("git@gitlab.com:LinuxUser255/HTB-Scripts.git")
    assert github != gitlab


# --- the registered sources ----------------------------------------------


def test_personal_sources_are_pulled_from_gitlab() -> None:
    """HTB-Scripts and the Web Security Academy series live on GitLab; the
    GitHub copies are mirrors and must never be the pull source."""
    for source in (sources.HTB_SCRIPTS, sources.WSA):
        host, _ = upstream.repo_identity(source.clone_url)
        assert host == "gitlab.com", source.repo


def test_personal_sources_link_to_gitlab() -> None:
    """The rule is: if it comes from LinuxUser255, it comes from GitLab.
    That covers the per-entry attribution link too, not only the pull."""
    for source in (sources.HTB_SCRIPTS, sources.WSA):
        assert source.url_base.startswith(
            "https://gitlab.com/LinuxUser255/"
        ), source.repo
        assert "/-/blob/" in source.url_base, source.repo
        assert "github.com" not in source.source_url("x.md"), source.repo


def test_every_upstream_source_declares_a_clone_url() -> None:
    for source in sources.ALL_SOURCES:
        if source is sources.AUTHORED:
            assert source.clone_url == ""
        else:
            assert source.clone_url.startswith("https://"), source.repo


_SETUP_SPEC_RE = re.compile(r'^\s*"([A-Z_]+)\|([^|"]+)\|([^"]+)"', re.MULTILINE)
_ENV_TO_SOURCE = {
    "PAYLOADS_SRC": sources.PAYLOADS,
    "HACKTRICKS_SRC": sources.HACKTRICKS,
    "HTB_SCRIPTS_SRC": sources.HTB_SCRIPTS,
    "WSA_SRC": sources.WSA,
}


def test_setup_script_clones_from_the_registered_urls() -> None:
    """``scripts/setup.sh`` cannot import ``Source``, so its clone list is
    a second copy of ``clone_url``. This keeps the two from drifting."""
    text = (REPO / "scripts" / "setup.sh").read_text(encoding="utf-8")
    specs = {var: url for var, _dir, url in _SETUP_SPEC_RE.findall(text)}
    assert set(specs) == set(_ENV_TO_SOURCE), "setup.sh source list changed"
    for var, source in _ENV_TO_SOURCE.items():
        assert specs[var] == source.clone_url, var
