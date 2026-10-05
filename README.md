# Opcode

A minimalist, fast, searchable reference for web-application payloads,
commands, and tool cheat sheets. Local-only, fully containerized, no
outbound requests.

Opcode has exactly two surfaces: **search** and **browse**. No modules, no
drills, no gamification, no chat — content and a search bar.

Content is ingested from public security references into a git-tracked
`content/` snapshot, then seeded into SQLite at boot. The running app reads
SQLite only.

## Scope of this build

This pass covers **web-application** material only: web vulnerability
classes, web recon/exploitation commands, and web-focused tooling.

Everything else in the source repositories — Active Directory, network
services, binary exploitation, mobile, cloud, forensics, crypto — was
walked, classified, and deliberately deferred. It is inventoried in
[`TODO.md`](TODO.md) with a file count per area, regenerated on every
ingest. Nothing is silently dropped.

To widen scope, move an area's name into the matching allowlist in
`ingestion/webscope.py` and re-run `python ingest.py`. Taxonomy, zsh
normalization, attribution, and re-sync all apply to whatever is in scope.

## Quickstart

The source repositories are read at ingest time only. By default Opcode
looks for them as siblings of this repo:

```
<parent>/PayloadsAllTheThings
<parent>/hacktricks
<parent>/HTB-Scripts
<parent>/InterviewPrep
```

Override with `PAYLOADS_SRC`, `HACKTRICKS_SRC`, `HTB_SCRIPTS_SRC`,
`INTERVIEWPREP_SRC`, or point `HACKING_ROOT` at the directory holding
them. A source that is not present on disk is skipped with a warning.

**HTB-Scripts** is ingested whole — every file under `Cloud`, `Exploits`,
`Scanning`, `Shells`, `Utils`, and `Web` is web-app material, so no scope
filter and no `TODO.md` deferral apply to it. Markdown cheat sheets land
in **Commands**; scripts land in **Tools**. It supersedes the Interview
Prep notes trees, which hold re-wrapped copies of the same repository —
ingesting both put identical bodies in the corpus twice, so those trees
now contribute nothing and are listed in `TODO.md` instead.

```bash
make venv          # create .venv, install dev dependencies
make ingest        # build content/ from the sources, write TODO.md
make up            # docker compose up --build -d
```

Then open <http://localhost:8775>.

Without Docker:

```bash
make ingest
DATA_PATH=./data make seed
DATA_PATH=./data make run
```

## Writing your own content

Pages written for Opcode live in **`authored/`** — ingestion *input*,
deliberately **not** inside `content/`, which is generated output that
`ingest.py` rebuilds from scratch. Anything authored inside `content/`
would be destroyed by a rebuild and reported as stale in the meantime.

The containing directory sets the default category (`authored/Tools/…`),
and a YAML frontmatter block declares the rest. Authored pages have no
upstream path to infer metadata from, so they state it explicitly:

```markdown
---
title: ffuf
category: Tools
tool: ffuf
vuln_class: Content Discovery
canonical: true
tags: [fuzzing, content-discovery, recon]
---

# ffuf

Fast web fuzzer...
```

`canonical: true` marks a page as *the* reference for its tool. Several
entries can legitimately share a tool tag — for nmap there is also a
wrapper script — and the canonical one leads both search results and the
tool filter, with a **Reference** badge. It is a tiebreaker, not an
override: a title match still outranks it.

Frontmatter wins over inference. Everything else is identical to an
ingested page: the same cleaning, the same zsh normalization, the same
search indexing, and per-entry attribution — authored pages are credited
to `Opcode (authored)` under the project's own GPLv3, with no upstream
link.

**Tag your shell fences.** A fence with no language is skipped by *both*
the zsh normalization pass and syntax highlighting, so write ` ```bash `
rather than a bare ` ``` `.

Then:

```bash
make ingest        # fold authored/ into content/
make rebuild       # bake content/ into the image and restart
```

## How content flows

```
source repos ─┐
              ├─ingest.py──▶ content/entries/**.yaml ──seed──▶ SQLite ──▶ web app
authored/ ────┘             (generated, git-tracked)      (app-data volume)
 (hand-written)
```

1. **`python ingest.py`** walks the sources, filters to web scope, cleans
   upstream markup, normalizes shell blocks for zsh, classifies each page,
   attaches attribution, and writes one YAML entry per page. It also
   rewrites `TODO.md`.
2. **Seeding** happens automatically on every boot. It is an idempotent
   upsert by stable id, so there is no separate refresh step to forget.
3. **The app** reads SQLite. It never opens `content/` or a source repo.

Only `app/` and `content/` ship in the image. The ingestion package and the
upstream repos stay on the host.

### Editing content

`content/` is COPYed into the image, not bind-mounted, so an edit becomes
visible after a rebuild:

```bash
make rebuild       # docker compose up --build -d
```

The rebuild does not touch the `app-data` volume. Boot reseeds, and because
the seed is an unconditional upsert, the edit lands with no extra command.

## Re-sync

Manual only. Nothing pulls upstream on a schedule.

```bash
python resync.py              # update content/ and SQLite
python resync.py --no-seed    # update content/ only
```

Re-sync is idempotent: with nothing changed upstream it writes no files and
no rows, and it does not re-run normalization over unchanged content.

**Conflicts are never resolved silently.** Each entry records the hash of
the upstream file it came from and the hash of the body ingest produced. If
upstream changed *and* the stored body no longer matches what ingest wrote
(someone edited it by hand), the entry is **flagged for manual review** and
left exactly as it is. Flagged entries are listed at the end of the run, on
the entry page, and on `/about`.

To resolve one:

- **Keep the local version** — edit `content/entries/<id>.yaml`, set
  `flagged_for_review: false`, and clear `ingest_hash` to keep protecting it.
- **Take upstream** — delete the entry file; the next sync recreates it.

Upstream files that disappear are reported as *stale* and kept, never
deleted.

## Search

Substring matching over title, tool, classification, tags, and body, with
optional category and tool filters that combine as AND.

Substring rather than FTS5 is deliberate: payload text is dense with
punctuation (`'; DROP`, `${jndi:ldap://}`, `{{7*7}}`) that an FTS5 `MATCH`
query treats as operators. `%` and `_` are escaped so they behave as
literals, since in this corpus they are search terms, not wildcards.

Press `/` anywhere to focus the search box.

## License

Opcode's own code is **GPLv3** (GNU General Public License, version 3 or
later). The full text is in [`LICENSE`](LICENSE); copyright and
third-party notices are in [`NOTICE`](NOTICE).

```
SPDX-License-Identifier: GPL-3.0-or-later
```

### GPLv3 is copyleft — what that means here

Copyleft is a reciprocity condition, not just an attribution notice. If
this repository is ever made public, or Opcode is distributed in any form:

- **Derivative works must also be GPLv3.** Anyone who modifies Opcode and
  distributes it must release their modified version under GPLv3 too.
- **Source must be offered.** Conveying Opcode — including as a container
  image or a hosted appliance — obliges you to make the corresponding
  source available to recipients.
- **Modifications must be marked** as changed, so problems are not
  attributed to earlier authors.
- **It cannot be relicensed as proprietary**, and you may not add further
  restrictions on top of the GPL.
- GPLv3 permits commercial use. Note the content caveat below, which is a
  separate license and does not.

The `-or-later` in the SPDX tag follows the FSF's recommended boilerplate
("either version 3 ... or (at your option) any later version"). For
strictly version 3, change the tag to `GPL-3.0-only` in the source
headers and in `NOTICE` section 1.

### Bundled content is licensed separately

Everything under `content/` is ingested third-party reference material. It
is data, not part of the program, and keeps its original license. Every
entry carries its source repository, original path, license, and a link
upstream — on the entry page itself, not buried in a credits page.

- **PayloadsAllTheThings** — MIT, © Swissky and contributors.
- **HackTricks** — CC BY-NC 4.0, © Carlos Polop. Attribution required and
  **commercial use is not permitted**.
- **Local notes** — the author's own content, GPLv3 with the code.

Ingested content is **modified** from upstream (mdBook directives
flattened, images removed, shell blocks normalized for zsh, pages
recategorized). CC BY-NC 4.0 requires that modifications be indicated, so
they are listed in `NOTICE` section 3 and noted on every entry page. No
payload or command text is rewritten for meaning.

**The GPL and the bundled content pull in different directions.** GPLv3
grants the freedom to use and sell the software commercially; the bundled
HackTricks material forbids commercial use. These coexist because
`content/` is a separate work shipped in the same tree — an *aggregate*
under GPLv3 §5 — so the GPL does not extend to it and its terms do not
restrict the code. In practice: commercial use has full GPLv3 rights to
Opcode's code, but must drop `content/` and re-ingest from sources whose
terms permit that use. The ingestion pipeline is part of the GPL'd
program, so this is fully supported. See `NOTICE` section 4.

## Development

```bash
make test     # pytest
make lint     # flake8 + mypy + bandit
make fmt      # isort + black
make audit    # pip-audit on pinned runtime deps
pre-commit install
```

See [`AGENTS.md`](AGENTS.md) for architecture, data contracts, and the
footguns worth knowing before changing the pipeline.
