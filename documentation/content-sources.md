# How Opcode gets its content

Short answer to the question most people ask first: **yes — by default
Opcode reads the source repositories as *siblings* of the Opcode repo,
checked out in the same parent directory.** Nothing is downloaded by the
app, and nothing is read from those repos while the app is running.

This document explains where Opcode looks, what it reads, when it reads
it, and how to point it somewhere else.

---

## 1. The one thing to understand

Content moves in one direction, and it crosses from "your machine" to
"the app" exactly once:

```
   HOST — only when you run it              CONTAINER — at runtime
   ───────────────────────────────          ──────────────────────────

   ../PayloadsAllTheThings   ┐
   ../hacktricks             │
   ../HTB-Scripts            ├─▶ ingest.py ─▶ content/entries/*.yaml
   ../interviewprep          │                │   git-tracked
   authored/                 ┘                │
                                              │   COPY, at image build
                                              ▼
                                            SQLite (a cache) ─▶ Flask routes
```

- `ingest.py` runs **on your host**, by hand, and writes a snapshot of
  YAML files into `content/`.
- `content/` is **committed to git**. It is the only content the app ever
  sees.
- The Docker image `COPY`s `content/` in. The container has no access to
  the source repos and never opens one.

Consequences worth internalising:

- **Cloning a source repo changes nothing until you run `ingest.py`.**
- **Editing a source repo changes nothing until you re-run it.**
- You can run Opcode on a machine that has none of the source repos at
  all, because `content/` is already in the repository.
- Routes never touch `content/` either — they read SQLite, which is
  re-seeded from `content/` on every boot.

---

## 2. Where Opcode looks for the repos

Resolution happens in `app/config.py`, in this order:

1. **The per-source environment variable**, if set — e.g. `PAYLOADS_SRC`.
   An absolute path to that one repository.
2. Otherwise **`HACKING_ROOT` + the repo's default directory name**.
3. `HACKING_ROOT` itself defaults to **the Opcode repo's parent
   directory**.

So with no configuration at all, Opcode expects this:

```
Hacking/                        <- HACKING_ROOT (Opcode's parent)
├── Opcode/                     <- you are here
├── PayloadsAllTheThings/
├── hacktricks/
├── HTB-Scripts/
└── interviewprep/
```

Each default name is **exactly what a plain `git clone` of that
repository produces**, which is why the sibling layout needs no
configuration.

| Source | Default location | Override with |
|---|---|---|
| PayloadsAllTheThings | `../PayloadsAllTheThings` | `PAYLOADS_SRC` |
| HackTricks | `../hacktricks` | `HACKTRICKS_SRC` |
| HTB-Scripts | `../HTB-Scripts` | `HTB_SCRIPTS_SRC` |
| interviewprep | `../interviewprep` | `INTERVIEWPREP_SRC` |
| Opcode's own pages | `authored/` *(inside this repo)* | `AUTHORED_PATH` |

### Names are case-sensitive

On Linux these are matched **exactly**. `hacktricks` is lowercase
upstream; `interviewprep` is lowercase upstream. A directory named
`InterviewPrep` or `HackTricks` will **not** be found by the defaults.
The source is then skipped — with a warning naming the path it looked
for, so the miss is visible in the ingest output rather than silent.

`scripts/setup.sh` works around this for you: it searches
case-insensitively, and when it finds a differently-capitalised checkout
it passes the real path through as `INTERVIEWPREP_SRC=...` rather than
cloning a second copy beside it. If you run `ingest.py` directly, you
have to set the variable yourself.

---

## 3. What each source contributes

Counts are from the snapshot currently committed to this repo
(440 entries total).

| Source | Id prefix | Category | Entries | License |
|---|---|---|---|---|
| PayloadsAllTheThings | `patt` | Payloads | 129 | MIT |
| HackTricks | `hacktricks` | Commands | 260 | CC BY-NC 4.0 |
| HTB-Scripts | `htb` | Tools | 46 | GPL-3.0-or-later |
| Opcode authored | `opcode` | Tools | 5 | GPL-3.0-or-later |
| interviewprep | `notes`, `notes-docs` | Tools | **0** | Local notes |

**interviewprep contributes zero entries on purpose.** Its
`content/code` and `content/library/HTB-Scripts` directories are *copies*
of the HTB-Scripts repository, and ingesting both produced two
byte-identical pages under different ids — a real defect in a search
tool. Its allowlists are therefore empty. The source stays registered so
its unique material is still inventoried in `TODO.md` and can be admitted
deliberately later. Cloning it is optional and changes nothing today.

### What is read inside each repo

Ingestion does not take whole trees blindly. Each source
(`ingestion/sources.py`) declares:

- a **content root** — the subdirectory that actually holds pages.
  HackTricks is `hacktricks/src`, not the repo root; interviewprep is
  `content/code` and `content/library`; the other two are the repo root.
- **skipped directories** — `Images`, `.github`, `banners`, `files`,
  `.git`, and so on. Binary attachments and CI config are not reference
  material.
- **skipped files** — `README.md`, `CONTRIBUTING.md`, `SUMMARY.md`,
  contribution boilerplate.
- **allowlisted top-level directories**, where one applies. HTB-Scripts
  admits six: `Cloud`, `Exploits`, `Scanning`, `Shells`, `Utils`, `Web`.
- **file suffixes** — `.md`/`.txt` for prose sources. HTB-Scripts sets
  *no* suffix filter, because the tree contains an executable shell
  script with no extension and a `.pth` file that is really Python; the
  language is decided from the extension and then the shebang. A file
  that is not valid UTF-8 is **reported**, never dropped silently.

On top of that there is a **web-only scope filter** (`ingestion/webscope.py`)
holding *allowlists*. Opcode is a web-application reference, so a
PayloadsAllTheThings directory or a HackTricks chapter that is not
web-relevant is **deferred**, not ingested — and every deferred file is
counted and written to `TODO.md` on each run. Because they are
allowlists, a new upstream directory is deferred and reported by default
rather than quietly entering the corpus. HTB-Scripts and the authored
pages bypass this filter entirely and are ingested whole.

### `authored/` is a source too

`authored/` is Opcode's own hand-written content. It sits **inside** this
repo but is ingestion *input*, walked like any other source, and it must
never be moved into `content/` — that directory is generated output and
gets deleted and rebuilt. Authored pages carry YAML frontmatter
(`title`, `category`, `tool`, `vuln_class`, `tags`, `canonical`) and that
frontmatter wins over inference, since there is no upstream path to
derive metadata from.

---

## 4. What a snapshot entry looks like

One YAML file per page, under `content/entries/<id>.yaml`. The id is
`{source key}/{path relative to the source content root}`, and `.yaml` is
**appended** to the full filename rather than replacing the suffix — so
`foo.md` and `foo.txt` siblings cannot collide.

```yaml
id: patt/Insecure Direct Object References/README.md
title: Insecure Direct Object References
category: Payloads
tool: null
vuln_class: Insecure Direct Object References
tags: [patt, insecure-direct-object-references]
source_repo: PayloadsAllTheThings
source_path: Insecure Direct Object References/README.md
source_url: https://github.com/swisskyrepo/PayloadsAllTheThings/blob/master/...
source_license: MIT
upstream_hash: b30662eb9a7a...     # hash of the raw upstream file
ingest_hash:   352dac7cc49b...     # hash of the body ingest produced
canonical: false
flagged_for_review: false
pending_upstream_hash: ''
body_md: |-
  # Insecure Direct Object References
  ...
```

The two hashes are what make re-syncing safe — see §7.

Note `source_url` and `source_license`: upstream attribution travels with
every entry and is displayed on the page, because both upstream licenses
require it. Ingestion also flattens markup, strips images and normalizes
shell blocks, which CC BY-NC 4.0 §3(a) requires be stated — so every
entry page and `/about` say the content was modified.

---

## 5. Running an ingest

The easy path, which does everything including cloning:

```bash
./scripts/setup.sh
```

It is safe to re-run. It **never** pulls, overwrites or deletes an
existing clone, and skips any step already done. `--skip-clone` uses only
what is on disk; `--no-docker` stops after generating `content/`.

By hand:

```bash
make venv      # one-time: create .venv, install dependencies
make ingest    # read the source repos, write content/
make rebuild   # rebuild the image and restart (content/ is COPYed, not mounted)
```

To point at repos that live elsewhere, set the variables **in your shell,
before `make ingest`**:

```bash
# just this one command
PAYLOADS_SRC=/opt/sec/PayloadsAllTheThings make ingest

# or for the rest of the session
export HACKTRICKS_SRC=/opt/sec/hacktricks
make ingest

# or, if they all live in one directory, set the parent once
HACKING_ROOT=/opt/sec make ingest
```

> **These variables are read by `ingest.py` on your host — not by Docker.**
> Putting them in the `Dockerfile`, in `docker-compose.yml`, or in a
> `.env` file has **no effect**. Compose reads `.env` only for its own
> `${PORT}` substitution. The container is self-contained by design.

---

## 6. A missing source is not an error

If a source's content root is not a directory, ingestion logs

```
WARNING source not on disk, skipping: HackTricks (/home/you/hacktricks/src)
```

and carries on. Opcode builds fine from any subset — the two public repos
give you the bulk of the corpus, and `authored/` always works because it
ships inside this repo.

The one hard failure is at the *other* end: if `content/` is missing or
empty, `app/seed.py` raises `SeedError` on boot rather than serving an
empty search page, because an app with no content must not look healthy.

---

## 7. Updating from upstream

Nothing pulls on a schedule. You update when you choose:

```bash
cd ../hacktricks && git pull
cd ../Opcode && make resync      # re-sync content/, then reseed SQLite
make rebuild                      # if you run it in Docker
```

`make resync` is idempotent and protects local edits. Four guarantees,
each covered by a test in `tests/test_pipeline.py`:

1. **Idempotent.** If a file's upstream hash is unchanged it is skipped
   *before* any cleaning or normalization. A no-op sync rewrites nothing.
2. **Never overwrites a human edit.** If upstream moved *and* the stored
   body no longer matches `ingest_hash`, the entry is **flagged for
   review and left untouched**; `pending_upstream_hash` records the
   incoming version so the flag does not re-fire. An entry with an empty
   `ingest_hash` is treated as hand-edited and protected.
3. **Never deletes.** A vanished upstream file is reported stale and
   kept.
4. **Upsert by stable id**, so a re-run cannot duplicate entries.

Flagged entries are listed at the end of the run and on `/about`. Resolve
one by editing its file under `content/entries/` and clearing
`flagged_for_review`, or delete the file to take upstream's version next
sync.

---

## 8. Checking what happened

```bash
# how many entries, and from where
find content/entries -name '*.yaml' | wc -l
for k in patt hacktricks htb opcode notes notes-docs; do
  printf '%-12s %s\n' "$k" "$(find content/entries/$k -name '*.yaml' 2>/dev/null | wc -l)"
done

# what ingestion deliberately left out, and why
head -40 TODO.md

# what the running app actually has
curl -s localhost:8775/health
```

`TODO.md` is **generated** by every ingest. Do not hand-edit it.

---

## 9. Summary

- Source repos are expected as **siblings of the Opcode repo**; override
  with `PAYLOADS_SRC`, `HACKTRICKS_SRC`, `HTB_SCRIPTS_SRC`,
  `INTERVIEWPREP_SRC`, or move the lot with `HACKING_ROOT`.
- They are read **only by `ingest.py` / `resync.py`, on your host, when
  you ask**. The `app` package never imports `ingestion` and never opens
  a source repo.
- The committed `content/` snapshot is the app's only content. SQLite is
  a disposable cache of it, re-seeded on every boot.
- A missing source is skipped with a warning; an empty `content/` is a
  hard error.
- Scope is governed by **allowlists**, so new upstream material is
  deferred and inventoried in `TODO.md` rather than absorbed silently.

Related reading: `README.md` for setup, `AGENTS.md` for the architectural
contracts behind these decisions, `NOTICE` for licensing and attribution.
