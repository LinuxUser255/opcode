# Authoring content for Opcode

Everything in this directory is **hand-written input** to the ingestion
pipeline. Point an LLM (or yourself) at this file to add a new cheat sheet.

## 1. Where the file goes

```
authored/Tools/<tool>-cheatsheet.md
```

`authored/` only — **never** `content/`. That directory is *generated*:
`ingest.py` rebuilds it, `rm -rf content` is a normal thing to do, and a
file placed there would be reported permanently stale and eventually
destroyed.

The subdirectory sets the fallback category, so tool cheat sheets go in
`authored/Tools/`. Use `authored/Commands/` or `authored/Payloads/` for
those categories.

## 2. Frontmatter

A YAML block at the very top, before any content:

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

Fast web fuzzer for directories, files, subdomains...
```

| Key | Required | Notes |
|---|---|---|
| `title` | **yes** | The tool name as displayed, e.g. `ffuf`. Short. |
| `category` | **yes** | Exactly one of `Payloads`, `Commands`, `Tools`. |
| `tool` | **yes** | Lowercase tool slug; drives the tool filter. |
| `vuln_class` | no | Grouping label shown in Browse. Reuse an existing one where it fits (`Content Discovery`, `Recon and Enumeration`, `SQL Injection`, …) so related pages cluster. |
| `canonical` | no | `true` on a tool's reference page. Required on every `Tools` page here. |
| `tags` | no | Lowercase list; searchable. |

Frontmatter **overrides** inference — an authored page has no upstream
path to derive metadata from, so it states it. A malformed block fails
ingestion loudly rather than being guessed past.

### About `canonical`

Several entries can legitimately share a tool tag: nmap has this
reference, plus `supernmap.sh` (a wrapper script). `canonical: true` marks
which one *is* the reference, so it leads search results and the tool
filter with a **Reference** badge. Exactly one canonical page per tool.

## 3. Body rules

- **Start with an `# H1`** immediately after the frontmatter.
- **Tag every shell fence** ` ```bash `. An untagged ` ``` ` fence is
  skipped by *both* syntax highlighting and the zsh normalization pass —
  silently. It renders as a plain grey block and the normalization step
  reports "nothing to do" without having looked.
  Use `python`, `sql`, `json`, etc. for non-shell blocks.
- **Write zsh-clean shell**: `\` for line continuation with **no trailing
  whitespace after it** (a trailing space silently ends the command), and
  no trailing whitespace generally.
- Markdown tables, lists, and inline `code` all render.
- **Images are allowed, but only local ones.** Put the file in
  `app/static/img/` and reference it as `![alt](/static/img/name.png)`.
  Upstream pages have their images stripped because those files are not
  ingested; an authored page ships its own, so the reference resolves and
  still needs no outbound request. A reference to a file that was never
  shipped fails the test suite.

## 4. Build and view

```bash
python ingest.py     # fold authored/ into content/
make rebuild         # docker compose up --build -d
```

A rebuild is required: `content/` is baked into the image, not
bind-mounted, and the container runs read-only. It does not touch the
`app-data` volume, and boot reseeds automatically.

Verify:

```bash
curl -s localhost:8775/health
open http://localhost:8775/?tool=<tool>
```

## 5. What the tests enforce

`pytest tests/test_authored.py tests/test_canonical.py` lints every file
in this directory. A new page must:

- have frontmatter with `title`, `category`, `tool`
- use a `category` from the three valid values
- open its body with a heading
- have **no untagged code fences**
- have shell that the zsh pass would not change
- carry `canonical: true` if it is a `Tools` page
- not reuse a `tool` value already claimed by another canonical page

Run them before committing; they fail with the offending filename.

## 6. Common mistakes

| Mistake | Symptom |
|---|---|
| File put in `content/` | Reported stale every sync; lost on rebuild |
| Untagged ` ``` ` fences | No syntax highlighting; zsh pass silently skipped |
| Missing `tool` | Page never appears in the tool filter |
| Missing `canonical` on a Tools page | Reference doesn't lead its own filter |
| Trailing space after `\` | Command silently breaks when pasted |
| Forgetting `make rebuild` | Page ingested but not visible in the app |
