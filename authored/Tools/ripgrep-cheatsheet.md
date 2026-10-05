---
title: ripgrep
category: Tools
tool: ripgrep
vuln_class: Source Review and Secrets
canonical: true
tags: [source-review, secrets, grep, code-review, log-analysis]
---

# ripgrep (rg)

Fast recursive search tool, respects `.gitignore` by default. Commonly used
in web app engagements for source code review, secret hunting, log
analysis, and sifting through large downloaded/scraped content. All
commands are formatted for zsh (multiline commands use `\` line
continuation).

## Basic Search

Search recursively in current directory:

```bash
rg "pattern"
```

Case-insensitive:

```bash
rg -i "pattern"
```

Search a specific path:

```bash
rg "pattern" /path/to/dir
```

Search only specific file types:

```bash
rg "pattern" -t js -t py
```

Exclude file types:

```bash
rg "pattern" -T json
```

List all supported type names:

```bash
rg --type-list
```

## Secret and Credential Hunting

API keys, tokens, common secret patterns:

```bash
rg -i "api[_-]?key|secret|token|passwd|password" \
  -g '!*.min.js' \
  -g '!node_modules'
```

AWS access keys:

```bash
rg "AKIA[0-9A-Z]{16}"
```

Generic high-entropy string candidates (long base64/hex-looking tokens):

```bash
rg "[A-Za-z0-9+/]{32,}={0,2}"
```

Private key headers:

```bash
rg -l "BEGIN (RSA|DSA|EC|OPENSSH) PRIVATE KEY"
```

JWT tokens in source or logs:

```bash
rg "eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
```

## Searching Web Source / Client-Side Code

Find endpoint-looking strings in JS bundles:

```bash
rg -o "['\"](/[a-zA-Z0-9_/-]+)['\"]" --no-filename *.js | sort -u
```

Find commented-out code or TODO/FIXME/debug leftovers:

```bash
rg -i "todo|fixme|hack|debug|console\.log" \
  -g '*.js' -g '*.ts'
```

Find hardcoded internal hostnames/IPs:

```bash
rg -o "([a-zA-Z0-9-]+\.)+(internal|local|corp)\.[a-z]+" --no-filename
```

Find GraphQL/API route definitions:

```bash
rg -i "@(Get|Post|Put|Delete)Mapping|router\.(get|post|put|delete)" \
  -t js -t java -t py
```

## Context and Output Control

Show line numbers (default when searching files, off for stdin):

```bash
rg -n "pattern"
```

Show N lines of context around a match:

```bash
rg -C 3 "pattern"
rg -B 2 -A 5 "pattern"   # before / after independently
```

Only print matching filenames:

```bash
rg -l "pattern"
```

Only print the matched text, not the whole line:

```bash
rg -o "pattern"
```

Count matches per file:

```bash
rg -c "pattern"
```

## Regex and Fixed-String Modes

Literal string search (no regex interpretation):

```bash
rg -F "literal.string[with]regex-chars"
```

Multiline matching (patterns spanning lines, e.g. multi-line secrets):

```bash
rg -U "BEGIN CERTIFICATE[\s\S]*?END CERTIFICATE"
```

PCRE2 mode (lookaheads/lookbehinds, backreferences):

```bash
rg -P "(?<=password=)[^&\s]+"
```

## Globbing and Exclusions

Search only within specific glob patterns:

```bash
rg "pattern" -g "*.env*"
```

Exclude directories/files:

```bash
rg "pattern" -g '!vendor/**' -g '!*.lock'
```

Include hidden files and dotfiles (e.g. `.env`):

```bash
rg "pattern" --hidden
```

Ignore `.gitignore` rules entirely (search everything):

```bash
rg "pattern" --no-ignore
```

Combine hidden + no-ignore for a thorough secret sweep of a cloned repo:

```bash
rg -i "secret|password|api[_-]?key" \
  --hidden \
  --no-ignore \
  -g '!.git/**'
```

## Searching Logs and Large Output

Searching piped command output:

```bash
cat access.log | rg "40[0-9] "
```

Searching gzipped logs without manual extraction:

```bash
rg -z "pattern" access.log.gz
```

Searching across a directory of rotated logs:

```bash
rg "pattern" /var/log/nginx/
```

## Replace Preview (does not modify files)

```bash
rg "old_pattern" -r "new_value"
```

`rg` never edits files in place — pipe to `sed`/`sd` for actual replacement
after confirming matches look right.

## Common Flags Quick Reference

| Flag | Purpose |
|------|---------|
| `-i` | Case-insensitive |
| `-n` | Show line numbers |
| `-l` | List matching filenames only |
| `-o` | Print only the matched text |
| `-c` | Count matches per file |
| `-C/-B/-A` | Context lines (around/before/after) |
| `-F` | Fixed string, no regex |
| `-P` | PCRE2 mode (lookaround, backreferences) |
| `-U` | Multiline mode |
| `-t/-T` | Include/exclude file type |
| `-g` | Glob pattern include/exclude (`!` to exclude) |
| `--hidden` | Include hidden files/dotfiles |
| `--no-ignore` | Ignore `.gitignore` rules |
| `-z` | Search inside gzipped files |
| `-r` | Replacement preview |
| `-v` | Invert match (show non-matching lines) |

## Notes

- Default `.gitignore`-respecting behavior means a straight `rg` in a
  cloned target repo can miss secrets committed before being gitignored,
  or files intentionally excluded from tracking — use `--hidden
  --no-ignore` for a thorough sweep, not the default
- `-o` combined with `sort -u` is the fast path for pulling a clean,
  deduplicated list of candidate endpoints/strings out of noisy JS bundles
- PCRE2 mode (`-P`) is needed for lookahead-based extraction (e.g. value
  after a known key) but is slightly slower than ripgrep's default regex
  engine — reach for it only when the pattern actually needs it
