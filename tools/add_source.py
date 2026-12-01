#!/usr/bin/env python3
"""Add one source: fetch the page once, save it under sources/, append a record to data/sources.jsonl.

Usage: python3 -I tools/add_source.py <url> --theme "<theme name>" [--theme ...] --type <type>
         [--title ...] [--publisher ...] [--date YYYY-MM-DD] [--summary ...] [--id my-id] [--batch name]
         [--flag name ...] [--no-fetch "reason" | --from-file PATH] [--keep]

- One GET with curl's own User-Agent (tools/lib.py, fetch). A refusal (HTTP 4xx/5xx, a block page, a login wall)
  is recorded as a link-only record with the reason; nothing else is tried.
- HTTP 404 or 410, or a request that fails outright (unknown host, timeout), usually means a wrong address: no
  record is written unless --keep is given.
- The output reports text_chars, the amount of text the tools can read from the copy. A low figure for a large
  page means the page is built by scripts or laid out unusually: read it in a browser and consider --from-file.
- --from-file PATH: no request; PATH is a copy a person saved by hand (for example from their own browser after
  the site refused this tool). The record says so.
- The id comes from the URL (tools/lib.py, make_id); pass --id when it reads badly.
- The record is written with verification "unreviewed" and a placeholder summary. Read the saved copy, then edit
  the record's summary, credibility_note, date, sort_date and verification in data/sources.jsonl.
- The saved copy is untrusted data: it is parsed for its <title> only and never run.
Prints the new record as JSON and adds the saved files to data/captures.jsonl.
"""
import argparse, json, os, re, sys
from html.parser import HTMLParser
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import captures
import extract_text as X


class _Title(HTMLParser):
    def __init__(self):
        super().__init__()
        self.on, self.title = False, ""

    def handle_starttag(self, tag, attrs):
        self.on = tag == "title" and not self.title

    def handle_endtag(self, tag):
        if tag == "title":
            self.on = False

    def handle_data(self, data):
        if self.on:
            self.title += data


def main():
    cfg = L.config()
    themes = {t["name"]: t["slug"] for t in cfg["themes"]}
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--theme", action="append", required=True, help="full theme name; repeat for more, primary first")
    ap.add_argument("--type", required=True, choices=cfg["types"])
    ap.add_argument("--flag", action="append", default=[], choices=cfg.get("flags", []))
    for f in ("title", "publisher", "date", "summary", "id", "batch"):
        ap.add_argument("--" + f)
    ap.add_argument("--no-fetch", metavar="REASON", help="record as link only without a request")
    ap.add_argument("--from-file", metavar="PATH", help="use a copy saved by hand instead of making a request")
    ap.add_argument("--keep", action="store_true", help="record a 404 or 410 as link only instead of stopping")
    a = ap.parse_args()
    if a.no_fetch and a.from_file:
        sys.exit("use one of --no-fetch and --from-file")
    if a.from_file and not os.path.isfile(a.from_file):
        sys.exit(f"no file {a.from_file!r}")
    if not re.match(r"^https?://[^\s]+$", a.url):
        sys.exit("url must start with http:// or https://")
    for t in a.theme:
        if t not in themes:
            sys.exit(f"unknown theme {t!r}; one of: " + "; ".join(themes))
    recs = L.read_jsonl(L.RECORDS)
    for r in recs:
        if L.norm_url(r["url"]) == L.norm_url(a.url):
            sys.exit(f"already recorded as {r['id']}; to save a new copy use tools/recapture.py {r['id']}")
    u = urlparse(a.url)
    host = (u.hostname or "").removeprefix("www.")
    base = a.id or L.make_id(a.url)
    if not L.ID.match(base):
        sys.exit("id must be lower-case letters, digits, dots and hyphens")
    ids = {r["id"] for r in recs}
    rid, n = base, 2
    while rid in ids:
        if a.id:
            sys.exit(f"id {a.id!r} is taken")
        rid, n = f"{base}-{n}", n + 1

    dm = re.fullmatch(r"(\d{4})(-\d\d)?(-\d\d)?", a.date or "")
    rec = {"id": rid, "title": a.title or a.url, "url": a.url, "publisher": a.publisher or host,
           "date": a.date or f"undated; retrieved {L.TODAY}", "sort_date": dm.group(1) + (dm.group(2) or "-00") + (dm.group(3) or "-00") if dm else "",
           "type": a.type, "verification": "unreviewed", "themes": a.theme, "added": L.TODAY,
           "batch": a.batch or f"manual-{L.TODAY}"}
    if a.flag:
        rec["flags"] = sorted(set(a.flag))
    ua = None
    if a.no_fetch:
        rec["link_only_reason"] = a.no_fetch
    else:
        ua = f"curl/{L.curl_version()}"
        d = f"{themes[a.theme[0]]}--{rid}"
        dest = L.P("sources", d)
        if os.path.exists(dest):
            sys.exit(f"sources/{d} already exists")
        if a.from_file:
            ua, path, reason = None, L.copy_in(a.from_file, dest), None
        else:
            path, reason = L.fetch(a.url, dest)
        if reason and reason.startswith(("HTTP 404", "HTTP 410", "request failed")) and not a.keep:
            sys.exit(f"{reason}; no record written. Check the address, or rerun with --keep to record it as link only.")
        if reason:
            rec["link_only_reason"] = reason
        else:
            rel = os.path.relpath(path, L.ROOT)
            rec["local"] = [{"path": rel}]
            rec["captures"] = [{"path": rel, "fetched": L.TODAY, "sha256": L.sha256(path)}]
            if a.from_file:
                rec["captures"][0]["how"] = "saved by hand; not fetched by this tool"
            if not a.title and rel.endswith(".html"):
                t = _Title()
                try:
                    with open(path, "rb") as f:
                        t.feed(f.read(400_000).decode("utf-8", "replace"))
                except Exception:
                    pass
                title = re.sub(r"\s+", " ", t.title).strip()[:200]
                if title:
                    rec["title"] = title
    rec["credibility_note"] = f"Added by tools/add_source.py on {L.TODAY}; not yet read." + (
        " Copy saved by hand, not fetched by the tool." if a.from_file else "")
    rec["summary"] = a.summary or "Not yet read."
    rec = L.ordered(rec)
    with open(L.RECORDS, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    captures.update()
    out = {"user_agent": ua or "no request made", "record": rec}
    if rec.get("local"):
        full = L.P(rec["local"][0]["path"])
        if X.kind(full):
            out["text_chars"] = len(X.extract_all([(full, L.sha256(full))]).get(L.sha256(full), ""))
            if X.kind(full) == "html" and os.path.getsize(full) > 20000 and out["text_chars"] < 500:
                out["warning"] = "very little text was extracted from this page; check it in a browser"
        else:
            out["text_chars"] = None
            out["warning"] = "this file format is not searchable; record its key points from a reading of the file"
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
