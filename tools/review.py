#!/usr/bin/env python3
"""Edit one source record by id, instead of editing its line in data/sources.jsonl by hand.

Usage: python3 -I tools/review.py <id> [--verification verified|secondary|snippet|unreviewed] [--title ...]
         [--publisher ...] [--date "free text or YYYY-MM-DD"] [--sort-date YYYY-MM-DD] [--modified YYYY-MM-DD]
         [--summary ...] [--credibility-note ...] [--type T] [--theme NAME ...] [--flag NAME ...]
         [--attach PATH]
       python3 -I tools/review.py <id> --remove [--delete-files]

- Only the fields given change. --theme and --flag replace the whole list (first theme is primary).
- --date written YYYY, YYYY-MM or YYYY-MM-DD also sets sort_date (unknown parts as 00) unless --sort-date is given.
- --verification verified sets `checked` to today.
- --attach PATH: for a link-only record, store a copy a person saved by hand (for example from their own browser
  after the site refused the tools). The file is copied as bytes into sources/, the record gains `local` and a
  capture marked as saved by hand, and its link-only reason is removed. Add --agent-browser when an agent
  drove the browser: the capture then says so.
- --remove: take out a source added by mistake (a wrong address, the wrong page). Refused while a key point, fact
  or open question refers to it. The record and its rows in the capture manifest go; the saved files stay where
  they are unless --delete-files is given. A source that was right but is no longer wanted is better kept: its
  record is what stops it being added again.
Values are checked against archive.json. Prints the updated record as JSON.
"""
import argparse, json, os, re, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import captures


def remove(r, recs, delete_files):
    rid = r["id"]
    used = [p["id"] for p in L.read_jsonl(L.POINTS) if p.get("source_id") == rid]
    used += [p["id"] for p in L.read_jsonl(L.POINTS) if p.get("source_id") != rid and p.get("status") != "rejected"       # its query reads a file of this source
             and any(i.get("source") == rid for k in ("inputs", "check_inputs") for i in (p.get("compute") or {}).get(k) or [])]
    used += [f["id"] for f in L.read_jsonl(L.FACTS) if rid in f.get("source_ids", [])]
    used += [q["id"] for q in L.read_jsonl(L.QUESTIONS) if rid in q.get("source_ids", [])]
    if used:
        sys.exit(f"{rid} is referred to by {', '.join(used[:12])}{' and more' if len(used) > 12 else ''}. Withdraw or repoint those "
                 "first (points.py withdraw; a fact's source_ids; a question's sources), or keep the record")
    top = lambda x: {"/".join(i["path"].split("/")[:2]) for i in x.get("local", []) + x.get("captures", []) if i["path"].startswith("sources/")}
    mine = top(r)
    shared = {d for x in recs if x is not r for d in top(x)} & mine
    L.write_jsonl(L.RECORDS, [L.ordered(x) for x in recs if x is not r])
    gone = sorted(mine - shared)
    L.write_jsonl(L.MANIFEST, [e for e in L.read_jsonl(L.MANIFEST) if not any(e["path"].startswith(d + "/") for d in gone)])
    deleted = []
    for d in gone:
        full = L.P(d)
        if delete_files and os.path.isdir(full) and os.path.realpath(full).startswith(os.path.realpath(L.P("sources")) + os.sep):
            shutil.rmtree(full)
            deleted.append(d)
    print(json.dumps({"removed": rid, "manifest_rows_dropped_for": gone, "files_deleted": deleted,
                      "files_left_in_place": [d for d in gone if d not in deleted and os.path.isdir(L.P(d))],
                      "folder_shared_with_another_record": sorted(shared),
                      "next": "run tools/check.sh before committing: it rebuilds the index without this record"},
                     ensure_ascii=False, indent=1))


def main():
    L.lock("sources")                                   # records and manifest: one writer at a time, from read to write
    cfg = L.config()
    themes = {t["name"]: t["slug"] for t in cfg["themes"]}
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id")
    ap.add_argument("--verification", choices=L.VERIFICATION)
    ap.add_argument("--type", choices=cfg["types"])
    ap.add_argument("--agent-browser", action="store_true", help="with --attach: the copy was saved from a browser an agent drove, not by a person")
    for f in ("title", "publisher", "date", "sort-date", "modified", "summary", "credibility-note", "attach"):
        ap.add_argument("--" + f)
    ap.add_argument("--theme", action="append")
    ap.add_argument("--flag", action="append", choices=cfg.get("flags", []))
    ap.add_argument("--remove", action="store_true", help="take out a source added by mistake")
    ap.add_argument("--delete-files", action="store_true", help="with --remove: also delete its folder under sources/")
    a = ap.parse_args()
    recs = L.read_jsonl(L.RECORDS)
    r = next((x for x in recs if x["id"] == a.id), None)
    if not r:
        sys.exit(f"no record {a.id!r}")
    if a.remove:
        return remove(r, recs, a.delete_files)
    if a.delete_files:
        sys.exit("--delete-files goes with --remove")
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
                                             "how": L.how_saved(a.agent_browser)})
        r.pop("link_only_reason", None)
    L.write_jsonl(L.RECORDS, [L.ordered(x) for x in recs])
    if a.attach:
        captures.update()
    print(json.dumps(L.ordered(r), ensure_ascii=False, indent=1))
    if a.attach:                            # as tools/add_source.py reports: how much of the copy the tools can read
        import extract_text as X
        full = L.P(r["local"][0]["path"])
        if not X.kind(full):
            print("warning: this file format is not searchable (saved as " + os.path.basename(full) + "); a web page is best saved as "
                  "a single .html or .pdf file. Record its key points from a reading of the file.", file=sys.stderr)
        else:
            n = len(X.extract_all([(full, L.sha256(full))]).get(L.sha256(full), ""))
            print(f"text_chars: {n}" + ("; warning: almost no text could be read from this copy: check it, or save a print or reader view"
                                        if n < 200 else ""), file=sys.stderr)


if __name__ == "__main__":
    main()
