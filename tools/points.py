#!/usr/bin/env python3
"""Key points: what each source says, one statement at a time, each anchored to an exact quotation from the saved
copy. Stored in data/points.jsonl. Facts are points that passed an independent check and were promoted.

Usage: python3 -I tools/points.py add <source-id> --point "One statement." --quote "exact words from the copy"
                                      [--kind finding|number|date|definition|quotation|recommendation|limitation]
                                      [--by NAME]
       python3 -I tools/points.py review <point-id> --status checked|rejected --by NAME [--check "notes/x.md #3"]
       python3 -I tools/points.py check

Rules (add refuses, check reports):
- The quote must appear word for word in the extracted text of one of the source's saved copies. Matching ignores
  line breaks, runs of spaces and the difference between straight and curly quotation marks, nothing else.
  A quote is 12 to 600 characters: long enough to locate, short enough to stay a quotation.
- A point belongs to one source that has a saved copy. Link-only sources cannot carry points.
- status is extracted (default), checked or rejected. checked needs checked_by, and it must differ from
  extracted_by: the reader who checks a point is not the one who wrote it.
- When the copy is not downloaded, or no text could be extracted from it, the quote is reported as not
  checkable and does not fail the check.
Because the quote is tested against the saved copy on every check, a copy that is replaced or edited shows up as
a point whose quote is gone.
"""
import argparse, json, os, re, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import extract_text as X

KINDS = ("finding", "number", "date", "definition", "quotation", "recommendation", "limitation")
STATUS = ("extracted", "checked", "rejected")
ORDER = ("id", "source_id", "point", "quote", "kind", "status", "path", "where", "extracted_by", "checked_by",
         "check", "added")
_MAP = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                      "‑": "-", " ": " "})


def norm(s):
    s = X.PAGE.sub("\n", s)                              # "# Page N" lines are added by extraction, not by the source
    s = re.sub(r"(^|\n)#{1,6} ", r"\1", s)                # so are the hashes in front of a heading
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s).translate(_MAP)).strip()


def where(quote, raw):
    """The section (heading path or "Page N") whose text holds the quote; "" when it spans sections."""
    q = norm(quote)
    return next((h for h, body in X.md_sections(raw) if h and q in norm(body)), "")


def source_texts(rec, saved, raw=False):
    """{relative path: text} for the source's saved text-format files that are on disk and yield text; normalised
    for quote matching unless raw."""
    todo = []
    for i in rec.get("local", []):
        for rel in saved.files(i["path"]):
            if X.kind(rel) and os.path.isfile(L.P(rel)):
                todo.append((rel, L.sha256(L.P(rel))))   # the file as it is now, not as the manifest recorded it
    texts = X.extract_all([(L.P(rel), sha) for rel, sha in todo])
    return {rel: texts[sha] if raw else norm(texts[sha]) for rel, sha in todo if texts.get(sha, "").strip()}


def locate(quote, texts):
    q = norm(quote)
    return next((rel for rel, t in sorted(texts.items()) if q in t), None)


def problems(points, recs):
    saved = L.Saved()
    by = {r["id"]: r for r in recs}
    bad, seen, cache = [], set(), {}
    verified = unchecked = 0
    for p in points:
        pid = p.get("id", "?")
        miss = [k for k in ("id", "source_id", "point", "quote", "status", "added") if not p.get(k)]
        if miss:
            bad.append(f"{pid}: missing {', '.join(miss)}")
            continue
        if not re.fullmatch(r"p\d{3,}", pid) or pid in seen:
            bad.append(f"{pid}: id must be unique and look like p001")
        seen.add(pid)
        for k in p:
            if k not in ORDER:
                bad.append(f"{pid}: unknown key {k}")
        if p["status"] not in STATUS or p.get("kind", "finding") not in KINDS:
            bad.append(f"{pid}: status or kind not allowed")
        if p["status"] == "checked" and (not p.get("checked_by") or p.get("checked_by") == p.get("extracted_by")):
            bad.append(f"{pid}: a checked point needs checked_by, different from extracted_by")
        if not 12 <= len(norm(p["quote"])) <= 600:
            bad.append(f"{pid}: quote must be 12 to 600 characters")
        r = by.get(p["source_id"])
        if not r:
            bad.append(f"{pid}: unknown source {p['source_id']}")
            continue
        if not r.get("local"):
            bad.append(f"{pid}: source {r['id']} is link only; a point needs a saved copy")
            continue
        if r["id"] not in cache:
            cache[r["id"]] = source_texts(r, saved)
        if not cache[r["id"]]:
            unchecked += 1                  # copy not downloaded, or no text extractor for its format
        elif p["status"] != "rejected" and not locate(p["quote"], cache[r["id"]]):
            bad.append(f"{pid}: quote not found in the saved copy of {r['id']} (wrong words, or the copy changed)")
        else:
            verified += 1
    return bad, verified, unchecked


def cmd_add(a):
    recs, points = L.read_jsonl(L.RECORDS), L.read_jsonl(L.POINTS)
    r = next((x for x in recs if x["id"] == a.source_id), None)
    if not r:
        sys.exit(f"no source {a.source_id!r}")
    if not r.get("local"):
        sys.exit(f"{a.source_id} is link only; a point needs a saved copy (tools/review.py --attach)")
    if not 12 <= len(norm(a.quote)) <= 600:
        sys.exit("quote must be 12 to 600 characters")
    raws = source_texts(r, L.Saved(), raw=True)
    texts = {rel: norm(t) for rel, t in raws.items()}
    if not texts:
        sys.exit(f"no extracted text for {a.source_id}: not downloaded, or not a text format")
    path = locate(a.quote, texts)
    if not path:
        sys.exit("quote not found in the saved copy. Copy the words exactly; find them with: "
                 f"tools/q text {a.source_id} --grep \"a few words\"")
    if any(p["source_id"] == a.source_id and norm(p["quote"]) == norm(a.quote) and norm(p["point"]) == norm(a.point)
           for p in points):
        sys.exit("this point is already recorded")
    n = max([int(p["id"][1:]) for p in points if re.fullmatch(r"p\d+", p.get("id", ""))] or [0]) + 1
    p = {"id": f"p{n:03d}", "source_id": a.source_id, "point": a.point.strip(), "quote": a.quote.strip(),
         "kind": a.kind, "status": "extracted", "path": path, "where": where(a.quote, raws[path]),
         "extracted_by": a.by, "added": L.TODAY}
    if not p["where"]:
        del p["where"]
    with open(L.POINTS, "a", encoding="utf-8") as f:
        f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(json.dumps(p, ensure_ascii=False, indent=1))


def cmd_review(a):
    points = L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p:
        sys.exit(f"no point {a.id!r}")
    if a.status == "checked" and a.by == p.get("extracted_by"):
        sys.exit(f"{a.by!r} extracted this point; it must be checked by a different reader")
    p.update(status=a.status, checked_by=a.by)
    if a.check:
        p["check"] = a.check
    L.write_jsonl(L.POINTS, [{k: x[k] for k in ORDER if k in x} for x in points])
    print(json.dumps(p, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add"); s.add_argument("source_id")
    s.add_argument("--point", required=True); s.add_argument("--quote", required=True)
    s.add_argument("--kind", choices=KINDS, default="finding"); s.add_argument("--by", default="unnamed")
    s = sub.add_parser("review"); s.add_argument("id")
    s.add_argument("--status", required=True, choices=("checked", "rejected")); s.add_argument("--by", required=True)
    s.add_argument("--check")
    sub.add_parser("check")
    a = ap.parse_args()
    if a.cmd == "add":
        cmd_add(a)
    elif a.cmd == "review":
        cmd_review(a)
    else:
        points = L.read_jsonl(L.POINTS)
        bad, verified, unchecked = problems(points, L.read_jsonl(L.RECORDS))
        for b in bad:
            print(b)
        print(f"POINT PROBLEMS: {len(bad)} (points {len(points)}, quotes found {verified}, not checkable {unchecked})")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
