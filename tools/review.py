#!/usr/bin/env python3
"""Edit one source record by id, instead of editing its line in data/sources.jsonl by hand.

Usage: python3 -I tools/review.py <id> [--verification verified|secondary|snippet|unreviewed] [--title ...]
         [--publisher ...] [--date "free text or YYYY-MM-DD"] [--sort-date YYYY-MM-DD] [--modified YYYY-MM-DD]
         [--summary ...] [--credibility-note ...] [--type T] [--theme NAME ...] [--flag NAME ...]
         [--attach PATH]

- Only the fields given change. --theme and --flag replace the whole list (first theme is primary).
- --date written YYYY, YYYY-MM or YYYY-MM-DD also sets sort_date (unknown parts as 00) unless --sort-date is given.
- --verification verified sets `checked` to today.
- --attach PATH: for a link-only record, store a copy a person saved by hand (for example from their own browser
  after the site refused the tools). The file is copied as bytes into sources/, the record gains `local` and a
  capture marked as saved by hand, and its link-only reason is removed.
Values are checked against archive.json. Prints the updated record as JSON.
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import captures


def main():
    cfg = L.config()
    themes = {t["name"]: t["slug"] for t in cfg["themes"]}
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id")
    ap.add_argument("--verification", choices=L.VERIFICATION)
    ap.add_argument("--type", choices=cfg["types"])
    for f in ("title", "publisher", "date", "sort-date", "modified", "summary", "credibility-note", "attach"):
        ap.add_argument("--" + f)
    ap.add_argument("--theme", action="append")
    ap.add_argument("--flag", action="append", choices=cfg.get("flags", []))
    a = ap.parse_args()
    recs = L.read_jsonl(L.RECORDS)
    r = next((x for x in recs if x["id"] == a.id), None)
    if not r:
        sys.exit(f"no record {a.id!r}")
    for t in a.theme or []:
        if t not in themes:
            sys.exit(f"unknown theme {t!r}; one of: " + "; ".join(themes))
    for k in ("sort_date", "modified"):
        v = getattr(a, k)
        if v and not L.DATE.match(v):
            sys.exit(f"--{k.replace('_', '-')} must be YYYY-MM-DD")
    for k in ("title", "publisher", "date", "sort_date", "modified", "summary", "credibility_note", "type",
              "verification"):
        v = getattr(a, k)
        if v is not None:
            r[k] = v
    m = re.fullmatch(r"(\d{4})(-\d\d)?(-\d\d)?", a.date or "")
    if m and not a.sort_date:                           # 2019 and 2019-07 sort as 2019-00-00 and 2019-07-00
        r["sort_date"] = m.group(1) + (m.group(2) or "-00") + (m.group(3) or "-00")
    if a.theme:
        r["themes"] = list(dict.fromkeys(a.theme))
    if a.flag:
        r["flags"] = sorted(set(a.flag))
    if a.verification == "verified":
        r["checked"] = L.TODAY
    if a.attach:
        if r.get("local"):
            sys.exit("this record already has a saved copy; --attach is for link-only records")
        if not os.path.isfile(a.attach):
            sys.exit(f"no file {a.attach!r}")
        dest = L.P("sources", f"{themes[r['themes'][0]]}--{r['id']}")
        if os.path.exists(dest):
            sys.exit(f"{os.path.relpath(dest, L.ROOT)} already exists")
        rel = os.path.relpath(L.copy_in(a.attach, dest), L.ROOT)
        r["local"] = [{"path": rel}]
        r.setdefault("captures", []).append({"path": rel, "fetched": L.TODAY, "sha256": L.sha256(L.P(rel)),
                                             "how": "saved by hand; not fetched by this tool"})
        r.pop("link_only_reason", None)
    L.write_jsonl(L.RECORDS, [L.ordered(x) for x in recs])
    if a.attach:
        captures.update()
    print(json.dumps(L.ordered(r), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
