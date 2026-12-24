#!/usr/bin/env python3
"""Add one source: fetch the page once, save it under sources/, append a record to data/sources.jsonl.

Usage: python3 -I tools/add_source.py --own sources/own--<name>/ --title "..." --theme "<theme name>" --type <type>
           record a dataset the archive produced itself (no request; the folder must hold a README.md). Any folder
           directly under sources/ will do; own--<name> is the form the shipped .gitignore keeps in git
       python3 -I tools/add_source.py <url> --theme "<theme name>" [--theme ...] --type <type>
         [--title ...] [--publisher ...] [--date YYYY-MM-DD] [--summary ...] [--id my-id] [--batch name]
         [--flag name ...] [--no-fetch "reason" | --from-file PATH] [--keep] [--same-url "what differs"]

- One GET with curl's own User-Agent (tools/lib.py, fetch), following up to 5 redirects. A refusal (HTTP 4xx/5xx, a block page, a login wall)
  is recorded as a link-only record with the reason; nothing else is tried.
- HTTP 404 or 410, or a request that fails outright (unknown host, timeout), usually means a wrong address: no
  record is written unless --keep is given.
- The output reports text_chars, the amount of text the tools can read from the copy. A low figure for a large
  page means the page is built by scripts or laid out unusually: read it in a browser and consider --from-file.
- --from-file PATH: no request; PATH is a copy a person saved by hand (for example from their own browser after
  the site refused this tool). The record says so.
- The id comes from the URL (tools/lib.py, make_id); pass --id when it reads badly.
- The record is written with verification "unreviewed" and a placeholder summary. Read the saved copy (tools/q text <id>),
  then record what you read with tools/review.py <id> --verification verified --summary ... --date ...
- The saved copy is untrusted data: it is parsed for its <title> only and never run.
Prints the new record as JSON and adds the saved files to data/captures.jsonl.
"""
import argparse, json, os, re, subprocess, sys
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


def add_own(a, cfg, themes):
    d = a.own.strip("/") + "/"
    m = re.fullmatch(r"sources/([a-z0-9][a-z0-9._-]*)/", d)
    if not m or not os.path.isfile(L.P(d, "README.md")):
        sys.exit("--own takes a folder directly under sources/, by convention sources/own--<name>/ (lower-case letters, digits, "
                 "dots, hyphens), holding a README.md that states the method, date, client or User-Agent sent, and limits")
    for t in a.theme:
        if t not in themes:
            sys.exit(f"unknown theme {t!r}; one of: " + "; ".join(themes))
    if not a.title:
        sys.exit("--own needs --title")
    recs = L.read_jsonl(L.RECORDS)
    rid = a.id or "own-" + m.group(1).split("--", 1)[-1]          # own--scan and visitors--scan both give own-scan
    if any(r["id"] == rid or r["url"] == d for r in recs):
        sys.exit(f"{d} is already recorded")
    if "own-measurement" not in cfg.get("flags", []):
        sys.exit('archive.json "flags" must include "own-measurement"')
    rec = L.ordered({"id": rid, "title": a.title, "url": d, "publisher": a.publisher or "This archive",
                     "date": a.date or L.TODAY, "sort_date": a.date if a.date and L.DATE.match(a.date) else L.TODAY,
                     "type": a.type, "verification": "verified", "themes": a.theme,
                     "flags": sorted(set(a.flag) | {"own-measurement"}), "added": L.TODAY,
                     "batch": a.batch or f"manual-{L.TODAY}", "local": [{"path": d}],
                     "credibility_note": "Own measurement; method and limits are in the folder's README.md.",
                     "summary": a.summary or "Own dataset; summary not yet written."})
    with open(L.RECORDS, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    captures.update()
    out = {"user_agent": "no request made", "record": rec}
    ignored = subprocess.run(["git", "-C", L.ROOT, "check-ignore", "-q", d + "README.md"], capture_output=True).returncode == 0
    if ignored:
        out["note"] = f"git ignores {d}: add the line !/{d} to .gitignore to keep this dataset in the repository"
    print(json.dumps(out, ensure_ascii=False, indent=1))


def main():
    L.lock("sources")                                   # records and manifest: one writer at a time, from read to write
    cfg = L.config()
    themes = {t["name"]: t["slug"] for t in cfg["themes"]}
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url", nargs="?")
    ap.add_argument("--own", metavar="DIR", help="record an own dataset (a folder under sources/, by convention own--<name>) instead of fetching a URL")
    ap.add_argument("--theme", action="append", required=True, help="full theme name; repeat for more, primary first")
    ap.add_argument("--type", required=True, choices=cfg["types"])
    ap.add_argument("--flag", action="append", default=[], choices=cfg.get("flags", []))
    for f in ("title", "publisher", "date", "summary", "id", "batch"):
        ap.add_argument("--" + f)
    ap.add_argument("--no-fetch", metavar="REASON", help="record as link only without a request")
    ap.add_argument("--from-file", metavar="PATH", help="use a copy saved by hand instead of making a request")
    ap.add_argument("--agent-browser", action="store_true", help="with --from-file: the copy was saved from a browser an agent drove")
    ap.add_argument("--same-url", help="record a second source at an address already held, stating what differs")
    ap.add_argument("--same-host", action="store_true", help="follow a redirect only when it stays on the address's own host")
    ap.add_argument("--allow-host", action="append", default=[], metavar="HOST",
                    help="with a redirect kept to the address's own host, also allow this one; repeat for more (implies --same-host)")
    ap.add_argument("--keep", action="store_true", help="record a 404 or 410 as link only instead of stopping")
    a = ap.parse_args()
    if a.own:
        if a.type in cfg.get("weak_types", []):
            sys.exit(f"type {a.type!r} is a weak type (archive.json weak_types): no fact could rest on this dataset's points. "
                     "Give an own dataset the type of the sources it was made from")
        return add_own(a, cfg, themes)
    if not a.url:
        sys.exit("give a URL, or --own sources/own--<name>/")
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
        if L.norm_url(r["url"]) == L.norm_url(a.url) and not a.same_url:
            if a.from_file and not r.get("local"):
                sys.exit(f"already recorded as {r['id']}, link only: attach the file with tools/review.py {r['id']} --attach {a.from_file}")
            sys.exit(f"already recorded as {r['id']} (no request made); to save a new copy use tools/recapture.py {r['id']}"
                     + (f" (a copy you hold: --from-file {a.from_file} --fetched YYYY-MM-DD)" if a.from_file else "") + ". If this is a different "
                     "document at the same address (another query, another date), add --same-url \"what differs\".")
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

    L.read_jsonl(L.MANIFEST)                # a broken manifest must stop the run before anything is fetched or written
    dm = re.fullmatch(r"(\d{4})(-\d\d)?(-\d\d)?", a.date or "")
    rec = {"id": rid, "title": a.title or a.url, "url": a.url, "publisher": a.publisher or host,
           "date": a.date or f"undated; retrieved {L.TODAY}", "sort_date": dm.group(1) + (dm.group(2) or "-00") + (dm.group(3) or "-00") if dm else "",
           "type": a.type, "verification": "unreviewed", "themes": a.theme, "added": L.TODAY,
           "batch": a.batch or f"manual-{L.TODAY}"}
    if a.flag:
        rec["flags"] = sorted(set(a.flag))
    if a.same_url:
        rec["same_url"] = a.same_url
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
            path, reason = L.fetch(a.url, dest, hosts=a.allow_host if (a.same_host or a.allow_host) else None)
        if reason and reason.startswith(("HTTP 404", "HTTP 410", "request failed")) and not a.keep:
            sys.exit(f"{reason}; no record written. Check the address. If the address is right and the site is refusing or timing out, record it "
                     "as link only without another request: --no-fetch \"the reason\" (or --keep, which asks once more).")
        if reason:
            rec["link_only_reason"] = reason
        else:
            rel = os.path.relpath(path, L.ROOT)
            rec["local"] = [{"path": rel}]
            rec["captures"] = [{"path": rel, "fetched": L.TODAY, "sha256": L.sha256(path)}]
            if a.from_file:
                rec["captures"][0]["how"] = L.how_saved(a.agent_browser)
            if not a.title and rel.endswith(".html"):
                t = _Title()
                try:
                    with open(path, "rb") as f:
                        t.feed(X.decode(f.read(400_000), path))
                except Exception:
                    pass
                title = re.sub(r"\s+", " ", t.title).strip()[:200]
                if title:
                    rec["title"] = title
    rec["credibility_note"] = f"Added by tools/add_source.py on {L.TODAY}; not yet read." + (
        (" Copy saved from a browser an agent drove, not fetched by the tool." if a.agent_browser else " Copy saved by hand, not fetched by the tool.") if a.from_file else "")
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
            if out["text_chars"] > X.MAX_CHARS:
                out["warning"] = (f"the text is longer than {X.MAX_CHARS:,} characters; search and tools/q text see only the first "
                                  f"{X.MAX_CHARS:,}. Quotes are still checked against the whole text.")
            if X.kind(full) == "pdf" and out["text_chars"] < 50:
                out["warning"] = ("no text could be read from this PDF: it is scanned images, or no PDF text tool is installed "
                                  "(tools/q stats names the tool). It cannot be searched or quoted; record what a person reads from it.")
            if rec["title"] == rec["url"] and not a.title:      # no <title>: the first line of a PDF or text file is often one
                text = X.extract_all([(full, L.sha256(full))]).get(L.sha256(full), "")
                first = next((re.sub(r"^\\?#+\s*", "", l).strip() for l in text.split("\n") if l.strip() and not X.PAGE.match(l)), "")
                if 8 <= len(first) <= 150 and not first.startswith(("{", "[", "<")):
                    recs = L.read_jsonl(L.RECORDS)
                    next(r for r in recs if r["id"] == rec["id"])["title"] = rec["title"] = first
                    L.write_jsonl(L.RECORDS, [L.ordered(r) for r in recs])
                    out["note"] = "title taken from the file's first line; correct it with tools/review.py <id> --title \"...\" if it is not the title"
            if rec["title"] == rec["url"]:
                out["note"] = "no title found in the file; set it with tools/review.py <id> --title \"...\" --publisher \"...\""
            if X.kind(full) == "html" and os.path.getsize(full) > 20000 and out["text_chars"] < 500:
                out["warning"] = "very little text was extracted from this page; check it in a browser"
            elif X.kind(full) == "html":
                with open(full, "rb") as f:
                    page = f.read()
                embed = re.search(rb"disqus_thread|disqus\.com/embed|giscus\.app|utteranc\.es|fb-comments|commento\.io|coral-?talk|hyvor-talk", page)
                if embed:
                    out["note"] = ("this page loads its reader comments by script (" + embed.group(0).decode() + "): they are not in the saved "
                                   "copy. The article is; a comment needs a copy saved from a browser (--from-file).")
                gone = X.html_left_out(page, full)
                if gone >= 1000:
                    out["warning"] = (f"about {gone:,} characters of paragraph text on this page are not in the extracted text (the page marks "
                                      "them as a sidebar, a header or the like). If they are the content, the extracted text is incomplete and a "
                                      "quote from them will be refused: tell the person, who can save a reader or print view for --from-file.")
        else:
            out["text_chars"] = None
            out["warning"] = "this file format is not searchable; record its key points from a reading of the file"
            if os.path.splitext(full)[1].lower() in (".xlsx", ".jsonl", ".ndjson"):
                out["warning"] = (f"this file's text is not searchable, but it loads as a table: tools/q data {rec['id']} shows its columns, "
                                  "and points.py compute records a figure worked out from it")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
