---
title: LinPEAS Triage Checklist
category: Tools
tool: linpeas
vuln_class: Privilege Escalation
canonical: true
tags: [privesc, enumeration, linux, triage, linpeas]
---

# LinPEAS Triage Checklist

A reading methodology for LinPEAS output — not a command list, a sequence of
questions to ask once you have the scan in hand.

This is the step after section 15, *Automated Enumeration*, of the Post
Reverse Shell Privilege Escalation Checklist: that section gets LinPEAS
running, this one covers reading what it produced.

## 1. Render color before reading anything

LinPEAS flags version-specific vulnerabilities itself, in red/yellow, against
its own internal CVE knowledge. A plain `>` redirect or a color-stripping
grep throws that signal away and forces you to guess what to search for.

```bash
./linpeas.sh | tee linpeas_$(hostname)_$(date +%F_%H%M).log
less -R linpeas_*.log
```

Already have a plain-text copy? `cat -v file.log` renders the escape codes
as literal text instead of garbling the terminal.

## 2. Scan for highlights first, not known CVE names by name

Scroll with color intact. Red = LinPEAS matched this to something specific.
Yellow = worth a look. Searching for "sudo" or "polkit" before scanning
assumes you already know the answer — that's hindsight, not triage.

## 3. If you need grep — plain-text log, or confirming one category — these are the buckets

```bash
grep -iE "kernel version|linux version"        # kernel exploits (Dirty Pipe, Dirty COW...)
grep -iE "sudo version"                         # sudo CVEs (e.g. Baron Samedit)
grep -iE "distributor id|description|release"   # OS/distro, EOL status
grep -iE "polkit|pkexec"                        # CVE-2021-4034 (PwnKit)
grep -iE "docker|containerd|runc"               # container escape CVEs, if present
grep -iE "cron" -A5                             # versions of binaries invoked by cron
```

Also check the SUID binaries section regardless of version — cross-reference
every entry against GTFOBins. That's a misconfig category, not a version
one, but LinPEAS lists both together.

## 4. A version string is a lead, not proof

Before committing to an exploit:
- Find a direct confirm for that specific CVE (segfault test, probe script)
  rather than trusting the banner alone.
- Check the two or three environment details that pick the exploit
  *variant* — OS version, kernel version, libc are the usual ones. Wrong
  variant for the wrong glibc/kernel combo fails silently or crashes the box.

## 5. Match the primitive, don't default to the PoC's default

Public PoCs ship with a default target/payload that may not fit this box.
Know what the primitive actually *does* (e.g. "arbitrary root file append")
before deciding where to point it.

**General, not CVE-specific:** when a privesc primitive lets you write as
root, prefer elevating an account that already authenticates cleanly over
fabricating a new one. A new user needs multiple files to agree
(`/etc/passwd` + `/etc/shadow`) — more moving parts, more failure points.
Granting an existing user sudo (via `/etc/sudoers`) is usually fewer moving
parts and easier to verify.

## 6. Have a verification plan before anything destructive

Know how you'll confirm success (`sudo -l`, a login test, `id`) before
firing an exploit that modifies system files as root. Don't commit blind.
