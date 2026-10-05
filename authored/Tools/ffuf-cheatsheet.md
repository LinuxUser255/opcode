---
title: ffuf
category: Tools
tool: ffuf
vuln_class: Content Discovery
canonical: true
tags: [fuzzing, content-discovery, recon, vhost, parameters]
---

# ffuf

Fast web fuzzer for directories, files, subdomains, parameters, and more.
All commands below use the `FUZZ` keyword convention and are formatted for
zsh (multiline commands use `\` line continuation).

## Basic Directory/File Fuzzing

```bash
ffuf -u http://example.com/FUZZ \
  -w /usr/share/wordlists/seclists/Discovery/Web-Content/raw-medium-words.txt
```

With common extensions appended:

```bash
ffuf -u http://example.com/FUZZ \
  -w /usr/share/wordlists/seclists/Discovery/Web-Content/raw-medium-words.txt \
  -e .php,.html,.txt,.bak,.old
```

## Recursive Directory Fuzzing

```bash
ffuf -u http://example.com/FUZZ \
  -w /usr/share/wordlists/seclists/Discovery/Web-Content/raw-medium-words.txt \
  -recursion -recursion-depth 2
```

## Subdomain / Vhost Fuzzing

Via DNS subdomain enumeration:

```bash
ffuf -u https://FUZZ.example.com/ \
  -w /usr/share/wordlists/seclists/Discovery/DNS/subdomains-top1million-5000.txt
```

Via Host header (virtual host discovery on a single IP):

```bash
ffuf -u http://example.com/ \
  -H "Host: FUZZ.example.com" \
  -w /usr/share/wordlists/seclists/Discovery/DNS/subdomains-top1million-5000.txt
```

## Parameter Fuzzing

GET parameter discovery:

```bash
ffuf -u "http://example.com/page.php?FUZZ=test" \
  -w /usr/share/wordlists/seclists/Discovery/Web-Content/burp-parameter-names.txt
```

POST parameter discovery:

```bash
ffuf -u http://example.com/page.php \
  -w /usr/share/wordlists/seclists/Discovery/Web-Content/burp-parameter-names.txt \
  -X POST \
  -d "FUZZ=test" \
  -H "Content-Type: application/x-www-form-urlencoded"
```

Fuzzing a parameter's value (known param name):

```bash
ffuf -u "http://example.com/page.php?id=FUZZ" \
  -w /usr/share/wordlists/seclists/Fuzzing/UnixAttacks.txt
```

## Multiple FUZZ Keywords

Use named keywords when fuzzing more than one position:

```bash
ffuf -u http://example.com/FUZZ1/FUZZ2 \
  -w wordlist1.txt:FUZZ1 \
  -w wordlist2.txt:FUZZ2
```

## Filtering Responses (exclude noise)

```bash
# Filter by HTTP status code
ffuf -u http://example.com/FUZZ -w wordlist.txt -fc 404

# Filter by response size
ffuf -u http://example.com/FUZZ -w wordlist.txt -fs 1234

# Filter by word count
ffuf -u http://example.com/FUZZ -w wordlist.txt -fw 42

# Filter by line count
ffuf -u http://example.com/FUZZ -w wordlist.txt -fl 10

# Combine filters
ffuf -u http://example.com/FUZZ -w wordlist.txt -fc 404,403 -fs 0
```

## Matching Responses (narrow to hits)

```bash
# Match by status code
ffuf -u http://example.com/FUZZ -w wordlist.txt -mc 200,204,301,302,307

# Match by response size
ffuf -u http://example.com/FUZZ -w wordlist.txt -ms 1234

# Match by word count
ffuf -u http://example.com/FUZZ -w wordlist.txt -mw 100
```

## Auto-Calibration

Automatically detects and filters baseline false-positive responses — useful
for sites that return 200 on every path:

```bash
ffuf -u http://example.com/FUZZ \
  -w /usr/share/wordlists/seclists/Discovery/Web-Content/raw-medium-words.txt \
  -ac
```

## Rate Limiting and Threads

```bash
ffuf -u http://example.com/FUZZ \
  -w wordlist.txt \
  -t 40 \
  -p 0.1-0.5 \
  -rate 50
```

- `-t` — concurrent threads (default 40)
- `-p` — delay range between requests (seconds), adds jitter
- `-rate` — requests per second cap

## Headers and Cookies

Custom header fuzzing:

```bash
ffuf -u http://example.com/ \
  -H "X-Custom-Header: FUZZ" \
  -w wordlist.txt
```

Fuzzing with an auth cookie set:

```bash
ffuf -u http://example.com/FUZZ \
  -w wordlist.txt \
  -b "session=abc123def456"
```

## Routing Through Burp (proxy for manual review)

```bash
ffuf -u http://example.com/FUZZ \
  -w wordlist.txt \
  -x http://127.0.0.1:8080
```

## Output Formats

```bash
ffuf -u http://example.com/FUZZ \
  -w wordlist.txt \
  -o results.json \
  -of json
```

Supported `-of` formats: `json`, `ejson`, `html`, `md`, `csv`, `ecsv`.

## Common Flags Quick Reference

| Flag | Purpose |
|------|---------|
| `-u` | Target URL, use `FUZZ` as the injection point |
| `-w` | Wordlist path (`path:KEYWORD` for named multi-FUZZ) |
| `-X` | HTTP method (default GET) |
| `-d` | POST data body |
| `-H` | Add a header (repeatable) |
| `-b` | Cookie(s) to send |
| `-e` | Extensions to append to each word |
| `-recursion` | Recurse into discovered directories |
| `-recursion-depth` | Max recursion depth |
| `-ac` | Auto-calibrate filtering |
| `-fc/-fs/-fw/-fl` | Filter by code/size/words/lines |
| `-mc/-ms/-mw/-ml` | Match by code/size/words/lines |
| `-t` | Thread count |
| `-rate` | Requests per second cap |
| `-x` | Proxy (e.g. Burp) |
| `-o` / `-of` | Output file / format |
| `-replay-proxy` | Replay matched requests through a proxy for manual follow-up |

## Notes

- Always start filtered/matched runs with a baseline request to know what a
  "normal" 404 or redirect looks like before tuning `-fc`/`-fs`
- `-ac` is a fast first pass; hand-tuned `-fs`/`-fw` filters are more
  reliable once you know the target's noise pattern
- Combine vhost fuzzing with `-fs` on the default vhost's response size to
  cut obvious non-matches quickly
