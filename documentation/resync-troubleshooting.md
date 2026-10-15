# resync.py troubleshooting

What each message from `resync.py` means and what to do about it. The
process itself is described in [`content-sources.md`](content-sources.md)
§7; this page is only for when a run does not go cleanly. The control
menu's **Update** (`./scripts/opcode.sh`) runs `resync.py` under the hood,
so these are the same messages it reports.

Contents:

1. [`PermissionError: [Errno 13] Permission denied: '/data'`](#1-permission-denied-data)
2. [`error: cannot seed SQLite under DATA_PATH=...`](#2-error-cannot-seed-sqlite-under-data_path)
3. [A clone was not pulled](#3-a-clone-was-not-pulled)
4. [`unreadable (not valid UTF-8; skipped)`](#4-unreadable-not-valid-utf-8-skipped)
5. [`needs manual review`](#5-needs-manual-review)
6. [Exit status 1 after an otherwise normal run](#6-exit-status-1-after-an-otherwise-normal-run)

---

## 1. Permission denied: `/data`

### What it looked like

```
859 files deferred as out of web scope; see TODO.md
Traceback (most recent call last):
  File ".../Opcode/resync.py", line 103, in <module>
    main()
  File ".../Opcode/resync.py", line 96, in main
    init_db()
  File ".../Opcode/app/db.py", line 51, in connect
    DATA_PATH.mkdir(parents=True, exist_ok=True)
  ...
PermissionError: [Errno 13] Permission denied: '/data'

Process finished with exit code 1
```

The pull and the sync above the traceback had both finished. Only the
final step, seeding SQLite, failed.

### Why it happened

`resync.py` does four things: pull the clones, re-sync `content/`,
rewrite `TODO.md`, and seed SQLite. The last step writes the database
file into the directory named by the `DATA_PATH` environment variable.

`DATA_PATH` defaults to `/data`. That is the **container's** data volume,
the right default inside Docker, where `/data` exists and is writable.
On a host machine `/data` does not exist, creating it needs root, and
so the seed step dies.

Nothing was lost. The pull and sync had already written everything they
were going to write, and both are idempotent, so re-running costs
nothing.

### The fix that is now in place

Two things changed so this cannot happen the same way again:

- **`resync.py` checks before it starts.** The script now probes
  `DATA_PATH` *before* pulling anything. If the directory (or its nearest
  existing parent) is not writable, it stops immediately with the
  message in §2 instead of failing after the work is done.
- **`make resync` sets `DATA_PATH` for you.** The Makefile exports
  `DATA_PATH=./data` for every target that touches the database
  (`resync`, `seed`, `run`). `./data` is git-ignored. A `DATA_PATH` you
  have exported in your own shell still takes precedence.

### What to run

Pick whichever matches how you run things:

| How you run it | Command |
|---|---|
| From the terminal, with make | `make resync` |
| From the terminal, the script directly | `DATA_PATH=./data python resync.py` |
| From the terminal, and you run Opcode in Docker | `python resync.py --no-seed` then `make rebuild` |
| From PyCharm / an IDE run configuration | add `DATA_PATH=./data` to the configuration's environment variables, or add `--no-seed` to its script parameters |

`--no-seed` is the right choice when Opcode runs in Docker: the
container reseeds itself from `content/` on every boot, so a host-side
seed is redundant there. The seed step only matters if you run the app
on the host with `make run`.

---

## 2. `error: cannot seed SQLite under DATA_PATH=...`

This is the message the check from §1 prints. In full:

```
error: cannot seed SQLite under DATA_PATH=/data: / is not writable by this user.
The default is the container's volume. On the host, either point
DATA_PATH at a writable directory or skip the seed step:
  DATA_PATH=./data python resync.py    (make resync does this)
  python resync.py --no-seed
See documentation/resync-troubleshooting.md
```

Read it as three parts:

1. **Where it tried to write**, after `DATA_PATH=`. If that says `/data`
   you are on a host with no `DATA_PATH` set; see §1. If it names a
   directory you did set, check that it exists and that your user can
   write to it.
2. **The obstacle**, after the colon. Either `<path> is not writable by
   this user` or `<path> is not a directory` (a file is sitting where the
   directory should be).
3. **The two remedies.** Set `DATA_PATH` to a writable directory, or pass
   `--no-seed`.

The script has done nothing yet when this prints. No clone was pulled,
no entry was written.

---

## 3. A clone was not pulled

The pull report prints one line per source. The successes are `updated`
and `up to date`. Anything else names a reason and leaves that clone
exactly as it was; the run carries on and syncs the other sources.

| Line says | Meaning | What to do |
|---|---|---|
| `dirty - uncommitted changes (...)` | The clone has edited or untracked files. | `git -C ../<repo> status`, then commit, stash, or discard them, and re-run. Do not ingest a dirty clone: stray files would enter `content/` as if they were upstream. |
| `diverged - N local commit(s) not on origin/...` | The clone has commits the remote does not. | Push them if it is your repository; otherwise move them to a branch and reset the tracking branch. Re-run. |
| `wrong-remote - origin is ..., expected ...` | `origin` is not the registered repository, for example the GitHub mirror of a GitLab repo. | `git -C ../<repo> remote set-url origin <expected URL>` and re-run. |
| `not-a-checkout - ... has no .git` | A plain directory, not a clone. | Replace it with a clone, or point the source's env var at one. |
| `missing - ... does not exist` | No directory at all. | Clone it (`./scripts/setup.sh` does), or set the env var. |
| `failed - <git message>` | Git itself failed: no network, no access, no upstream branch. | Fix the cause and re-run. For a private repository you cannot reach, this is expected and harmless. |

Full detail, including which remote each source must have, is in
[`content-sources.md`](content-sources.md) §7.1.

---

## 4. `unreadable (not valid UTF-8; skipped)`

```
1 unreadable (not valid UTF-8; skipped):
  wsa/file-upload-vulnerabilities/lab-06/polygot.php
```

The named file is not UTF-8 text, so it cannot be ingested as a page. It
is skipped and listed, never dropped silently. The `polygot.php` above is
a deliberately malformed upload payload in the Web Security Academy
series and appears on every run. Nothing to do unless a file you expected
to see in Opcode is listed here.

---

## 5. `needs manual review`

```
2 needs manual review (upstream changed under a local edit):
  hacktricks/pentesting-web/some-page.md
```

Upstream changed a file whose entry had been edited by hand in
`content/entries/`. The entry was **not** overwritten. Resolve it one of
two ways:

- **Keep your version.** Edit the YAML file, set `flagged_for_review:
  false`, and set `ingest_hash: ''` so it stays protected.
- **Take upstream.** Delete the YAML file; the next sync recreates it.

Flagged entries are also listed on the app's `/about` page.

---

## 6. Exit status 1 after an otherwise normal run

If every report line looked fine but the process still exited 1, scroll
up to the pull report: one of the clones hit a status from §3. The exit
code is deliberate, so that a stale source cannot pass for a clean run
when `make resync` is part of a longer command.
