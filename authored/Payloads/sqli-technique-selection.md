---
title: SQLi Technique Selection
category: Payloads
vuln_class: SQL Injection
tags: [sqli, methodology, decision-tree, blind, oast, union, error-based]
---

# SQLi Technique Selection

Which SQL injection technique to use is not a preference — it is forced by
**what the application lets you observe**. Every technique exists to solve
the same problem: how to get information out of the database given the
specific channel this app leaves open. Read the response behaviour and the
technique is determined by it.

Confirm the injection first, then escalate *down* the ladder below, taking
the highest viable branch.

## The decision tree

| # | Ask | If yes | Class |
|---|---|---|---|
| 1 | **Query output rendered?** Results appear in the response | **UNION-based** — fastest, pull data into the page | in-band |
| 2 | **Verbose errors shown?** DB errors leak into the response | **Error-based** — data leaked inside errors | in-band |
| 3 | **Response differs true/false?** Content, status or length shifts | **Boolean blind** — yes/no questions, 1 bit each | inferential |
| 4 | **Can you observe timing?** Conditional DB sleep is visible | **Time-based blind** — latency as the channel, slow | inferential |
| 5 | **Nothing observable in-band?** Can the DB reach outward | **Out-of-band (OAST)** — DNS/HTTP exfil to your server | out-of-band |

Each "no" falls through to the next row. The left column is a **descending
ladder of observability**: rendered output → error text → true/false
difference → timing → nothing in-band. Every rung is a weaker signal than
the one above it.

**Cost and noise rise as you descend.** UNION dumps a table in seconds;
time-based blind extracts a string one character at a time across hundreds
of delayed requests; OAST depends on the DB being allowed to talk
outbound. You never *prefer* a lower branch — you are forced down to it.

## Branch detail

**1 — Does query output appear in the response?**

- **Results rendered** → in-band, UNION-based. Fastest extraction; pull
  data directly into the page.
- **Only errors appear, not result data** → error-based. Coerce the DB
  into putting data *inside* error messages (for example forcing a type
  conversion that leaks a value in the error text). Reach for this when
  output is suppressed but verbose errors are not.
- **No visible output at all** → branch 2.

**2 — With no output, does the response still change based on your query?**

- **Page differs on true vs. false** (content, HTTP status, redirect,
  length) → boolean-based blind. Ask the DB yes/no questions and read the
  answer off the page's behaviour, one bit at a time.
- **Response byte-identical regardless** → branch 3.

**3 — No output, no content difference. Anything left to observe?**

- **Time** → time-based blind. Make the DB conditionally *sleep*;
  response latency becomes the channel. Slower than boolean, so it is a
  fallback rather than a first choice.
- **Nothing observable in-band** → branch 4.

**4 — The app gives you nothing observable. Can the DB reach out?**

- **Out-of-band (OAST)** → make the DB initiate an external interaction
  (DNS lookup, HTTP request) to a server you control, carrying the stolen
  data in the hostname. Burp Collaborator is the classic tool. Reach for
  this when the injection sits where results never return to you (an
  async or background query), when everything in-band is blocked, or when
  even timing is unreliable.

![Decision tree: confirm the injection, then escalate down by what you can observe — rendered output to UNION-based, verbose errors to error-based, a true/false difference to boolean blind, observable timing to time-based blind, and nothing in-band to out-of-band OAST. Cost and noise rise as you descend.](/static/img/sqli-decision-tree.png)

## Why not just always use the fastest

**Why not always UNION?** It requires results rendered in the response
*and* a column count and types you can match against the original query.
If either precondition fails it is off the table. Naming the
*preconditions* is what separates a senior answer from naming the
technique.

**Why is time-based a last resort among the blind techniques?** It is slow
— every bit costs a real delay, so a few seconds × hundreds of requests to
extract one string — and the signal is noisy. Network jitter, server load,
and WAFs that kill long-running queries all corrupt it. Boolean is faster
and cleaner when available; drop to timing only when boolean gives you no
observable difference.

**When does error-based beat UNION even when both are possible?** When the
number of retrievable columns is restrictive, or when results are rendered
but truncated or reformatted in a way that mangles UNION output — error
messages can give cleaner single-value extraction. Also for fast
fingerprinting: one crafted error reveals version and DB type instantly.

## Worked examples

Reasoning, not syntax — which technique, and why that one given what is
observable.

**A. Search parameter; results render; a single quote returns a 500 with a
verbose stack trace containing the SQL query.**

Two viable paths, and that is the point. Output *is* rendered, so branch 1
is open: **UNION-based** is the first choice — it is the highest branch and
the fastest extraction. **Error-based** is also available, since errors are
verbose. Take UNION, and keep error-based in reserve for two cases: if the
column count or types cannot be matched, UNION is foreclosed and
error-based becomes the path; and regardless, one crafted error is the
quickest way to fingerprint DB type and version before committing to a
UNION payload.

**B. "Track my order" takes an order ID. Valid IDs show status, invalid
show "order not found". A quote produces "order not found" rather than an
error. No query results beyond the status text are ever shown.**

**Boolean-based blind.** Work down the ladder: no query output is
rendered, so UNION is out. Errors are suppressed — the quote yields the
generic "not found" rather than a stack trace — so error-based is out. But
the response is *not* constant: a valid ID and an invalid one produce
visibly different pages. That difference is a true/false oracle, which is
exactly what boolean blind needs. Inject a condition and read the answer
off which of the two responses comes back, one bit at a time. There is no
need to drop to timing, because a cleaner and faster signal is available
one rung up.

**C. The app logs your User-Agent to a database for analytics. Nothing
from that log is ever displayed anywhere. You suspect it is injectable.**

**Out-of-band (OAST)**, and it is essentially the only reliable option.
Nothing from the log is rendered, so UNION is out. No errors surface to
you, so error-based is out. The response does not vary with the injected
content — the page you get back is unrelated to the log write — so there
is no boolean oracle. Timing is the interesting case: it *might* work if
the insert happens synchronously inside your request, but analytics writes
are commonly deferred to a queue or background worker, in which case the
latency never reaches your response and the signal is unattributable. That
leaves making the database itself reach outward: a DNS or HTTP callback to
a host you control, with the data in the hostname. It is the technique for
injection points whose results never return to you by any in-band path.

