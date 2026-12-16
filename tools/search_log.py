#!/usr/bin/env python3
"""A record of what was looked for and where, so that "none found" can be checked like any other claim.

Usage: python3 -I tools/search_log.py new <name> --question "What was looked for."
           start a log: sources/own--search-<name>/ with README.md (method, limits: edit it) and searches.csv
       python3 -I tools/search_log.py add <name> --where "the agency's site search" --query "words used"
                                      [--results N --relevant N] [--url URL [--fetch]] [--saved FILE] [--note "..."]
           append one search. --results is how many hits it listed, --relevant how many were what the question asks
           for (0 for a search that found nothing): give them for what you saw. --fetch saves the results page at
           --url with one request, curl's own User-Agent; --saved copies in a page a person saved by hand. With
           either, the counts may be left out until the saved page is read (then: set). A fetch that is refused
           writes no row unless the counts are given, because nothing was seen; with counts, the row says so.
       python3 -I tools/search_log.py set <name> <n> --results N --relevant N [--note "..."]
           fill in or correct the counts of search n after reading its saved page
       python3 -I tools/search_log.py show <name>
       python3 -I tools/search_log.py register <name> --theme "<theme name>" --type <type> [--title "..."]
           record the log as an own dataset (tools/add_source.py --own); do this once it holds the searches

An absence is then a computed point over the log, checked by someone else with their own query:
    python3 -I tools/points.py compute own-search-<name> --file searches.csv --point "On <date>, N searches of <where>
        for <what> listed no <thing>." --sql "SELECT count(*) AS searches, sum(relevant) AS relevant FROM t"
Rules: say where and with what words, never "nowhere" or "does not exist"; one row per search actually run, the ones
that found something included; a search run in a browser or a tool the archive cannot rerun is still a row, with the
saved page or a note saying what was seen. Rows added after `register` change a recorded file: run
`python3 -I tools/captures.py update --accept-changes`, and recompute any point over the log.
"""
import argparse, csv, json, os, re, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

FIELDS = ["n", "date", "where", "query", "url", "results", "relevant", "saved_file", "note"]
README = """# Search log: {question}

Question: {question}

Method: each row of `searches.csv` is one search that was run: where, the words used, how many results it listed
(`results`) and how many of them were what the question asks for (`relevant`). Saved result pages are beside it.

Limits (edit this): a search covers only the place and words named, on the day it was run. It does not show that the
thing does not exist. Say which obvious places were not searched.
"""


def folder(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        sys.exit("the name is lower-case letters, digits and hyphens")
    return L.P("sources", "own--search-" + name)


def rows(d):
    path = os.path.join(d, "searches.csv")
    if not os.path.isfile(path):
        sys.exit(f"no log at {os.path.relpath(d, L.ROOT)}: start it with search_log.py new")
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(d, data):
    with open(os.path.join(d, "searches.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(data)


def cmd_new(a):
    d = folder(a.name)
    if os.path.exists(d):
        sys.exit(f"{os.path.relpath(d, L.ROOT)} already exists")
    os.makedirs(d)
    with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
        f.write(README.format(question=a.question.strip()))
    write(d, [])
    print(json.dumps({"log": os.path.relpath(d, L.ROOT) + "/", "next": f"search_log.py add {a.name} --where ... --query ... --results N --relevant N"}, indent=1))


def cmd_add(a):
    L.lock("search-" + a.name)
    d = folder(a.name)
    data = rows(d)
    seen = a.results is not None and a.relevant is not None
    if (a.results is None) != (a.relevant is None):
        sys.exit("give both --results and --relevant, or neither")
    if not seen and not (a.fetch or a.saved):
        sys.exit("give --results and --relevant: they may be left out only with --fetch or --saved, until the saved page is read")
    if seen and a.relevant > a.results:
        sys.exit("--relevant cannot be more than --results")
    n = len(data) + 1
    row = dict(n=n, date=L.TODAY, where=a.where.strip(), query=a.query.strip(), url=a.url or "", results=a.results if seen else "",
               relevant=a.relevant if seen else "", saved_file="", note=(a.note or "").strip())
    if a.fetch and a.saved:
        sys.exit("give --fetch or --saved, not both")
    if a.fetch:
        if not a.url:
            sys.exit("--fetch needs --url")
        path, reason = L.fetch(a.url, d, f"search-{n:02d}")
        os.makedirs(d, exist_ok=True)                    # fetch removes a folder it leaves empty; this one holds the log
        if path:
            row["saved_file"] = os.path.basename(path)
        elif not seen:
            sys.exit(f"nothing recorded: results page not saved: {reason}. Nothing was seen, so this is not a search that found "
                     "nothing. If the results were seen another way, add the row with --results and --relevant and a --note "
                     "saying how, or with --saved FILE")
        else:
            row["note"] = "; ".join(x for x in (row["note"], "results page not saved: " + reason) if x)
    elif a.saved:
        ext = os.path.splitext(a.saved)[1].lower()
        if not os.path.isfile(a.saved) or os.path.getsize(a.saved) == 0 or ext in L.SCRIPTS:
            sys.exit("--saved takes a page saved by hand: a file that exists, is not empty and is not a script")
        row["saved_file"] = f"search-{n:02d}{ext or '.html'}"
        shutil.copyfile(a.saved, os.path.join(d, row["saved_file"]))
        row["note"] = "; ".join(x for x in (row["note"], "results page saved by hand") if x)
    write(d, data + [row])
    out = {"row": row, "searches": n, "relevant_in_all": sum(int(r["relevant"] or 0) for r in data) + (a.relevant or 0)}
    if not seen:
        out["next"] = (f"read {row['saved_file']}, then: search_log.py set {a.name} {n} --results N --relevant N "
                       "(register refuses a log with counts missing)")
    rid = "own-search-" + a.name
    if any(r["id"] == rid for r in L.read_jsonl(L.RECORDS)):
        out["note"] = ("this log is already recorded: run python3 -I tools/captures.py update --accept-changes, "
                       "and recompute any point over it (tools/points.py recompute)")
    print(json.dumps(out, ensure_ascii=False, indent=1))


def uncounted(data):
    return [r["n"] for r in data if r["results"] == "" or r["relevant"] == ""]


def cmd_set(a):
    L.lock("search-" + a.name)
    d = folder(a.name)
    data = rows(d)
    row = next((r for r in data if r["n"] == str(a.n)), None)
    if not row:
        sys.exit(f"no search {a.n} in this log")
    if a.relevant > a.results:
        sys.exit("--relevant cannot be more than --results")
    row.update(results=a.results, relevant=a.relevant)
    if a.note:
        row["note"] = "; ".join(x for x in (row["note"], a.note.strip()) if x)
    write(d, data)
    out = {"row": row}
    if any(r["id"] == "own-search-" + a.name for r in L.read_jsonl(L.RECORDS)):
        out["note"] = ("this log is already recorded: run python3 -I tools/captures.py update --accept-changes, "
                       "and recompute any point over it (tools/points.py recompute)")
    print(json.dumps(out, ensure_ascii=False, indent=1))


def cmd_show(a):
    data = rows(folder(a.name))
    for r in data:
        counts = f"results {r['results']}, relevant {r['relevant']}" if r["n"] not in uncounted(data) else "counts not filled in"
        print(f"{r['n']}. {r['date']} | {r['where']} | {r['query']} | {counts}"
              + (f" | {r['saved_file']}" if r["saved_file"] else "") + (f" | {r['note']}" if r["note"] else ""))
    print(f"SEARCHES: {len(data)} (relevant results {sum(int(r['relevant'] or 0) for r in data)})"
          + (f"; counts missing for {', '.join(uncounted(data))}" if uncounted(data) else ""))


def cmd_register(a):
    d = folder(a.name)
    data = rows(d)
    if not data:
        sys.exit("the log holds no search yet")
    if uncounted(data):
        sys.exit(f"search {', '.join(uncounted(data))} has no counts: read its saved page, then "
                 f"search_log.py set {a.name} <n> --results N --relevant N")
    if "(edit this)" in open(os.path.join(d, "README.md"), encoding="utf-8").read():
        sys.exit("not recorded: read the README's Limits paragraph, add what this search did not cover, and remove the mark "
                 "\"(edit this)\". The record's copy of the README is taken when the log is registered")
    title = a.title or "Search log: " + open(os.path.join(d, "README.md"), encoding="utf-8").readline().split(":", 1)[-1].strip()
    cmd = [sys.executable, "-I", os.path.join(L.TOOLS, "add_source.py"), "--own", os.path.relpath(d, L.ROOT) + "/",
           "--title", title, "--theme", a.theme, "--type", a.type, "--date", max(r["date"] for r in data)] + (["--summary", a.summary] if a.summary else [])
    p = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, PROJECT_ROOT=L.ROOT))
    sys.stdout.write(p.stdout)
    sys.stderr.write(p.stderr)
    sys.exit(p.returncode)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("new")
    s.add_argument("name")
    s.add_argument("--question", required=True)
    s = sub.add_parser("add")
    s.add_argument("name")
    s.add_argument("--where", required=True)
    s.add_argument("--query", required=True)
    s.add_argument("--results", type=int)
    s.add_argument("--relevant", type=int)
    s.add_argument("--url")
    s.add_argument("--fetch", action="store_true")
    s.add_argument("--saved")
    s.add_argument("--note")
    s = sub.add_parser("set")
    s.add_argument("name")
    s.add_argument("n", type=int)
    s.add_argument("--results", type=int, required=True)
    s.add_argument("--relevant", type=int, required=True)
    s.add_argument("--note")
    s = sub.add_parser("show")
    s.add_argument("name")
    s = sub.add_parser("register")
    s.add_argument("name")
    s.add_argument("--theme", required=True)
    s.add_argument("--type", required=True)
    s.add_argument("--summary", help="one or two sentences for the record: what was looked for, where, and the result")
    s.add_argument("--title")
    a = ap.parse_args()
    {"new": cmd_new, "add": cmd_add, "set": cmd_set, "show": cmd_show, "register": cmd_register}[a.cmd](a)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main()
