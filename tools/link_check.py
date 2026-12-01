#!/usr/bin/env python3
"""Check whether source URLs still answer. Run on request only; it makes one request per source.

Usage: python3 -I tools/link_check.py [--all] [--limit N] [--id <id> ...]
Default: only records with no saved copy (a dead link there loses the source). --all checks every record.

- One HEAD request per URL with curl's own User-Agent, 20 s timeout, at least 2 s between requests to one host.
- 404 and 410 are reported as gone; connection failures as unreachable; 401, 403 and 429 as refused (the page may
  be fine for a browser; nothing else is tried). Other codes are listed as they come.
Writes notes/link-check-YYYY-MM-DD.md and prints a one-line tally.
"""
import argparse, os, subprocess, sys, time
from collections import Counter
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

ap = argparse.ArgumentParser()
ap.add_argument("--all", action="store_true")
ap.add_argument("--limit", type=int)
ap.add_argument("--id", action="append")
a = ap.parse_args()
recs = L.read_jsonl(L.RECORDS)
todo = [r for r in recs if not L.is_own(r) and (r["id"] in a.id if a.id else (a.all or not r.get("local")))]
todo = todo[:a.limit] if a.limit else todo
ua = "curl/" + L.curl_version()
last, rows = {}, []
for r in todo:
    host = urlparse(r["url"]).hostname or ""
    wait = 2 - (time.time() - last.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    p = subprocess.run(["curl", "-sS", "-I", "-L", "--max-redirs", "5", "--max-time", "20", "--proto", "=http,https",
                        "-o", os.devnull, "-w", "%{http_code}", "--", r["url"]], capture_output=True, text=True)
    last[host] = time.time()
    code = p.stdout.strip() if p.returncode == 0 else "000"
    state = ("ok" if code.startswith("2") else "gone" if code in ("404", "410") else
             "refused" if code in ("401", "403", "429") else "unreachable" if code == "000" else "other")
    rows.append((state, code, r["id"], "yes" if r.get("local") else "no", r["url"]))
tally = Counter(s for s, *_ in rows)
out = L.P("notes", f"link-check-{L.TODAY}.md")
with open(out, "w", encoding="utf-8") as f:
    f.write(f"# Link check, {L.TODAY}\n\n{len(rows)} source URLs, one HEAD request each, User-Agent `{ua}`. "
            "A refusal says only that this client was refused. Results: "
            + "; ".join(f"{k} {v}" for k, v in sorted(tally.items()))
            + ".\n\n| Result | HTTP | Source id | Saved copy | URL |\n|---|---|---|---|---|\n")
    for s, code, rid, has, url in sorted(rows):
        if s != "ok":
            f.write(f"| {s} | {code} | {rid} | {has} | <{url}> |\n")
print(f"link check: {len(rows)} checked with {ua} | " + " | ".join(f"{k} {v}" for k, v in sorted(tally.items()))
      + f" | {os.path.relpath(out, L.ROOT)}")
