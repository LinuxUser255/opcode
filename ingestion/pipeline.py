# SPDX-License-Identifier: GPL-3.0-or-later
"""Walk the source repositories and maintain the ``content/`` snapshot.

Re-sync semantics, which the brief pins down and this module implements
literally:

* **Idempotent.** An entry whose upstream file still hashes to the
  recorded ``upstream_hash`` is skipped before it is even cleaned, so a
  no-change sync writes nothing and normalization is never re-run blindly
  over the whole corpus.
* **Never silently overwrites a human edit.** If upstream moved *and* the
  stored body no longer hashes to what ingest last produced, the entry is
  flagged for manual review and left exactly as it is. The incoming
  upstream hash is recorded in ``pending_upstream_hash`` so the flag does
  not re-fire on every later run.
* **Never deletes.** An entry whose upstream file disappeared is reported
  as stale, not removed. Deciding to drop content is the operator's call.
* **Upsert by stable id**, so re-running can never produce duplicate rows.
  This is the lesson from Interview Prep's empty-table seed gating, built
  in from the start rather than retrofitted.
"""

from __future__ import annotations

import argparse
import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app import store
from app.config import CONTENT_PATH
from app.contract import Entry, content_hash
from app.errors import IngestError
from ingestion import markdown_clean, sources, todo, webscope, zshnorm
from ingestion.sources import Source
from ingestion.todo import DeferredKey

logger = logging.getLogger(__name__)


@dataclass
class SyncReport:
    """What one sync run did, in terms a human can act on."""

    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    flagged: list[str] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    unchanged: int = 0
    normalized_blocks: int = 0
    deferred: Counter[DeferredKey] = field(default_factory=Counter)

    def counts(self) -> dict[str, int]:
        """Return the run's tallies."""
        return {
            "created": len(self.created),
            "updated": len(self.updated),
            "unchanged": self.unchanged,
            "flagged": len(self.flagged),
            "stale": len(self.stale),
            "unreadable": len(self.unreadable),
            "normalized_blocks": self.normalized_blocks,
            "deferred": sum(self.deferred.values()),
        }

    def summary(self) -> str:
        """Return a multi-line human summary, conflicts listed explicitly."""
        lines = [", ".join(f"{key}={value}" for key, value in self.counts().items())]
        for label, ids in (
            ("needs manual review (upstream changed under a local edit)", self.flagged),
            ("stale (upstream file gone; kept)", self.stale),
            ("unreadable (not valid UTF-8; skipped)", self.unreadable),
        ):
            if ids:
                lines.append(f"\n{len(ids)} {label}:")
                lines.extend(f"  {entry_id}" for entry_id in sorted(ids))
        if self.deferred:
            lines.append(
                f"\n{sum(self.deferred.values())} files deferred as out of "
                "web scope; see TODO.md"
            )
        return "\n".join(lines)


def _read_text(path: Path) -> str | None:
    """Read a source file as UTF-8.

    Returns:
        The text, or None when the bytes are not valid UTF-8. Returning
        None is reported by the caller, never swallowed.
    """
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        logger.warning("skipping non-UTF-8 source file: %s", path)
        return None


def _title_fallback(rel: str) -> str:
    """Derive a title from a path when the document has no H1."""
    path = Path(rel)
    stem = path.stem
    if stem.lower() in {"readme", "index"} and path.parent.name:
        stem = path.parent.name
    return sources.humanize(stem) or stem


def _category_for(source: Source, rel: str) -> str:
    """Return the category for one file, honoring per-source overrides."""
    if source is sources.NOTES_LIBRARY:
        top = Path(rel).parts[0]
        return sources.NOTES_LIBRARY_CATEGORY.get(top, source.default_category)
    if source is sources.HTB_SCRIPTS:
        # A markdown cheat sheet is a command reference; an executable is
        # tooling. The brief puts "your own notes" under Commands, and
        # per-tool/script material under Tools.
        if Path(rel).suffix.lower() in sources.DOC_SUFFIXES:
            return "Commands"
        return "Tools"
    return source.default_category


def _markdown_entry(
    source: Source, rel: str, raw: str, upstream: str
) -> tuple[Entry, int]:
    """Build an entry from an upstream markdown/text page.

    Args:
        source: Owning source.
        rel: ``content_root``-relative POSIX path.
        raw: Raw upstream text.
        upstream: Precomputed hash of ``raw``.

    Returns:
        ``(entry, shell_blocks_normalized)``.
    """
    meta, text = markdown_clean.split_frontmatter(raw)
    # Authored pages ship their own images under app/static/, so unlike
    # upstream pages their references resolve and are kept.
    cleaned = markdown_clean.clean(
        text, mdbook=source.mdbook, strip_images=source is not sources.AUTHORED
    )
    body, changed = zshnorm.normalize_markdown(cleaned)
    title = (
        str(meta.get("title") or "")
        or markdown_clean.extract_title(body)
        or _title_fallback(rel)
    )
    # Declared frontmatter wins over inference: an authored page states
    # what it is, and guessing would silently override the author.
    vuln_class = meta.get("vuln_class") or sources.vuln_class_for(source, rel)
    tool = meta.get("tool") or sources.detect_tool(rel, title, body)
    extra_tags = [str(tag) for tag in (meta.get("tags") or [])]
    entry = Entry(
        id=f"{source.key}/{rel}",
        title=title,
        category=str(meta.get("category") or _category_for(source, rel)),
        source_repo=source.repo,
        source_path=rel,
        source_license=source.license,
        body_md=body,
        tool=tool,
        vuln_class=vuln_class,
        tags=sources.tags_for(source, vuln_class, tool, extra_tags),
        source_url=source.source_url(rel),
        canonical=bool(meta.get("canonical")),
        upstream_hash=upstream,
    )
    return entry.with_ingest_hash(), changed


def _code_entry(source: Source, rel: str, raw: str, upstream: str) -> tuple[Entry, int]:
    """Build an entry from a locally authored code artifact.

    The artifact's own folder becomes the entry's tool tag, so the
    carried-over scripts stay filterable the way they were organized. Any
    tool the script actually mentions is added to ``tags`` instead of
    displacing that.

    Args:
        source: Owning source.
        rel: ``content_root``-relative POSIX path.
        raw: Raw artifact YAML.
        upstream: Precomputed hash of ``raw``.

    Returns:
        ``(entry, shell_blocks_normalized)``.

    Raises:
        IngestError: If the artifact YAML is not a mapping.
    """
    data: Any = yaml.safe_load(raw)
    if not isinstance(data, dict):
        raise IngestError(f"{rel}: expected a YAML mapping")
    title = str(data.get("title") or Path(rel).stem)
    language = str(data.get("language") or "text")
    # The top-level directory under content/code, not the artifact's own
    # ``category`` field: the directory names are consistently cased
    # ("LLM-Attacks", "Cloud"), while the stored field is not.
    parts = Path(rel).parts
    folder = parts[0] if len(parts) > 1 else str(data.get("category") or "Scripts")
    code = str(data.get("body") or "").rstrip()
    body, changed = zshnorm.normalize_markdown(
        f"# {title}\n\n```{language}\n{code}\n```"
    )
    detected = sources.detect_tool(rel, title, body)
    entry = Entry(
        id=f"{source.key}/{rel}",
        title=title,
        category=source.default_category,
        source_repo=source.repo,
        source_path=str(data.get("relpath") or rel),
        source_license=source.license,
        body_md=body,
        tool=folder,
        vuln_class=None,
        tags=sources.tags_for(source, None, folder, [language, detected or ""]),
        source_url="",
        upstream_hash=upstream,
    )
    return entry.with_ingest_hash(), changed


def _script_entry(
    source: Source, rel: str, raw: str, upstream: str
) -> tuple[Entry, int]:
    """Build an entry from a raw script or data file.

    The file is wrapped in a fenced block so the normal markdown pipeline
    highlights it, then run through the zsh pass like any other shell
    block. Its top-level directory becomes the classification, and the
    tool tag is left to detection rather than forced to the folder name —
    "Utils" and "Shells" are contexts, not tools.

    Args:
        source: Owning source.
        rel: ``content_root``-relative POSIX path.
        raw: Raw file contents.
        upstream: Precomputed hash of ``raw``.

    Returns:
        ``(entry, shell_blocks_normalized)``.
    """
    path = Path(rel)
    title = path.name
    language = sources.language_for(rel, raw)
    vuln_class = sources.vuln_class_for(source, rel)
    body, changed = zshnorm.normalize_markdown(
        f"# {title}\n\n```{language}\n{raw.rstrip()}\n```"
    )
    tool = sources.detect_tool(rel, title, body)
    entry = Entry(
        id=f"{source.key}/{rel}",
        title=title,
        category=_category_for(source, rel),
        source_repo=source.repo,
        source_path=rel,
        source_license=source.license,
        body_md=body,
        tool=tool,
        vuln_class=vuln_class,
        tags=sources.tags_for(source, vuln_class, tool, [language]),
        source_url=source.source_url(rel),
        upstream_hash=upstream,
    )
    return entry.with_ingest_hash(), changed


def _build(source: Source, rel: str, raw: str, upstream: str) -> tuple[Entry, int]:
    """Dispatch to the builder for this source's file shape."""
    if source is sources.NOTES_CODE:
        return _code_entry(source, rel, raw, upstream)
    if Path(rel).suffix.lower() not in sources.DOC_SUFFIXES:
        return _script_entry(source, rel, raw, upstream)
    return _markdown_entry(source, rel, raw, upstream)


def _flag_conflict(
    content_path: Path, stored: Entry, upstream: str, report: SyncReport
) -> None:
    """Record that upstream moved under a local edit, without overwriting.

    Re-flagging for an upstream hash already pending is a no-op, so
    repeated syncs neither rewrite the file nor grow the report.
    """
    report.flagged.append(stored.id)
    if stored.flagged_for_review and stored.pending_upstream_hash == upstream:
        return
    stored.flagged_for_review = True
    stored.pending_upstream_hash = upstream
    store.write_entry(content_path, stored)
    logger.warning(
        "flagged for review (upstream changed, local edit present): %s", stored.id
    )


def _sync_file(
    source: Source,
    path: Path,
    content_path: Path,
    existing: dict[str, Entry],
    report: SyncReport,
) -> str | None:
    """Bring one upstream file into the snapshot.

    Returns:
        The entry id this file owns, or None when the file was skipped.
    """
    rel = path.relative_to(source.content_root).as_posix()
    if not webscope.in_scope(source, rel):
        report.deferred[todo.key(source, webscope.deferred_area(source, rel))] += 1
        return None
    entry_id = f"{source.key}/{rel}"
    raw = _read_text(path)
    if raw is None:
        report.unreadable.append(entry_id)
        return None
    upstream = content_hash(raw)
    stored = existing.get(entry_id)
    if stored is not None and stored.upstream_hash == upstream:
        report.unchanged += 1
        return entry_id
    if stored is not None and stored.hand_edited():
        _flag_conflict(content_path, stored, upstream, report)
        return entry_id
    entry, changed = _build(source, rel, raw, upstream)
    report.normalized_blocks += changed
    store.write_entry(content_path, entry)
    if stored is None:
        report.created.append(entry_id)
    else:
        report.updated.append(entry_id)
    return entry_id


def sync(content_path: Path | None = None) -> SyncReport:
    """Synchronize ``content/`` with the source repositories.

    Safe to run repeatedly: with nothing changed upstream it writes no
    files and produces no duplicate entries.

    Args:
        content_path: Snapshot root. Defaults to
            :data:`app.config.CONTENT_PATH`.

    Returns:
        A report naming every created, updated, flagged, and stale entry.
    """
    root = content_path or CONTENT_PATH
    existing = store.load_index(root)
    report = SyncReport()
    seen: set[str] = set()
    for source in sources.ALL_SOURCES:
        if not source.content_root.is_dir():
            logger.warning(
                "source not on disk, skipping: %s (%s)",
                source.repo,
                source.content_root,
            )
            continue
        for path in sources.iter_files(source):
            entry_id = _sync_file(source, path, root, existing, report)
            if entry_id:
                seen.add(entry_id)
    report.stale.extend(sorted(set(existing) - seen))
    return report


def main() -> None:
    """CLI: ingest or re-sync the content snapshot, and refresh TODO.md."""
    parser = argparse.ArgumentParser(
        description="Ingest the source repositories into content/."
    )
    parser.add_argument(
        "--content",
        type=Path,
        default=None,
        help="Snapshot root (default: CONTENT_PATH, else ./content).",
    )
    parser.add_argument(
        "--no-todo",
        action="store_true",
        help="Skip rewriting TODO.md with the deferred-content inventory.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = sync(args.content)
    print(report.summary())
    if not args.no_todo:
        path = todo.write(report.deferred, Path(__file__).resolve().parent.parent)
        print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
