#!/usr/bin/env python3
"""Validate data/sources.jsonl against archive.json. Prints one line per problem and "RECORD PROBLEMS: n".

Checks: required and known keys, controlled values (type, verification, theme, flag), date shapes, unique ids,
unique URLs (a record that states a `same_url` reason may share one), every local and capture path exists (on disk, or in data/captures.jsonl when the source directory
is not downloaded), and each record has exactly one of a local copy and a link-only reason.
Usage: python3 -I tools/check_records.py
"""
import os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

cfg = L.config()
THEMES = {t["name"] for t in cfg["themes"]}
saved = L.Saved()
problems = []
bad = lambda rid, msg: problems.append(f"{rid}: {msg}")
try:
    recs = L.read_jsonl(L.RECORDS)
    L.read_jsonl(L.MANIFEST)
except (Exception, SystemExit) as x:   # a malformed line stops every later step, so report it alone
    print(f"unreadable: {x}\nRECORD PROBLEMS: 1")
    sys.exit(1)
ids, urls = {}, {}
for n, r in enumerate(recs, 1):
    rid = r.get("id") or f"line {n}"
    for k in L.REQUIRED:
        if k not in r or (r[k] in ("", None, []) and k != "sort_date"):
            bad(rid, f"missing {k}")
    for k in r:
        if k not in L.REQUIRED and k not in L.OPTIONAL and k not in cfg.get("extra_fields", []):
            bad(rid, f"unknown key {k} (list it in archive.json extra_fields if the archive needs it)")
    if any(k not in r for k in L.REQUIRED):
        continue
    if not L.ID.match(rid):
        bad(rid, "id must be lower-case letters, digits, dots and hyphens")
    if rid in ids:
        bad(rid, f"duplicate id (lines {ids[rid]} and {n})")
    ids[rid] = n
    if r["type"] not in cfg["types"]:
        bad(rid, f"type {r['type']!r}")
    if r["verification"] not in L.VERIFICATION:
        bad(rid, f"verification {r['verification']!r}")
    if len(set(r["themes"])) != len(r["themes"]) or not set(r["themes"]) <= THEMES:
        bad(rid, f"themes {r['themes']!r}")
    if not set(r.get("flags", [])) <= set(cfg.get("flags", [])):
        bad(rid, f"flags {r.get('flags')!r}")
    if r["sort_date"] and not L.DATE.match(r["sort_date"]):
        bad(rid, f"sort_date {r['sort_date']!r} (use YYYY-MM-DD; 00 for an unknown month or day)")
    if L.is_own(r):                         # an own dataset is addressed by its folder, which must hold a README.md
        own = re.fullmatch(r"sources/[a-z0-9][a-z0-9._-]*/", r["url"])
        if not own or "own-measurement" not in r.get("flags", []) or [i.get("path") for i in r.get("local", [])] != [r["url"]]:
            bad(rid, f"url {r['url']!r}: use http(s), or for an own dataset its folder under sources/ (by convention sources/own--<name>/) "
                     "with the own-measurement flag and the same local path")
        elif os.path.isdir(L.P(r["url"])) and not os.path.isfile(L.P(r["url"], "README.md")):
            bad(rid, f"{r['url']} needs a README.md stating method, date and limits")
    if not r.get("same_url"):               # same_url: why this record shares its address (another query, another date)
        urls.setdefault(L.norm_url(r["url"]), []).append(rid)
    for k in ("added", "checked", "modified"):
        if r.get(k) and not L.DATE.match(r[k]):
            bad(rid, f"{k} {r[k]!r}")
    for p in [i.get("path", "") for i in r.get("local", [])] + [c.get("path", "") for c in r.get("captures", [])]:
        if not p.startswith("sources/") or ".." in p.split("/") or p.count("/") < 2:
            bad(rid, f"path must be inside a directory under sources/: {p!r}")
        elif not saved.exists(p):
            bad(rid, f"missing {p}")
    for c in r.get("captures", []):
        if not L.DATE.match(c.get("fetched", "")) or c["fetched"] > L.TODAY or not re.match(r"^[0-9a-f]{64}$", c.get("sha256", "")):
            bad(rid, f"capture needs fetched (YYYY-MM-DD, not after today) and sha256: {c.get('path')}")
    if bool(r.get("local")) == bool(r.get("link_only_reason")):
        bad(rid, "needs exactly one of local and link_only_reason")
for u, who in urls.items():
    if len(who) > 1:
        bad(who[0], f"URL shared with {', '.join(who[1:])}: {u} (merge them, or give all but one a same_url reason)")
for p in problems:
    print(p)
print(f"records {len(recs)}")
print(f"RECORD PROBLEMS: {len(problems)}")
sys.exit(1 if problems else 0)
