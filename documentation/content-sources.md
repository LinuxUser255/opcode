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

   ../PayloadsAllTheThings        ┐
   ../hacktricks                  │
   ../HTB-Scripts                 ├─▶ ingest.py ─▶ content/entries/*.yaml
   ../Web-Security-Academy-Series │   resync.py    │   git-tracked
   authored/                      ┘                │
         ▲                                         │   COPY, at image build
         │ git pull (resync.py only)               ▼
   GitHub / GitLab                               SQLite (a cache) ─▶ Flask routes
```

- `ingest.py` runs **on your host**, by hand, and writes a snapshot of
  YAML files into `content/`. `resync.py` does the same after first
  pulling the clones forward (§7).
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
└── HTB-Scripts/
```

Each default name is **exactly what a plain `git clone` of that
repository produces**, which is why the sibling layout needs no
configuration.

| Source | Default location | Override with |
|---|---|---|
| PayloadsAllTheThings | `../PayloadsAllTheThings` | `PAYLOADS_SRC` |
| HackTricks | `../hacktricks` | `HACKTRICKS_SRC` |
| HTB-Scripts | `../HTB-Scripts` | `HTB_SCRIPTS_SRC` |
| Web-Security-Academy-Series | `../Web-Security-Academy-Series` | `WSA_SRC` |
| Opcode's own pages | `authored/` *(inside this repo)* | `AUTHORED_PATH` |

### Names are case-sensitive

On Linux these are matched **exactly**. `hacktricks` is lowercase
upstream, so a directory named `HackTricks` will **not** be found by the
defaults. The source is then skipped — with a warning naming the path it
looked for, so the miss is visible in the ingest output rather than
silent.

`scripts/setup.sh` works around this for you: it searches
case-insensitively, and when it finds a differently-capitalised checkout
it passes the real path through as `HACKTRICKS_SRC=...` rather than
cloning a second copy beside it. If you run `ingest.py` directly, you
have to set the variable yourself.

---

## 3. What each source contributes

Counts are from the snapshot committed to this repo on 2026-10-14
(800 entries total). They move whenever upstream is re-synced.

| Source | Id prefix | Category | Entries | License | Hosted on |
|---|---|---|---|---|---|
| PayloadsAllTheThings | `patt` | Payloads | 129 | MIT | GitHub |
| HackTricks | `hacktricks` | Commands | 262 | CC BY-NC 4.0 | GitHub |
| HTB-Scripts | `htb` | Tools and Commands | 72 | GPL-3.0-or-later | **GitLab** |
| Web-Security-Academy-Series | `wsa` | Payloads | 331 | GPL-3.0-or-later | **GitLab** |
| Opcode authored | `opcode` | Tools | 6 | GPL-3.0-or-later | this repo |

Only the first two are public. Without the two personal repositories you
get 397 entries; `authored/` always works, because it ships inside this
repo.

The two personal repositories are **developed on GitLab**. Their GitHub
repositories are mirrors, and the pull step in §7 refuses to update a
clone whose `origin` is a mirror rather than the registered repository.
Clone them from GitLab (SSH or HTTPS, either is accepted).

**No two entries may share a body.** A tree that duplicates another
source's material would put byte-identical pages in the corpus under
different ids, which is a real defect in a search tool — so it is not
ingested, and `tests/test_webscope.py::test_no_two_entries_share_a_body`
fails the build if it ever happens again. Check this before registering a
new source that overlaps an existing one.

### What is read inside each repo

Ingestion does not take whole trees blindly. Each source
(`ingestion/sources.py`) declares:

- a **content root** — the subdirectory that actually holds pages.
  HackTricks is `hacktricks/src`, not the repo root; the others are the
  repo root.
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

That makes it a first-build tool. Once the clones exist, bringing new
upstream commits in is the job of `resync.py` — see §7. The clone URLs in
the script are a copy of each source's `clone_url` in
`ingestion/sources.py` (bash cannot import it);
`tests/test_upstream.py` fails if the two lists drift.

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

Nothing pulls on a schedule, and the running app never pulls at all. You
update when you choose, on your host, with one command:

```bash
make resync        # = .venv/bin/python resync.py
make rebuild       # then, if you run Opcode in Docker
```

`resync.py` is **the** script responsible for bringing upstream changes
into Opcode. It does four things, in this order, and prints a report for
each. The rest of this section walks through them.

| Step | Module | What it touches |
|---|---|---|
| 7.1 Pull | `ingestion/upstream.py` | the clones under `HACKING_ROOT` |
| 7.2 Sync | `ingestion/pipeline.py` | `content/entries/**.yaml` |
| 7.3 Inventory | `ingestion/todo.py` | `TODO.md` |
| 7.4 Seed | `app/seed.py` | SQLite |

Variants:

```bash
python resync.py --no-seed    # 7.1–7.3 only
python resync.py --no-pull    # 7.2–7.4 only: offline, or you pulled by hand
make pull                     # 7.1 only (python -m ingestion.upstream)
```

### 7.1 Pull the clones

For every registered source, the clone on disk is brought up to date on
its **current branch**, from its **`origin`**, by **fast-forward only**.
Per clone it is exactly this, with safety checks around it:

```bash
git -C ../hacktricks fetch origin
git -C ../hacktricks merge --ff-only @{u}
```

Where each one is pulled from:

| Source | Clone on disk | `origin` must be |
|---|---|---|
| PayloadsAllTheThings | `../PayloadsAllTheThings` | `https://github.com/swisskyrepo/PayloadsAllTheThings.git` |
| HackTricks | `../hacktricks` | `https://github.com/HackTricks-wiki/hacktricks.git` |
| HTB-Scripts | `../HTB-Scripts` | `https://gitlab.com/LinuxUser255/HTB-Scripts.git` |
| Web-Security-Academy-Series | `../Web-Security-Academy-Series` | `https://gitlab.com/LinuxUser255/Web-Security-Academy-Series.git` |
| Opcode authored | `authored/` | never pulled — it lives in this repo |

The registered URL is `Source.clone_url` in `ingestion/sources.py`. The
check compares host and path only, so an SSH remote
(`git@gitlab.com:LinuxUser255/HTB-Scripts.git`) matches the HTTPS URL
above. A second remote named anything else (a `github` mirror remote,
say) is ignored; only `origin` is consulted.

**What the pull step will never do.** These rules mirror the re-sync
guarantees in 7.2, and each has a test in `tests/test_upstream.py`:

- **Never pull over local work.** A clone with uncommitted *or untracked*
  files is skipped. Untracked files matter because ingestion reads the
  clone directory exactly as it is: a stray file in a clone would enter
  `content/` as if it were upstream material. (That has happened — a
  test run once wrote fixture files into the real
  Web-Security-Academy-Series checkout, and three corrupted entries sat in
  the committed snapshot until the next re-sync. `tests/conftest.py` now
  refuses to write outside its sandbox.)
- **Never merge or rebase.** A branch that has diverged from its upstream
  is reported and left alone. Only a fast-forward is accepted.
- **Never pull from the wrong place.** A clone whose `origin` is not the
  registered repository is skipped, even though the pull would succeed.
  This is what keeps the two GitLab-hosted repositories from being
  updated from their GitHub mirrors.
- **Never hang on a password prompt.** Git is run with
  `GIT_TERMINAL_PROMPT=0`, so a private repository you cannot reach is a
  reported failure, not a stuck terminal.

**Reading the report.** One line per source:

```
pull: local=1, up-to-date=2, updated=2
  Opcode (authored): local — not a clone; nothing to pull
  PayloadsAllTheThings: up to date at 3ac2790
  HackTricks: updated f8ce187 -> c4db002 (606 commit(s) from origin/master)
  HTB-Scripts: updated 99f1a2b -> 007c8b8 (5 commit(s) from origin/main)
  Web-Security-Academy-Series: up to date at cad69c5
```

Every status, and what to do about it:

| Status | Meaning | What to do |
|---|---|---|
| `updated` | Fast-forwarded; the line shows old → new commit and the count. | Nothing. |
| `up-to-date` | Already at `origin`'s head. | Nothing. |
| `local` | `authored/`; there is nothing to pull. | Nothing. |
| `dirty` | Uncommitted or untracked files in the clone; the first few are listed. | Look: `git -C ../<repo> status`. Commit, stash, or discard them, then re-run. Do not ingest a dirty clone. |
| `diverged` | Local commits that are not on `origin`. | For your own repositories, push them. Otherwise move them to a branch and reset the tracking branch to `origin`. Re-run. |
| `wrong-remote` | `origin` is not the registered repository (the line shows both). | `git -C ../HTB-Scripts remote set-url origin https://gitlab.com/LinuxUser255/HTB-Scripts.git`, then re-run. |
| `not-a-checkout` | The directory exists but has no `.git`. | It is a copy, not a clone. Replace it with a clone, or point the source's env var at a real one. |
| `missing` | The directory does not exist. | Clone it (`./scripts/setup.sh` does), or set the env var (§2). |
| `failed` | Git itself failed: no network, no access, no upstream branch configured. The git message is printed. | Fix the cause and re-run. For a private repository you do not have access to, this is expected and harmless. |

A blocked clone does **not** stop the run. The other clones are still
pulled, and 7.2 still syncs every source from the checkout as it is on
disk — so an entry from a `dirty` or `failed` clone is simply not updated
that run. The process exits with status 1 at the end whenever a clone was
blocked, so `make resync` shows an error rather than a stale source
passing for a clean run.

### 7.2 Re-sync `content/`

`ingestion.pipeline.sync` walks every clone and rebuilds exactly the
entries whose upstream file changed. It is idempotent and protects local
edits. Four guarantees, each covered by a test in
`tests/test_pipeline.py`:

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

The report is one line of tallies followed by anything that needs you:

```
created=28, updated=60, unchanged=712, flagged=0, stale=0, unreadable=1, normalized_blocks=1, deferred=859

1 unreadable (not valid UTF-8; skipped):
  wsa/file-upload-vulnerabilities/lab-06/polygot.php
```

- **flagged** — upstream changed under a local edit. Listed here and on
  `/about`. Resolve one by editing its file under `content/entries/` and
  clearing `flagged_for_review` (set `ingest_hash` to empty to keep
  protecting it), or delete the file to take upstream's version next sync.
- **stale** — the upstream file is gone; the entry is kept. Delete the
  YAML file yourself if you agree it should go.
- **unreadable** — not valid UTF-8; skipped and named. The `polygot.php`
  above is a known one and is expected on every run.
- **deferred** — out of web scope; inventoried in `TODO.md` (§3).

### 7.3 Regenerate `TODO.md`

Rewritten on every run from what 7.2 deferred. It is generated; do not
edit it by hand. A re-sync that pulls new upstream chapters usually moves
its counts, which is normal and is part of the commit in 7.5.

### 7.4 Seed SQLite

`content/` is upserted into SQLite by stable id and rows whose entry no
longer exists are pruned. This is the same unconditional seed the app
runs on every boot, so in Docker it is redundant — the rebuild in 7.5
reseeds. On the host it needs a writable database directory. The app's
default, `/data`, is the container volume and does not exist on a host,
so `resync.py` checks `DATA_PATH` **before** pulling anything and stops
with the fix if the seed could not succeed:

```bash
make resync                       # the Makefile sets DATA_PATH=./data (git-ignored)
DATA_PATH=./data python resync.py # running the script directly
python resync.py --no-seed        # or skip the seed
```

If a run stops here, or any other message is unclear, see
[`resync-troubleshooting.md`](resync-troubleshooting.md).

### 7.5 Review, commit, rebuild

`content/` is git-tracked, so the result of a re-sync is an ordinary diff
to read before it is committed:

```bash
git status --short content/          # created (??) and updated (M) entries
git diff --stat content/ TODO.md
git diff content/entries/hacktricks/pentesting-web/some-page.md.yaml
make test
```

Then, on `dev` (never `main` — see `git-workflow.md`):

```bash
git add content/ TODO.md
git commit -m "content: re-sync from upstream (2026-10-14)"
make rebuild                         # bake the new content/ into the image
```

The rebuild does not touch the `app-data` volume; the app reseeds from
the new `content/` on boot.

### 7.6 Updating by hand

If you would rather drive git yourself — to inspect what is incoming
first, say — the pull step is just git, and `--no-pull` lets resync take
the clones as you left them:

```bash
git -C ../hacktricks fetch origin
git -C ../hacktricks log --oneline HEAD..@{u}      # what is coming
git -C ../hacktricks merge --ff-only @{u}
python resync.py --no-pull
```

---

## 8. Checking what happened

```bash
# how many entries, and from where
find content/entries -name '*.yaml' | wc -l
for k in patt hacktricks htb wsa opcode; do
  printf '%-12s %s\n' "$k" "$(find content/entries/$k -name '*.yaml' 2>/dev/null | wc -l)"
done

# how far each clone is behind its remote, without pulling
for d in ../PayloadsAllTheThings ../hacktricks ../HTB-Scripts ../Web-Security-Academy-Series; do
  git -C "$d" fetch --quiet origin
  printf '%-32s behind %s\n' "$d" "$(git -C "$d" rev-list --count HEAD..@{u})"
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
  with `PAYLOADS_SRC`, `HACKTRICKS_SRC`, `HTB_SCRIPTS_SRC`, `WSA_SRC`, or
  move the lot with `HACKING_ROOT`.
- They are read **only by `ingest.py` / `resync.py`, on your host, when
  you ask**. The `app` package never imports `ingestion` and never opens
  a source repo.
- **`resync.py` is the update path**: it pulls each clone forward
  (fast-forward only, never over local changes, only from the registered
  remote — GitLab for the two personal repositories), re-syncs
  `content/`, regenerates `TODO.md`, and reseeds. `setup.sh` never pulls.
- The committed `content/` snapshot is the app's only content. SQLite is
  a disposable cache of it, re-seeded on every boot.
- A missing source is skipped with a warning; an empty `content/` is a
  hard error.
- Scope is governed by **allowlists**, so new upstream material is
  deferred and inventoried in `TODO.md` rather than absorbed silently.

Related reading: `README.md` for setup, `AGENTS.md` for the architectural
contracts behind these decisions, `NOTICE` for licensing and attribution.
