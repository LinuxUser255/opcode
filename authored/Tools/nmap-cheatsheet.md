---
title: nmap
category: Tools
tool: nmap
vuln_class: Recon and Enumeration
canonical: true
tags: [recon, enumeration, port-scanning, nse, service-detection]
---

# nmap

Network scanner for host/port discovery and service enumeration. This
reference focuses on web-app-relevant usage: identifying web services,
fingerprinting them, and following up with targeted NSE scripts. All
commands are formatted for zsh (multiline commands use `\` line
continuation).

## Basic Scans

Quick scan, top 1000 ports:

```bash
nmap example.com
```

Scan all 65535 ports:

```bash
nmap -p- example.com
```

Scan specific ports (common web ports):

```bash
nmap -p 80,443,8000,8080,8443,8888 example.com
```

Fast scan (fewer probes, less accurate timing):

```bash
nmap -F example.com
```

## Service and Version Detection

```bash
nmap -sV example.com
```

With OS detection and default NSE scripts:

```bash
nmap -sV -O -sC example.com
```

Aggressive scan (OS detect, version detect, script scan, traceroute):

```bash
nmap -A example.com
```

## Scan Types

TCP SYN scan (default with root, fast, stealthy):

```bash
nmap -sS example.com
```

TCP connect scan (no root required):

```bash
nmap -sT example.com
```

UDP scan (slow — combine with `-p` to limit scope):

```bash
nmap -sU -p 53,161,500 example.com
```

## Timing and Performance

```bash
nmap -T4 -p- example.com
```

- `-T0` paranoid → `-T5` insane; `-T4` is the common practical default for
  engagements without strict stealth requirements
- Faster timing increases detection likelihood on monitored targets

## Output Formats

```bash
nmap -sV -oA scan-results example.com
```

`-oA` writes `.nmap`, `.xml`, and `.gnmap` simultaneously. Individual
formats: `-oN` (normal), `-oX` (XML), `-oG` (grepable).

## Web-Focused NSE Scripts

HTTP title and basic info grab:

```bash
nmap -p 80,443 --script http-title example.com
```

Full HTTP enumeration bundle:

```bash
nmap -p 80,443 --script "http-*" example.com
```

Common high-value HTTP scripts individually:

```bash
nmap -p 80,443 \
  --script http-headers,http-methods,http-robots.txt,http-title,http-server-header \
  example.com
```

Directory/file enumeration via NSE (slower and less flexible than
ffuf/gobuster — use as a quick first pass only):

```bash
nmap -p 80,443 --script http-enum example.com
```

SSL/TLS cert and cipher info:

```bash
nmap -p 443 --script ssl-cert,ssl-enum-ciphers example.com
```

WAF detection:

```bash
nmap -p 80,443 --script http-waf-detect example.com
```

Check for common web vulnerabilities (Shellshock, Slowloris, etc.):

```bash
nmap -p 80,443 --script http-vuln* example.com
```

List all available HTTP-related scripts:

```bash
nmap --script-help "http-*" | less
```

## Scanning Multiple Targets

From a file (one host/IP per line):

```bash
nmap -iL targets.txt
```

A CIDR range:

```bash
nmap -sV 10.10.10.0/24
```

Excluding specific hosts:

```bash
nmap -sV 10.10.10.0/24 --exclude 10.10.10.5
```

## Host Discovery Only (no port scan)

```bash
nmap -sn 10.10.10.0/24
```

Skip host discovery entirely (treat all hosts as up — useful when ICMP is
filtered):

```bash
nmap -Pn example.com
```

## Common Flags Quick Reference

| Flag | Purpose |
|------|---------|
| `-p` | Port(s) to scan (`-p-` for all 65535) |
| `-sV` | Service/version detection |
| `-sC` | Run default NSE script set |
| `-O` | OS detection |
| `-A` | Aggressive (combines `-sV -O -sC` + traceroute) |
| `-sS` | SYN scan (requires root) |
| `-sT` | TCP connect scan (no root) |
| `-sU` | UDP scan |
| `-Pn` | Skip host discovery, assume host is up |
| `-sn` | Host discovery only, no port scan |
| `-T0`–`-T5` | Timing template (paranoid → insane) |
| `--script` | Run NSE script(s) by name or category |
| `-oA/-oN/-oX/-oG` | Output formats |
| `-iL` | Input target list from file |
| `--exclude` | Exclude hosts from a range scan |

## Notes

- For web app engagements, a full-port scan (`-p-`) followed by `-sV -sC`
  on discovered open ports finds non-standard web services on unexpected
  ports (e.g. an admin panel on 8443 or a dev server on 3000)
- NSE's `http-enum` is a reasonable first pass but nowhere near as
  thorough as ffuf/gobuster with a real wordlist — treat it as a quick
  triage step, not a replacement
- `-Pn` is frequently necessary against web targets behind firewalls/WAFs
  that drop ICMP but still serve HTTP/HTTPS normally
