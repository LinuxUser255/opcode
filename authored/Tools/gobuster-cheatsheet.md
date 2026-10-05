---
title: gobuster
category: Tools
tool: gobuster
vuln_class: Content Discovery
canonical: true
tags: [fuzzing, content-discovery, recon, vhost, dns, subdomains, s3]
---

# gobuster

Fast directory/file, DNS, vhost, and cloud-storage enumeration tool. All
commands below are formatted for zsh (multiline commands use `\` line
continuation).

## Directory/File Mode (dir)

Basic directory brute-force:

```bash
gobuster dir -u http://example.com \
  -w /usr/share/wordlists/seclists/Discovery/Web-Content/raw-medium-words.txt
```

With extensions:

```bash
gobuster dir -u http://example.com \
  -w /usr/share/wordlists/seclists/Discovery/Web-Content/raw-medium-words.txt \
  -x php,html,txt,bak,old
```

With status code filtering/inclusion:

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  -s 200,204,301,302,307,403
```

Excluding noisy status codes:

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  -b 404,400
```

Recursive-style enumeration (gobuster has no native recursion — re-run
against discovered subdirectories):

```bash
gobuster dir -u http://example.com/discovered-dir/ \
  -w wordlist.txt
```

Follow redirects:

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  -r
```

Add custom headers (e.g. auth):

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  -H "Authorization: Bearer <token>"
```

Add cookies:

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  -c "session=abc123def456"
```

Specify User-Agent:

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  -a "Mozilla/5.0 (X11; Linux x86_64)"
```

Route through Burp:

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  --proxy http://127.0.0.1:8080
```

Threads and timeout tuning:

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  -t 50 \
  --timeout 10s
```

Output to file:

```bash
gobuster dir -u http://example.com \
  -w wordlist.txt \
  -o results.txt
```

## DNS Mode (subdomain enumeration)

```bash
gobuster dns -d example.com \
  -w /usr/share/wordlists/seclists/Discovery/DNS/subdomains-top1million-5000.txt
```

Show IPs for resolved subdomains:

```bash
gobuster dns -d example.com \
  -w subdomains.txt \
  -i
```

Specify a custom resolver:

```bash
gobuster dns -d example.com \
  -w subdomains.txt \
  -r 8.8.8.8
```

## Vhost Mode (virtual host discovery)

```bash
gobuster vhost -u http://example.com \
  -w /usr/share/wordlists/seclists/Discovery/DNS/subdomains-top1million-5000.txt
```

Append base domain to each word (needed on newer gobuster versions):

```bash
gobuster vhost -u http://example.com \
  -w subdomains.txt \
  --append-domain
```

## S3/Cloud Mode (bucket enumeration)

```bash
gobuster s3 -w /usr/share/wordlists/seclists/Discovery/Web-Content/common.txt
```

Narrow to a specific prefix pattern:

```bash
gobuster s3 -w common.txt \
  --prefix target-company
```

## Fuzz Mode (FUZZ keyword, ffuf-style)

```bash
gobuster fuzz -u http://example.com/FUZZ \
  -w wordlist.txt
```

Fuzzing a parameter value:

```bash
gobuster fuzz -u "http://example.com/page.php?id=FUZZ" \
  -w wordlist.txt
```

## Common Flags Quick Reference

| Flag | Mode | Purpose |
|------|------|---------|
| `-u` | all | Target URL / domain |
| `-w` | all | Wordlist path |
| `-x` | dir | File extensions to append |
| `-s` | dir | Positive status codes to show |
| `-b` | dir | Status codes to blacklist/exclude |
| `-r` | dir | Follow redirects |
| `-H` | dir/vhost | Add header (repeatable) |
| `-c` | dir | Cookie(s) to send |
| `-a` | dir | Custom User-Agent string |
| `--proxy` | dir/vhost | Route through proxy (e.g. Burp) |
| `-t` | all | Thread count (default 10) |
| `--timeout` | dir | Per-request timeout |
| `-o` | all | Output file |
| `-i` | dns | Show resolved IPs |
| `-r` (dns) | dns | Custom DNS resolver |
| `--append-domain` | vhost | Append base domain to each fuzzed word |
| `--prefix` | s3 | Narrow bucket name search |

## Notes

- `-b 404,400` is often more reliable than `-s` allow-listing on targets
  with inconsistent status codes across endpoints
- gobuster's `dir` mode has no built-in recursion — chain manual re-runs
  against promising discovered directories, or switch to ffuf
  `-recursion` for that workflow instead
- Default thread count (10) is conservative; bump with `-t` for faster
  scans against targets that can take it, but watch for rate limiting
- `vhost` mode requires `--append-domain` on current gobuster versions or
  the wordlist won't resolve correctly against the target
