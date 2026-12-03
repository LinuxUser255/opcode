# AGENTS.md — Opcode

## Purpose

Local, searchable reference for web-application payloads, commands, and
tool cheat sheets. Two surfaces: **search** (`/`) and **browse**
(`/browse`), plus an entry page and an attribution page. Nothing else
belongs here — no drills, flashcards, quizzes, chat, plans, dashboards, or
spaced repetition. If a feature request implies user-authored state, it is
out of scope: Opcode stores nothing the user types.

## Architecture / stack

- Python 3.12, Flask, Waitress, stdlib `sqlite3`, `markdown` +
  `pymdownx.tasklist`, Pygments, PyYAML
- One container (`docker-compose.yml`), port **8775**
- No auth, no telemetry, **no outbound HTTP at all** from the app. There
  is no network exception in the container; keep it that way. Templates
  load no CDN assets (`tests/test_routes.py` asserts this). The only
  network activity anywhere in the repo is `ingestion/upstream.py`
  running `git fetch` on the **host**, by hand, through `resync.py`; the
  container never runs it and `app` never imports it.
- Templates in `app/templates/`, CSS/JS in `app/static/` (no frontend build)
- Corpus in `content/` (git-tracked, generated); SQLite in the `app-data`
  volume

### Data flow

```
GitHub/GitLab ──git pull──▶ source repos ──ingestion/──▶ content/entries/**.yaml ──app/seed.py──▶ SQLite ──▶ routes
  (resync.py only)           (host only)                 (git-tracked snapshot)      (upsert)
```

The direction is one-way. **Routes never open `content/` or a source
repo**, and the `app` package never imports `ingestion`. The pull is a
manual host step inside `resync.py`; `ingest.py` and `setup.sh` never
pull.

### Module responsibility map

| Module | Owns |
|---|---|
| `app/config.py` | Env-driven paths, `CATEGORIES`, source-repo locations |
| `app/contract.py` | The `Entry` dataclass + sync-hash semantics — **the** shared contract |
| `app/store.py` | Reading/writing `content/entries/*.yaml` |
| `app/db.py` | Schema, connection, WAL, prefs |
| `app/seed.py` | `content/` → SQLite upsert + prune |
| `app/search.py` | Substring search, filters, facets. **No Flask imports** |
| `app/render.py` | Markdown → HTML, highlighting, copy buttons, GFM fixes |
| `app/main.py` | App factory and routes |
| `ingestion/fences.py` | The prose/code boundary every text pass depends on |
| `ingestion/zshnorm.py` | zsh normalization of shell blocks |
| `ingestion/markdown_clean.py` | Upstream-dialect flattening (mdBook, images) |
| `ingestion/sources.py` | Source definitions, file selection, taxonomy |
| `ingestion/webscope.py` | Web-only scope allowlists |
| `ingestion/todo.py` | `TODO.md` deferred-content inventory |
| `ingestion/pipeline.py` | The walk, the build, and re-sync conflict logic |
| `ingestion/upstream.py` | `git pull` of the source clones: fast-forward only, never over local changes, only from `Source.clone_url` |

`app/contract.py` is the single definition of an entry's shape. Both the
writer (`ingestion`) and the reader (`app.seed`) use it. Do not add a field
to one side only, and do not introduce a second entry shape.

## The seed is not gated — on purpose

An earlier project of the author's seeded only when a table was empty,
which meant a content edit silently did nothing on an existing volume
until someone remembered a separate `--refresh`. That footgun is designed
out here:

- `seed_content()` runs on **every** boot and is an unconditional upsert by
  stable id. There is no `--refresh` flag because there is no gate.
- Re-running it writes the same rows and produces no duplicates.
- Rows whose entry no longer exists in `content/` are **deleted**. That is
  safe only because nothing user-authored lives in SQLite — the database is
  a cache of `content/`. Keep that property, or this prune becomes data loss.
- A missing or empty snapshot raises `SeedError` rather than serving zero
  entries, because an app with no content must not look healthy.

In Docker, `content/` is COPYed, not bind-mounted, so a content edit needs
`docker compose up --build -d`. The rebuild does not touch the volume.

## Re-sync contract (`ingestion/pipeline.py`)

Four properties, each covered by a test in `tests/test_pipeline.py`:

1. **Idempotent.** Upstream hash unchanged → the file is skipped *before*
   it is cleaned or normalized. A no-op sync rewrites nothing (asserted on
   mtimes) and does zero normalization work.
2. **Never overwrites a human edit.** Each entry stores `upstream_hash`
   (the raw source it came from) and `ingest_hash` (the body ingest
   produced). If upstream moved and the body no longer hashes to
   `ingest_hash`, the entry is flagged and left untouched;
   `pending_upstream_hash` records the incoming version so the flag does
   not re-fire or churn the file on later runs.
3. **Never deletes.** A vanished upstream file is reported stale and kept.
4. **Upsert by stable id**, so a re-run cannot duplicate entries.

An entry with an empty `ingest_hash` is treated as hand-edited and
protected. That is the deliberate choice for unknown provenance — protect,
do not guess.

### The pull step (`ingestion/upstream.py`)

`resync.py` runs the pull before the sync; `ingest.py` and `setup.sh`
never pull. It fast-forwards each clone from `origin` on its current
branch, under rules that mirror the four above, each tested in
`tests/test_upstream.py`:

1. **Never pulls over local work.** A clone with uncommitted *or
   untracked* files is reported `dirty` and skipped. Untracked matters:
   ingestion reads the clone directory as-is, so a stray file would enter
   `content/` as upstream material. That is not hypothetical — a test run
   once wrote fixture files into the real Web-Security-Academy-Series
   checkout and three fixture bodies reached the committed snapshot.
   `tests/conftest.py` now asserts every source resolves inside its
   sandbox before writing.
2. **Never merges or rebases.** A diverged branch is reported `diverged`
   and left alone. Fast-forward only.
3. **Only from the registered remote.** `Source.clone_url` names where a
   source is pulled from, and `origin` must resolve to the same host and
   path (transport-insensitive, so SSH and HTTPS both match). Otherwise
   `wrong-remote`, skipped. **HTB-Scripts and Web-Security-Academy-Series
   are hosted on GitLab**; their GitHub repositories are mirrors and must
   never be the pull source. The rule is: **if it comes from LinuxUser255,
   it comes from GitLab.** That covers `clone_url`, `url_base` (the
   per-entry attribution link, which uses GitLab's `/-/blob/main/` form),
   the committed `source_url` values, `NOTICE`, `/about`, and the docs.
   `tests/test_upstream.py` asserts both URLs resolve to `gitlab.com`.
4. **Every outcome is reported**, blocked ones with a reason, and a
   blocked clone makes `resync.py` exit 1 after it has still synced
   everything from disk. No silent skip.

`scripts/setup.sh` carries a copy of the clone URLs because bash cannot
import `Source`; `test_setup_script_clones_from_the_registered_urls`
fails if the two drift. `tests/test_upstream.py` builds throwaway git
repositories, so `git` must exist in the CI image (`.gitlab-ci.yml`
installs it).

**Entry ids** are `{source.key}/{path relative to the source content root}`.
Content files append `.yaml` to the full filename (`README.md.yaml`), not
replacing the suffix, so `foo.md` and `foo.txt` siblings cannot collide.

## Text passes: respect the fence boundary

`ingestion/fences.py` splits markdown into prose and fenced-code segments.
Every text transform runs on exactly one side:

- **`markdown_clean`** touches prose only. Payload text inside a fence may
  legitimately contain `{{#include}}`, `{{7*7}}`, `{% %}`, or `![`, and must
  survive byte-identical. PayloadsAllTheThings is never run through the
  mdBook stripper, because its `{{BaseURL}}` strings *are* payloads.
- **`zshnorm`** touches shell fences only (`SHELL_LANGS`), never prose —
  two trailing spaces in prose is a markdown hard line break.

If you add a text pass, route it through `fences.parse`/`render` rather
than writing new fence tracking.

### zsh normalization scope

It fixes whitespace, which is what actually breaks in this corpus: trailing
whitespace after a line-continuation `\` (which silently ends the command),
trailing whitespace generally, and CRLF. Heredoc bodies pass through
untouched because whitespace inside a heredoc is data.

It **does not** rewrite quoting or translate bash-only constructs. Those are
semantic edits, and a wrong one silently changes what a payload *means* — a
corrupted payload that still runs is worse than one that fails loudly. Do
not "improve" this into a transpiler.

## Web scope and TODO.md

`ingestion/webscope.py` holds **allowlists**, not denylists, so a new
upstream directory is deferred and reported by default rather than quietly
entering the corpus. Every deferred file is counted by `ingestion/todo.py`
and written to `TODO.md` on each ingest, grouped by the unit a scope
widening would move.

Widening scope = moving a name into an allowlist. Nothing else changes.

`TODO.md` is generated. Do not hand-edit it.

## Sources and overlap

Five sources are registered (`ingestion/sources.ALL_SOURCES`):
PayloadsAllTheThings, HackTricks, HTB-Scripts, Web-Security-Academy-Series,
and `authored/`.

**Web-Security-Academy-Series** is the author's fork of rkhal101's
PortSwigger Web Security Academy series — per-topic notes plus refactored
lab-solver scripts and PoC payloads, one directory per vulnerability
class. Like HTB-Scripts and `authored/` it is a curated web-app corpus, so
`webscope.in_scope` returns True for it unconditionally and it is never
deferred to `TODO.md`. It lands under the **Payloads** category. Unlike
HTB-Scripts, its `suffixes` is an **explicit allowlist** (`WSA_SUFFIXES`),
not the empty set: the tree mixes text notes and lab code with real
binaries — slide PDFs and a `.pptx` under each topic's `theory/`, a `.png`
in `extra/` — and the allowlist drops those without naming each `theory`
directory. A non-UTF-8 file (there is one `polygot.php`) is reported as
`unreadable`, never dropped silently.

**`authored/` is ingestion input, not output.** Content written for Opcode
lives there and is walked like any other source. It must **never** move
inside `content/`: that directory is generated, `ingest.py` rebuilds it,
and `rm -rf content` is a normal thing to do — authored work placed there
would be destroyed, and until then reported as permanently stale (nothing
upstream maps to it). `tests/test_authored.py` asserts the two paths do
not nest.

Authored pages carry YAML frontmatter (`title`, `category`, `tool`,
`vuln_class`, `tags`) and **frontmatter wins over inference**, because an
authored page has no upstream path to derive metadata from. A malformed
frontmatter block raises `IngestError` rather than being guessed past. The
source is always in scope and never deferred.

**Tag authored shell fences.** `zshnorm.SHELL_LANGS` matches on the fence
language, and CodeHilite runs with `guess_lang=False`, so an untagged
fence is skipped by *both* normalization and highlighting — silently, and
it looks like the pass simply had nothing to do. Write ` ```bash `.

**HTB-Scripts is ingested whole.** `webscope.in_scope` returns True for it
unconditionally, so it is never scope-filtered and never appears in
`TODO.md`. Its `suffixes` is the **empty set**, meaning *no extension
filter*: the tree holds an executable shell script with no extension and a
`.pth` file that is really Python, so `sources.language_for` decides from
the extension and then the shebang. A file that is not valid UTF-8 is
reported as `unreadable`, never dropped quietly.

**Watch for duplicate content between sources.** Two sources once
overlapped: one held *copies* of another's tree, and ingesting both
produced two byte-identical bodies under different ids — a real defect in
a search tool. The duplicate source was removed, and
`tests/test_webscope.py::test_no_two_entries_share_a_body` guards the
regression. **Before registering a source or widening an allowlist,
check the material is not already reachable through an existing
source.**

## Taxonomy

Three categories, and they are fixed (`app.config.CATEGORIES`):
**Payloads** (PayloadsAllTheThings), **Commands** (HackTricks), **Tools**
(local notes).

- `vuln_class` is the grouping axis: PayloadsAllTheThings' top-level
  directory is literally the vulnerability class; HackTricks chapters map
  to an engagement context via `HACKTRICKS_CONTEXT`, with
  `HACKTRICKS_SUBCONTEXT` overriding more specific prefixes. An unmapped
  chapter is humanized **and logged**, so new upstream sections surface.
- `tool` is keyword-derived from filename, then path/title, then a
  dominant-body test (`BODY_TOOL_MIN` mentions **and**
  `BODY_TOOL_DOMINANCE` share). Those thresholds are high on purpose: a
  loose bar tagged an AI/MCP page as `burp` and a generic Linux page as
  `nmap`, which makes the filter untrustworthy. Recall is not lost —
  full-text search still finds every mention. The filter answers "what is
  this page *about*".
- Service and protocol names are deliberately absent from `TOOL_KEYWORDS`;
  HackTricks has a page per service and they would flood a filter meant for
  binaries.
- The UI's tool filter is `SELECT DISTINCT tool`, so it only ever shows
  tools the corpus actually mentions. Do not hardcode a tool list in a
  template or route.
- **Locators are not mentions.** `_strip_locators` removes URLs and dotted
  tokens before counting, because `\b` does not help: `.` is a non-word
  character, so there *is* a boundary before `nmap` in `scanme.nmap.org`.
  Real false positives this caught: an Oracle SQLi page tagged `nmap` from
  ten `scanme.nmap.org` payload targets, `race-condition.md` tagged `burp`
  from `Engine.BURP`, `websocket-attacks.md` tagged `burp` from a
  `burp.api.montoya…` Java import, and `git.md` tagged `gitleaks` from the
  filename `gitleaks.json`. It also *improves* recall: wordlist paths were
  diluting genuine dominance.
- Word boundaries are load-bearing: `nmap` must not match inside
  `supernmap` or `nmapscan`.

## Canonical reference pages

A tool can attract several entries that are about different things — for
nmap: the reference cheat sheet, a wrapper script (`supernmap.sh`), and a
technique page that merely uses it. Ordering them alphabetically by
category put the least representative entry first.

`Entry.canonical` marks the page that *is* the reference for its tool. It
is set from frontmatter (`canonical: true`) on authored cheat sheets and
sorts first in both search and the tool filter
(`app.search._CANONICAL_FIRST`).

It is a **tiebreaker, never an override**: the rank term still comes
first, so a title match beats a canonical page that matched only in its
body (`tests/test_canonical.py` asserts this with `q=nmapscan`). Two
canonical pages for one tool would make the lead arbitrary, so a contract
test enforces one per tool, and another requires every authored Tools page
to carry the flag.

Adding the column meant an existing `app-data` volume needed migrating —
`CREATE TABLE IF NOT EXISTS` is a no-op against an older database, so
`app.db._ensure_column` adds it on boot. Any future column needs the same
treatment.

## Search: why substring, and the escaping that makes it correct

`app/search.py` uses `LIKE` substring matching, not FTS5. Payload queries
are punctuation-dense (`'; DROP`, `${jndi:ldap://}`, `{{7*7}}`) and FTS5
`MATCH` treats that as operator syntax.

`%` and `_` are LIKE metacharacters **and** ordinary search terms in this
corpus (`%27`, snake_case names). `like_pattern()` escapes them and every
clause declares `ESCAPE '\'`. Without that, searching `%` returns the whole
corpus. If you add a `LIKE` clause, use `like_pattern()` and the `ESCAPE`.

Bind-parameter order matters: SQLite binds by position, so `WHERE` args
precede `ORDER BY` args in the list.

`search.py` must not import Flask. It returns entry ids and templates build
URLs with `url_for`, which keeps search callable and testable without an app
context.

## Rendering

`render.py` carries over an earlier project's pipeline, including
`_ensure_gfm_list_interrupt` — Python-Markdown will not start a list that
interrupts a paragraph without a blank line, but GFM does, and upstream
pages rely on it. Without that preprocessing, bullet and checkbox lists
under a sentence render as one run-on paragraph. Heading-anchor aliasing
exists because upstream intra-page links assume GitHub's slugify while the
`toc` extension uses its own; both ids are made to resolve.

**Fences use `pymdownx.superfences`, not the stock `fenced_code`.** The
stock extension cannot see a fence indented under a list item:

```markdown
- [ ] Spawn a PTY:

  ```bash
  python3 -c 'import pty; pty.spawn("/bin/bash")'
  ```
```

That is valid CommonMark (0–3 leading spaces) and is how upstream pages
write commands under checklist steps. `fenced_code` left the backticks as
literal text, the inline processor turned them into a single grey
`<code>` span, and the command rendered with no block styling, no
highlighting and no copy button. **369 fences across 49 entries in three
sources** were affected — HackTricks (30), PayloadsAllTheThings (17), and
HTB-Scripts (2), so this was never source-specific.

`extra` pulls in `fenced_code`, so `pymdownx.superfences` is listed
**after** it to win. `tests/test_render.py` covers fences at every legal
indent, inside ordered and unordered lists, and untagged.

Note the asymmetry worth remembering: `ingestion/fences.py` always parsed
these correctly (its `_FENCE_RE` allows 0–3 spaces), so zsh normalization
and the authored-content lint were fine. Only the *renderer* was blind to
them. A fence problem can therefore be real in one layer and absent in the
other — check both before concluding it is a content bug.

`CODE_STYLE` is asserted resolvable by a test so a Pygments upgrade that
drops the theme fails loudly instead of falling back silently.

Images are stripped at ingest **for upstream sources**: their image files
are not ingested, so a kept reference would render as a broken icon.
Authored pages set `strip_images=False` because they ship their own under
`app/static/img/`, which resolves locally and still makes no outbound
request. `tests/test_authored.py` fails on a reference to a file that was
never shipped, so the exemption cannot produce a broken image.

## Typography

`app/static/style.css` owns every font size. The scale is one token plus
rem multiples:

- `--fs-base: 16px` is the root size (12pt) and the body size. Changing it
  rescales nav, search UI, rendered content, tables, and code together.
- Every other size is a `rem` token (`--fs-xs` … `--fs-3xl`). **Do not add
  a px font-size anywhere**, and do not set font sizes in a template or a
  page-specific block — `tests/test_typography.py` fails the build on a px
  declaration outside `--fs-base`.
- Table cells and the code line-number gutter set their size *explicitly*
  rather than inheriting, because a UA stylesheet is the usual reason those
  end up a step smaller than surrounding copy.
- `input.search-main` is element-qualified on purpose. The shared control
  rule is `input[type="search"] { font: inherit }` at specificity (0,1,1);
  a bare `.search-main` (0,1,0) loses to it and the field silently drops to
  body size. If you add a control rule, check the specificity.

## Code blocks

Styling matches GitHub's rendered markdown, and the palette is GitHub's
own `github-dark` Pygments theme rather than hand-picked colours.

**The `get_style_defs` footgun.** `HtmlFormatter.get_style_defs(sel)`
prefixes every token rule with the string it is handed. Passing a
comma-separated list — `".highlight, .highlighttable"` — emits
`.highlight, .highlighttable .k { ... }`, a selector *list* whose first
member is a bare `.highlight`. All 81 token rules then apply to the block
**container**, cascading `font-weight: bold` from keywords, `font-style:
italic` from comments, a `text-decoration: underline`, one winning
`color`, and `.gi`'s green background onto the whole block. The symptom is
every code block rendering bold, italic, underlined, monochrome, and
green-edged. Always pass a **single** selector.
`tests/test_render.py` asserts that only Pygments' own base rule targets
the container.

Other contracts:

- **No line-number gutter.** `linenums=False`, matching GitHub. The gutter
  CSS is kept so flipping the flag back works.
- **Colour carries meaning, nothing else.** `.code-block .highlight span`
  (specificity 0,2,1) neutralises the theme's bold/italic (0,2,0). Do not
  reintroduce weight or decoration inside code.
- **The wrapper owns the surface.** Pygments sets a background on
  `.highlight`; `.code-block` overrides it so there is one place to change
  it (`--code-bg`, `--code-border`).
- **The copy button must stay opaque.** It floats over horizontally
  scrolling code; a translucent background lets long lines show through
  it, and `.code-block::after` fades the overflow out beneath it.
- The button ships **both** glyphs and CSS picks one on `.copied`, so the
  click handler only toggles a class. Do not rewrite its `textContent` —
  that would delete the SVGs.

## Favicon

`app/static/favicon.svg` is the source of truth for the mark — a prompt
chevron and cursor, drawn in the stylesheet's own tokens (`--canvas-inset`,
`--accent`, `--fg`) rather than new colours.

`favicon.ico` is **generated** from the same geometry by
`scripts/make_favicon.py`, which restates it in Pillow because no SVG
rasterizer is a dependency. Edit the SVG, mirror the change in that
script's `MARK`, re-run. **Pillow is deliberately in neither requirements
file**: it is needed only to regenerate the icon, never to run or test
Opcode.

`base.html` declares the ICO first and the typed SVG second, because a
browser takes the last link whose type it supports — reversing them loses
the SVG everywhere. The `/favicon.ico` route exists because bookmarking
requests that bare path without reading the HTML.

## Licensing obligations

Opcode's code is **GPL-3.0-or-later**. `LICENSE` is the verbatim GPLv3 and
must not be edited — the license text forbids it, so project copyright and
third-party notices live in `NOTICE`. Every Python file carries
`# SPDX-License-Identifier: GPL-3.0-or-later`;
`tests/test_licensing.py` enforces that, and that a shebang stays on line 1.

Two things are easy to break:

1. **The MIT references that remain are upstream attribution**, not ours —
   `PAYLOADS_LICENSE` in `ingestion/sources.py`, the README source list,
   `about.html`, and the tests asserting an entry's `source_license`. Do
   not "fix" them when changing Opcode's own license.
2. **CC BY-NC 4.0 §3(a) requires indicating modification.** Ingestion
   flattens markup, strips images, and normalizes shell blocks, so that is
   stated in `NOTICE` section 3, on `/about`, and on every entry page. If
   you add a transform that changes ingested content, add it to those
   lists. If you remove the notice, the distribution falls out of
   compliance.

`content/` is **not** GPL-licensed. It is a separate work in the same tree
(an aggregate under GPLv3 §5) and the bundled HackTricks material forbids
commercial use, which the GPL otherwise permits. `NOTICE` section 4 spells
this out. Do not relicense `content/` or describe the repo as wholly GPLv3.

## Python best practices — the binding checklist

This section is the project's coding standard, adapted from the author's
*Exhaustive Procedural Checklist of Python Programming Best Practices*.
It is reproduced here, in full, because an agent working in this
repository may have no network access and must not have to fetch
anything to know the rules. Rules are numbered so they can be cited in
review ("this breaks Rule 64").

**Read §"Where this repo deliberately differs" before changing code to
match a rule.** Several rules conflict with decisions Opcode has already
made on purpose. A rule is a default, not a licence to refactor working
code; YAGNI (Rule 3) applies to the checklist itself.

### 1. General principles

1. **DRY.** Extract repeated logic into functions, classes, or modules.
2. **KISS.** Simple and readable over clever; no over-engineering.
3. **YAGNI.** Never add unrequested features, abstractions, or options.
4. **SOLID.** One responsibility per unit; open to extension, closed to
   modification; prefer composition; depend on abstractions.
5. **Zen of Python.** Explicit, simple, flat, sparse, readable; errors
   never pass silently unless silenced on purpose; one obvious way.
6. **Practicality beats purity** when elegance fights a real need.
7. **Refuse ambiguity.** Do not guess: validate inputs, document
   assumptions.
8. **Readability counts** more than density or cleverness.
9. Special cases are not special enough to break the rules — but be
   practical.
10. **Namespaces.** Use modules and packages to prevent name conflicts.

### 2. Style and formatting (PEP 8)

11. **PEP 8.** Line length 79–99 (72 for docstrings/comments);
    `snake_case` functions, `CamelCase` classes; sorted imports;
    descriptive names.
12. **Indentation.** 4 spaces, never mixed with tabs; align continuation
    lines or use hanging indents.
13. **Blank lines.** Two around top-level definitions, one between
    methods, sparingly inside bodies.
14. **Whitespace.** Single spaces around operators; none inside
    brackets or before commas and colons.
15. **Binary operators.** Break *before* the operator.
16. **Trailing commas** in multi-line collections and argument lists.
17. **String quotes.** Consistent; double for triple-quoted strings.
18. **No trailing whitespace** anywhere.
19. **Format automatically.** Black, and isort with the Black profile.
20. **Lint and check.** flake8 for style, mypy (strict) for types,
    bandit for security.
21. **Pre-commit hooks** enforce 19 and 20 on every commit.
22. **UTF-8 source**, ASCII-compatible identifiers.

### 3. Imports

23. **Top of file**, after the docstring; grouped stdlib / third-party /
    local, separated by blank lines.
24. **Absolute imports** by preference.
25. **No wildcard imports.**
26. **Module dunders** (`__all__`, `__version__`) after the docstring,
    before imports other than `__future__`.

### 4. Naming

27. **Descriptive names**; verbs for functions; never `l`, `O`, `I`.
28. Variables, functions, methods: `lowercase_with_underscores`.
29. Classes: `CamelCase`.
30. Constants: `UPPERCASE_WITH_UNDERSCORES`.
31. Exceptions: `CamelCase`, `Error` suffix when it is an error.
32. Type variables: short `CamelCase`; `_co`/`_contra` for variance.
33. Non-public: one leading underscore.
34. Name mangling: two leading underscores, for subclass conflicts only.
35. Keyword clashes: trailing underscore (`class_`).
36. Globals named like functions; `__all__` controls exports.

### 5. Documentation and comments

37. **Docstrings on every public module, function, class, and method**,
    Google-style.
38. **One-liners**: imperative phrase, period, quotes on one line.
39. **Multi-line**: summary, blank line, details; document Args,
    Returns, Raises, and side effects; closing quotes on their own line.
40. **Comments** are complete sentences; inline comments are rare and
    separated by two spaces.
41. **Keep comments true.** A contradictory comment is worse than none.
42. **Shared-directory ownership.** Any directory used to exchange data
    between processes names its single authorized writer, the metadata
    relied on, and the invariant that depends on it, in *every* reader
    and writer. A second writer requires explicit review.
43. **Attribute docstrings**: a string literal right after the
    assignment.
44. **Scripts**: the module docstring is the usage message.

### 6. Type hints and static analysis

45. **Annotate everything.** Avoid `Any`; run mypy strict.
46. **One definition per shared contract.** Any dict, schema, or record
    passed between modules is defined in exactly one place
    (`TypedDict`, `dataclass`, or a constants module) and imported by
    both producer and consumer. Rules 46 and 21 are co-dependent: the
    contract is only enforced because the mypy hook runs.
47. **PEP 484 spacing**: `def f(arg: int) -> str:`.

### 7. Pythonic idioms

48. Comprehensions, generators, context managers, f-strings; the walrus
    operator only when it clarifies.
49. `startswith`/`endswith` over slicing; `isinstance` over `type()`;
    `if seq` over `len(seq)`.
50. `if flag`, never `== True`.
51. **Consistent returns** — all paths return a value, or all return
    `None` explicitly.
52. **Prefer `def` to `lambda`** for anything named (better tracebacks).
53. `is`/`is not` for singletons; implement the full set of rich
    comparisons if you implement any.

### 8. Errors and exceptions

54. **Catch specific exceptions.** No bare `except:`; log tracebacks.
55. **No plausible-looking fallback for missing data.** Never let
    `dict.get(key, default)` substitute a value that is indistinguishable
    from a real one. Treat a missing key as a data error: index directly
    and let `KeyError` raise, or log a high-visibility warning
    **before** the substitution, never after.
56. **Custom exceptions** for domain errors.
57. **Raise explicitly**, `raise X from Y` for chaining.
58. **Derive from `Exception`**, not `BaseException`.
59. **Minimal `try` blocks** — wrap only what can fail.
60. **`with` for every resource.**

### 9. Testing and refactoring

61. **Test first.** Every bug fix gets a test; every refactor keeps the
    tests passing.
62. **Integration-test every handoff.** Where module A writes data that
    module B reads, one test runs both in sequence and asserts the
    end-to-end result. Unit tests alone do not catch interface drift.
63. **Unit-test functions and classes**, aiming for high coverage.
64. **Refactor triggers**: more than two duplicates, a function over 30
    lines, nesting deeper than 3.
65. **pytest** (or unittest), with edge cases asserted.

### 10. Structure and dependencies

66. **Modular layout** with config and tests separated.
67. **Virtual environment**, dependencies pinned in a requirements file.
68. **Scan dependencies** for known vulnerabilities.
69. **Config via environment or files** — never hardcode secrets.

### 11. Performance and algorithmic efficiency

70. **Profile before optimizing.** `cProfile`/`timeit` must confirm a
    bottleneck first.
71. **Log long operations**; track memory and CPU when it matters.
72. **`''.join()`**, never `+=` in a loop.
73. **Pick the right collection**: `list` for ordered sequences,
    `set`/`dict` for membership and lookup (`O(1)`), `deque` for
    both-ends work, `heapq` for repeated min/max, `bisect` for sorted
    insertion.
74. **Know the complexity** before choosing a structure or algorithm;
    prefer `O(1)`/`O(log n)` to `O(n²)`.
75. **Never order records by filesystem timestamps.** Embed a creation
    timestamp in the data at generation time and sort on that field.
    `mtime` survives neither copies nor overwrites.
76. **Sets and dicts for membership**, never a list scan inside a loop.
77. **Collapse nested loops** over large collections with a pre-built
    index.
78. **Sort once, query many** — then `bisect`, not repeated scans.
79. **Generators for large data**, to keep memory flat.
80. **Cache repeated work** (`functools.lru_cache` or an explicit dict);
    never recompute inside a loop what can be computed before it.
81. **Annotate non-obvious complexity** in a comment.
82. **Treat unbounded data with suspicion** — history grows forever;
    pre-index before iterating.

### 12. Security and maintenance

83. **No `eval`/`exec`.** Validate inputs; use `secrets` for anything
    cryptographic.
84. **Design for inheritance**: non-public attributes by default,
    properties for access.
85. **Public vs internal**: `__all__` for the API, underscore prefix for
    the rest.

### Tooling: prefer `rg` over `grep`

**Check for ripgrep first, and use it when it is there.** `command -v rg`
decides: if ripgrep is installed, search with `rg`; otherwise fall back
to `grep`. Ripgrep is faster on a tree this size, honours `.gitignore`
(so `.venv/`, `.mypy_cache/`, `__pycache__/` and `.pytest_cache/` stay
out of every result), and takes type filters such as `-t py`.

**`content/` is git-tracked, so `rg` searches it by default** — 800
generated YAML files, 9.9 MB. A search for a code symbol drowns in corpus
text: `rg -l canonical .` matches **820** files, 800 of them entries,
against **8** real ones. Filter when you are looking at code:

```bash
rg -t py canonical .            # 8 files
rg -g '!content/' canonical .   # or exclude the snapshot explicitly
```

**Always pass an explicit path.** With no path *and* a non-terminal
stdin — which is how an agent's shell usually runs — ripgrep reads stdin
instead of walking the tree, and the command hangs. `rg pattern .`, not
`rg pattern`.

Reach for `grep` deliberately where it is the better tool, for example:

- POSIX portability matters, such as inside `scripts/setup.sh`, which
  must run on a machine that has only `grep`.
- You need files ripgrep skips because they *are* ignored — `rg -uu` (or
  `--no-ignore`) is the explicit way to ask, and plain `grep -r` is
  sometimes simpler.
- A pipeline already depends on a `grep` flag with no ripgrep
  equivalent.

The same preference holds for an agent's own searching: prefer the
purpose-built tools your harness provides over shelling out, and prefer
`rg` to `grep` when you do shell out.

### Where this repo deliberately differs

These are settled decisions. Do **not** "fix" them to match the
checklist; if you think one is wrong, raise it rather than changing it.

| Rule | Checklist says | Opcode does | Why |
|---|---|---|---|
| 11 | 79–99 chars | **88** | Black's default, enforced by flake8 config. One number, no debate. |
| 66 | `src/package` layout | `app/` + `ingestion/` at the root | Two packages with a one-way dependency, and the split *is* the architecture. See the module responsibility map. |
| 67 | pin via `pip freeze` | hand-maintained `requirements.txt` / `requirements-dev.txt` | Runtime and dev dependencies are separate on purpose, and the runtime set is deliberately small. Pillow is in neither — see **Favicon**. |
| 68 | `safety` | **pip-audit** and **bandit** | Already wired into pre-commit. |
| 42 | ownership comments on shared directories | not used | No directory here is an inter-process exchange. `content/` has exactly one writer (`ingestion`) and one reader (`app.seed`), and that contract is stated in **Architecture / data flow** instead. |
| 55 | warn-then-fallback is the minimum | **no fallback at all** | Opcode has no financial pipeline to stay compatible with, so it raises instead: a bad seed raises `SeedError`, malformed authored frontmatter raises `IngestError`, a re-sync conflict is flagged rather than resolved. Stricter than the rule, which is the intent of "no silent fallbacks". |
| 75 | never sort on `mtime` | honoured, and tested | `tests/test_pipeline.py` asserts mtimes are unchanged by a no-op sync, but ordering comes from `upstream_hash` and stable ids, never from the filesystem. |

Two rules deserve extra emphasis here because this codebase is built
around them:

- **Rule 46 (one shared contract)** is why `app/contract.py` exists.
  Both the writer (`ingestion`) and the reader (`app.seed`) import the
  same `Entry`. Do not add a field to one side only.
- **Rule 62 (integration-test every handoff)** is why there are two
  pipeline tests rather than only unit tests:
  `tests/test_pipeline.py` for sources → `content/`, and
  `tests/test_seed_and_search.py` for `content/` → SQLite → search.

## Shell scripts — no avoidable subshells

`scripts/setup.sh` is the one shell script here, and it follows
[`documentation/no-subshell-reference-guide.md`](documentation/no-subshell-reference-guide.md).
That guide is binding for any bash in this repo:

- **Prefer parameter expansion to a `$(echo … | cut/sed/tr/…)` fork.**
  `${v##*.}`, `${v%/*}`, `${v##*/}`, `${v//a/b}`, `${#v}`, and
  `[[ $v == *word* ]]` / `[[ $v =~ re ]]` with `BASH_REMATCH` replace the
  common one-line string-op subshells. The guide's quick-reference table is
  the full list.
- **Every function that can end on a `[[ ]]` or `&&` carries an explicit
  `return 0`** (the guide's §2 `&&`-trap): under `set -euo pipefail` a
  trailing false test exits non-zero and silently kills the whole script.
- **Never `local x=$(cmd)`** — declare, then assign on the next line, so
  `set -e` sees the command's exit code, not `local`'s always-zero one (§10).
- **A genuinely unavoidable subshell stays.** `git`, `curl`, `docker`,
  `find`, `tput`, and a `( cd … && … )` grouping for cwd isolation are not
  forks to chase away — use them correctly, not fearfully, and quote the
  substitution.
- **Portability caveat, specific to this repo.** `setup.sh` must run on
  macOS's stock **bash 3.2** (the same reason it stays POSIX-friendly for
  `grep` — see the tooling note). So the guide's two bash-4-only patterns
  are **not** used here: no `mapfile`/`readarray`, and no `${v^^}`/`${v,,}`
  case modification. The 3.2-safe equivalents are a `read -r … < <(…)` (or
  `while read`) loop instead of `mapfile`, and `shopt -s nocasematch`
  (bash 3.1+) instead of lowercasing with `tr` to compare. Do not
  "modernise" these into bash-4 features.

Structure the work with **one responsibility per function**, and let `main`
be the only orchestrator — it calls the job functions in order and holds no
logic of its own beyond the top-level option branch.

**Indent every function's body by 4 spaces** (and each nested block 4 more),
for readability. The only exception is a one-line function whose whole body
fits on the definition line (`ok() { printf …; }`) — those stay one line.

## Branching workflow — not optional

**Never commit to `main`.** New features and changes are developed on
`dev`, pushed to `origin/dev`, and reach `main` only through a merge
request that the author merges **in the GitLab web UI**, once they work.
[`documentation/git-workflow.md`](documentation/git-workflow.md) is the
how-to.

```bash
git checkout dev          # the checkout should already be on dev
# ... commit the work here, run the tests ...
git push                  # dev tracks origin/dev; this is the last step
```

- **An agent's job ends at `git push` on `dev`.** Do not run
  `git merge` into `main` locally and do not push `main`, even when
  asked to "push" with work sitting on `main` — move that work to `dev`
  and push `dev`. The merge is the author's, made on GitLab with the
  diff read and the pipeline green.
- **Check the branch before the first commit.** If the checkout is on
  `main`, switch to `dev` first. A commit made on local `main` by
  mistake is moved to `dev`, never pushed from `main`.
- `main` is the known-good branch. A commit landing on it directly, even
  a one-line fix, breaks that guarantee — there is then no revision of
  `main` that was not also the first place the change was tried.
- The merge is a merge commit (`--no-ff`, GitLab's "Merge commit"
  method), so the history records which commits arrived together as one
  unit of work. A fast-forward or a squash loses that grouping.
- Push only after `pytest` passes on `dev`, and merge only on a green
  pipeline. "It works" is the condition for the merge, not something to
  discover on `main` afterwards.
- Local `main` only mirrors `origin/main`: `git checkout main && git pull`
  after a merge, then back to `dev`. Anything other than a fast-forward
  there means something was committed to `main` directly.
- `git log` is not evidence of the intended workflow. Early history
  predates this rule and sits on `main`; do not read it as licence to
  add more.

The remote is `origin` (`gitlab.com:LinuxUser255/opcode.git`). Push `dev`
only; `main` moves on the server.

## Code standards — how the checklist lands here

The general rules live in **Python best practices** above; this section is
only what is specific to Opcode. Where a bullet restates a rule, the rule
number is given so there is one source of truth, not two.

- **Pre-commit** (Rules 19–21): Black, isort, flake8, mypy
  (`disallow_untyped_defs`), pip-audit, bandit. `content/` is excluded
  everywhere — it is data, not source.
- **No `eval`/`exec`, no wildcard imports** (Rules 25, 83).
- **No silent fallbacks** (Rules 5, 54–55), applied concretely: a
  re-sync conflict is flagged rather than resolved; a bad seed raises
  `SeedError`; a non-UTF-8 source file is skipped **and reported** in the
  run summary, not swallowed; an unmapped HackTricks chapter is logged.
  Malformed authored frontmatter raises `IngestError` instead of being
  guessed past.
- **Functions stay small** (Rule 64): ~30 lines, ≤3 nesting levels.
- **Google-style docstrings with Args/Returns/Raises** (Rules 37–39).
- **Both pipelines are integration-tested** (Rule 62), because each is a
  handoff between modules: `tests/test_pipeline.py` for sources →
  `content/`, `tests/test_seed_and_search.py` for `content/` → SQLite →
  search, `tests/test_routes.py` end-to-end, and `tests/test_upstream.py`
  for remote → clone against real throwaway git repositories.
- **Tests build synthetic source trees** (`tests/conftest.py`) and never
  read the real clones, so results do not depend on what is checked out.
  `conftest` redirects env paths at module scope before importing `app`,
  which is why it carries `# noqa: E402`.
- **One shared contract** (Rule 46): `app/contract.py` defines `Entry`
  for both the writer and the reader. See **Architecture**.
