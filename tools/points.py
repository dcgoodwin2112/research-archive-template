#!/usr/bin/env python3
"""Key points: what each source says, one statement at a time, each anchored to an exact quotation from the saved
copy. Stored in data/points.jsonl. Facts are points that passed an independent check and were promoted.

Usage: python3 -I tools/points.py add <source-id> --point "One statement." --quote "exact words from the copy"
                                      [--kind finding|number|date|definition|quotation|recommendation|limitation]
                                      [--by NAME] [--date YYYY[-MM[-DD]]]
       python3 -I tools/points.py set-date <point-id> YYYY[-MM[-DD]] | none
       python3 -I tools/points.py review <point-id> --status checked|rejected --by NAME
                                         [--log notes/verification-<round>.md [--result "confirmed"] [--saw "..."]]
                                         [--check "notes/x.md #3"]
       python3 -I tools/points.py reword <point-id> --point "The corrected statement."   (needs a new check)
       python3 -I tools/points.py withdraw <point-id>      remove a point added by mistake, before anyone has reviewed it
       python3 -I tools/points.py recheck [<source-id> ...]
       python3 -I tools/points.py requote <point-id> --quote "the words in the newest copy"
       python3 -I tools/points.py keep <point-id> --reason "why the point still stands as history"
       python3 -I tools/points.py conflict <point-id> <point-id> [...] --about "what the sources disagree on"
       python3 -I tools/points.py resolve <conflict-id> --resolution "which reading holds, and why"
                                          [--not-a-conflict]
       python3 -I tools/points.py check

Rules (add refuses, check reports):
- The quote must appear word for word in the extracted text of one of the source's saved copies. Matching ignores
  line breaks, runs of spaces, the bar between table cells, hyphens inside a word or at a line break, invisible joiners and soft hyphens, and the
  kind of quotation mark (straight, curly, low „ or angled «), nothing else.
  A quote is 12 to 600 characters: long enough to locate, short enough to stay a quotation.
- A point belongs to one source that has a saved copy. Link-only sources cannot carry points.
- date is optional: when the thing the point describes happened (a law approved, a figure measured), not when
  the source was published. Dated points make the timeline (tools/q timeline, index/timeline.md).
- review --log FILE writes the check down for you: it appends a row to that verification log (creating the file
  with its table if needed) and stores the row reference in the point's check field, ready for a fact to cite.
- status is extracted (default), checked or rejected. checked needs checked_by, and it must differ from
  extracted_by: the reader who checks a point is not the one who wrote it.
- When the copy is not downloaded, or no text could be extracted from it, the quote is reported as not
  checkable and does not fail the check.
- A conflict (data/conflicts.jsonl) links two or more points that cannot all be right, or that give different
  figures for the same thing. It is open until resolved with a stated resolution; --not-a-conflict records that
  the points only looked contradictory (different dates, scopes or definitions). A fact may not rest on a
  point in an open conflict (tools/facts.py check).
Because the quote is tested against the saved copy on every check, a copy that is replaced or edited shows up as
a point whose quote is gone.

Stale points. A source can have later copies (tools/recapture.py keeps one whenever the page's text changes).
recheck tests every point's quote against the newest copy of its source; recapture runs it for you. A point
whose quote is no longer there is marked stale (gone_from, gone_on): the page stopped saying it, or says it in
other words. A stale point is not an error and does not fail the check, but briefs flag it and facts promoted
from it are listed by `tools/q facts --stale`. Settle each one:
- the page says the same thing in new words: requote (the point returns to "extracted" and needs a new check);
- the page no longer says it, and the point matters as a record of what it said: keep, with the reason;
- the point is no longer true or useful: review --status rejected.
"""
import argparse, json, os, re, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import extract_text as X

KINDS = ("finding", "number", "date", "definition", "quotation", "recommendation", "limitation")
STATUS = ("extracted", "checked", "rejected")
EVENT = re.compile(r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$")
ORDER = ("id", "source_id", "point", "quote", "kind", "date", "status", "path", "where", "extracted_by", "checked_by",
         "check", "added", "gone_from", "gone_on", "historical")
_MAP = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u2039": "'", "\u203a": "'",
                      "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00ab": '"', "\u00bb": '"',
                      "\u2013": "-", "\u2014": "-", "\u2011": "-", "\u00a0": " ",
                      "\u2060": None, "\u200b": None, "\u200c": None, "\u200d": None, "\u00ad": None, "\ufeff": None})


def norm(s):
    s = X.PAGE.sub("\n", s)                              # "# Page N" lines are added by extraction, not by the source
    s = re.sub(r"(^|\n)\\?#{1,6} ", r"\1", s)             # so are the hashes in front of a heading (escaped in text files)
    s = re.sub(r"(?<=\s)\|(?=\s)|^\s*\||\|\s*$", " ", s)   # so is the bar between, before or after the cells of a table row
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s).translate(_MAP)).strip()
    return re.sub(r"(?<=\w)-\s*(?=\w)", "", s)           # a hyphen inside or across a line break: "800-\n63B" = "800-63B"


def figures(text):
    """Numbers of two or more digits in a statement, for warning when its evidence does not contain them."""
    text = re.sub(r"(§+|\b(Art|Abs|Nr|Sec|Section|Article|Paragraph)\b\.?)\s*\d+\w*", " ", text, flags=re.I)   # references, not figures
    text = re.sub(r"\b\d+ (?:U\.S\.C\.|USC|C\.F\.R\.|CFR)(?: §+)? ?\d+\w*", " ", text)   # 15 U.S.C. 260a: a citation
    text = re.sub(r"\b[A-Za-z]+(?:-\d+[A-Za-z]*)+\b|\b\d+[A-Za-z]+\b", " ", text)                              # M-26-18, CMS-9873-P, 260a
    text = re.sub(r"\b[pfqc]\d{3,}\b", " ", text)                                                               # the archive's own ids: p491, f013
    text = re.sub(r"\b[A-Z]{2,}\s\d+(?:-\d+)+\b", " ", text)                # FCSM 25-03: a document number
    grouped = re.findall(r"\d{1,3}(?:[.,\u00a0\u202f ]\d{3})+(?!\d)", text)  # 6.000, 38,545,326 and the French 74 000 are single figures
    out = {re.sub(r"\D", "", g) for g in grouped}
    for g in grouped:
        text = text.replace(g, " ")
    return out | {r for r in re.findall(r"\d+", text) if len(r) >= 2}


def cmd_withdraw(a):
    """Remove a point its author added by mistake. Only an unchecked point that nothing refers to."""
    points = L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p:
        sys.exit(f"no point {a.id!r}")
    if p["status"] != "extracted":
        sys.exit(f"{a.id} is {p['status']}; only a point that has not been reviewed can be withdrawn")
    used = [f["id"] for f in L.read_jsonl(L.FACTS) if a.id in f.get("point_ids", [])]
    used += [c["id"] for c in L.read_jsonl(L.CONFLICTS) if a.id in c.get("point_ids", [])]
    used += [q["id"] for q in L.read_jsonl(L.QUESTIONS) if a.id in q.get("point_ids", [])]
    if used:
        sys.exit(f"{a.id} is referred to by {', '.join(used)}")
    save([x for x in points if x["id"] != a.id])
    print(f"withdrawn {a.id}; its number will not be reused while later points exist")


def where(quote, raw):
    """The section (heading path or "Page N") whose text holds the quote; "" when it spans sections."""
    q = norm(quote)
    return next((h for h, body in X.md_sections(raw) if h and (q in norm(body) or q in norm(h))), "")   # a title quoted from a feed is its own section


def source_texts(rec, saved, raw=False):
    """{relative path: text} for the source's saved text-format files that are on disk and yield text; normalised
    for quote matching unless raw."""
    todo, seen = [], set()
    paths = [i["path"] for i in rec.get("local", [])] + [c["path"] for c in rec.get("captures", [])]   # later copies too
    for path in paths:
        for rel in saved.files(path):
            if rel not in seen and X.kind(rel) and os.path.isfile(L.P(rel)):
                seen.add(rel)
                todo.append((rel, L.sha256(L.P(rel))))   # the file as it is now, not as the manifest recorded it
    texts = X.extract_all([(L.P(rel), sha) for rel, sha in todo])
    return {rel: texts[sha] if raw else norm(texts[sha]) for rel, sha in todo if texts.get(sha, "").strip()}


def locate(quote, texts):
    q = norm(quote)
    return next((rel for rel, t in sorted(texts.items()) if q in t), None)


def save(points):
    L.write_jsonl(L.POINTS, [{k: x[k] for k in ORDER if k in x} for x in points])


def newest_copy(rec):
    """Path of the most recently fetched copy, or None when the record lists no dated captures."""
    caps = rec.get("captures", [])
    return max(enumerate(caps), key=lambda t: (t[1].get("fetched", ""), t[0]))[1]["path"] if caps else None


def is_stale(p):
    return bool(p.get("gone_from")) and not p.get("historical") and p.get("status") != "rejected"


def recheck(source_ids=None):
    """Test each point's quote against the newest copy of its source and mark or clear gone_from.
    Returns {source id: {"newest": path, "gone": [point ids], "present": n}} for sources that have a later copy."""
    recs, points, saved = {r["id"]: r for r in L.read_jsonl(L.RECORDS)}, L.read_jsonl(L.POINTS), L.Saved()
    out = {}
    for sid in sorted({p["source_id"] for p in points if p.get("status") != "rejected"}):
        r = recs.get(sid)
        if not r or (source_ids and sid not in source_ids):
            continue
        newest = newest_copy(r)
        mine = [p for p in points if p["source_id"] == sid and p.get("status") != "rejected"]
        if not newest or newest in [i["path"] for i in r.get("local", [])]:     # no copy later than the original
            for p in mine:
                p.pop("gone_from", None), p.pop("gone_on", None)
            continue
        text = source_texts({"local": [{"path": newest}]}, saved).get(newest)
        if not text:                        # not downloaded, or no extractor for the format: nothing can be said
            continue
        res = out[sid] = {"newest": newest, "gone": [], "present": 0}
        for p in mine:
            if norm(p["quote"]) in text:
                res["present"] += 1
                p.pop("gone_from", None), p.pop("gone_on", None)
            else:
                res["gone"].append(p["id"])
                if p.get("gone_from") != newest:
                    p.update(gone_from=newest, gone_on=L.TODAY)
    save(points)
    return out


def cmd_requote(a):
    recs, points = {r["id"]: r for r in L.read_jsonl(L.RECORDS)}, L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p:
        sys.exit(f"no point {a.id!r}")
    r = recs[p["source_id"]]
    newest = newest_copy(r) or r["local"][0]["path"]
    raws = source_texts({"local": [{"path": newest}]}, L.Saved(), raw=True)
    if not 12 <= len(norm(a.quote)) <= 600:
        sys.exit("quote must be 12 to 600 characters")
    hit = next((rel for rel, t in sorted(raws.items()) if norm(a.quote) in norm(t)), None)   # the newest copy may be a folder
    if not hit:
        sys.exit(f"quote not found in the newest copy ({newest}). Find the words with: tools/q text {r['id']} --grep \"...\"")
    newest = hit
    p.update(quote=a.quote.strip(), path=newest, status="extracted")
    for k in ("gone_from", "gone_on", "historical", "checked_by", "check", "where"):
        p.pop(k, None)
    w = where(a.quote, raws[newest])
    if w:
        p["where"] = w
    save(points)
    print(json.dumps({k: p[k] for k in ORDER if k in p}, ensure_ascii=False, indent=1))


def cmd_keep(a):
    points = L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p:
        sys.exit(f"no point {a.id!r}")
    if not p.get("gone_from"):
        sys.exit(f"{a.id} is not stale; nothing to keep")
    p["historical"] = a.reason.strip()
    save(points)
    print(json.dumps({k: p[k] for k in ORDER if k in p}, ensure_ascii=False, indent=1))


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
        if p.get("date") and not EVENT.match(p["date"]):
            bad.append(f"{pid}: date must be YYYY, YYYY-MM or YYYY-MM-DD")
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


C_ORDER = ("id", "point_ids", "about", "status", "resolution", "added", "closed")
C_STATUS = ("open", "resolved", "not-a-conflict")


def conflict_problems(conflicts, points):
    by = {p["id"]: p for p in points}
    bad, seen = [], set()
    for c in conflicts:
        cid = c.get("id", "?")
        miss = [k for k in ("id", "point_ids", "about", "status", "added") if not c.get(k)]
        if miss:
            bad.append(f"{cid}: missing {', '.join(miss)}")
            continue
        if not re.fullmatch(r"c\d{3,}", cid) or cid in seen:
            bad.append(f"{cid}: id must be unique and look like c001")
        seen.add(cid)
        if c["status"] not in C_STATUS or any(k not in C_ORDER for k in c):
            bad.append(f"{cid}: status or key not allowed")
        ids = c["point_ids"]
        if len(set(ids)) < 2 or len(set(ids)) != len(ids):
            bad.append(f"{cid}: a conflict links two or more different points")
        for i in ids:
            if i not in by:
                bad.append(f"{cid}: unknown point {i}")
            elif by[i]["status"] == "rejected" and c["status"] == "open":
                bad.append(f"{cid}: point {i} is rejected; resolve the conflict")
        if c["status"] != "open" and not c.get("resolution"):
            bad.append(f"{cid}: a closed conflict needs its resolution")
    return bad


def open_conflicts(conflicts=None):
    """{point id: [conflict ids]} for conflicts still open."""
    out = {}
    for c in (L.read_jsonl(L.CONFLICTS) if conflicts is None else conflicts):
        if c.get("status") == "open":
            for i in c.get("point_ids", []):
                out.setdefault(i, []).append(c["id"])
    return out


def cmd_conflict(a):
    conflicts, points = L.read_jsonl(L.CONFLICTS), L.read_jsonl(L.POINTS)
    n = max([int(c["id"][1:]) for c in conflicts if re.fullmatch(r"c\d+", c.get("id", ""))] or [0]) + 1
    c = {"id": f"c{n:03d}", "point_ids": a.ids, "about": a.about.strip(), "status": "open", "added": L.TODAY}
    if any(set(x["point_ids"]) == set(a.ids) for x in conflicts):
        sys.exit("these points are already linked by a conflict")
    bad = conflict_problems([c], points)
    if bad:
        sys.exit("not saved: " + "; ".join(bad))
    with open(L.CONFLICTS, "a", encoding="utf-8") as f:
        f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(json.dumps(c, ensure_ascii=False, indent=1))


def cmd_resolve(a):
    conflicts = L.read_jsonl(L.CONFLICTS)
    c = next((x for x in conflicts if x["id"] == a.id), None)
    if not c:
        sys.exit(f"no conflict {a.id!r}")
    c.update(status="not-a-conflict" if a.not_a_conflict else "resolved", resolution=a.resolution.strip(), closed=L.TODAY)
    L.write_jsonl(L.CONFLICTS, [{k: x[k] for k in C_ORDER if k in x} for x in conflicts])
    print(json.dumps(c, ensure_ascii=False, indent=1))


def cmd_add(a):
    recs, points = L.read_jsonl(L.RECORDS), L.read_jsonl(L.POINTS)
    r = next((x for x in recs if x["id"] == a.source_id), None)
    if not r:
        sys.exit(f"no source {a.source_id!r}")
    if not r.get("local"):
        sys.exit(f"{a.source_id} is link only; a point needs a saved copy (tools/review.py --attach)")
    if not 12 <= len(norm(a.quote)) <= 600:
        sys.exit("quote must be 12 to 600 characters")
    if a.date and not EVENT.match(a.date):
        sys.exit("--date must be YYYY, YYYY-MM or YYYY-MM-DD")
    raws = source_texts(r, L.Saved(), raw=True)
    texts = {rel: norm(t) for rel, t in raws.items()}
    if not texts:
        sys.exit(f"no extracted text for {a.source_id}: not downloaded, not a text format, or a scanned PDF. A point needs words to quote.")
    path = locate(a.quote, texts)
    if not path:
        unread = sorted(os.path.basename(f) for i in r.get("local", []) for f in L.Saved().files(i["path"])
                        if not X.kind(f) and not f.endswith(".hdr"))
        sys.exit("quote not found in the saved copy. Copy the words exactly; find them with: "
                 f"tools/q text {a.source_id} --grep \"a few words\""
                 + (f". These saved files are in formats the tools cannot read, so words in them cannot be quoted: {', '.join(unread[:6])}" if unread else ""))
    if any(p["source_id"] == a.source_id and norm(p["quote"]) == norm(a.quote) and norm(p["point"]) == norm(a.point)
           and p.get("status") != "rejected" for p in points):
        sys.exit("this point is already recorded")
    n = max([int(p["id"][1:]) for p in points if re.fullmatch(r"p\d+", p.get("id", ""))] or [0]) + 1
    p = {"id": f"p{n:03d}", "source_id": a.source_id, "point": a.point.strip(), "quote": a.quote.strip(),
         "kind": a.kind, "status": "extracted", "path": path, "where": where(a.quote, raws[path]),
         "extracted_by": a.by, "added": L.TODAY}
    if not p["where"]:
        del p["where"]
    if a.date:
        p["date"] = a.date
    p = {k: p[k] for k in ORDER if k in p}
    with open(L.POINTS, "a", encoding="utf-8") as f:
        f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(json.dumps(p, ensure_ascii=False, indent=1))
    figure_note(p)


def figure_note(p):
    """Say which figures a point states that its quote does not hold. A note, never a refusal."""
    extra = sorted(n for n in figures(p["point"]) - figures(p["quote"]) - set(re.findall(r"\d+", p.get("date", "")))
                   if not re.search(r"(?<![\d.,])" + n + r"(?![\d])", p["quote"]))    # "308 117" in a table is two figures, not 308,117
    if extra:
        print(f"note: {', '.join(extra)} in the point is not in its quote. Quote the words that carry it, or record it "
              "as a second point; a checker will look for it.", file=sys.stderr)


def cmd_reword(a):
    points = L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p:
        sys.exit(f"no point {a.id!r}")
    facts = [f["id"] for f in L.read_jsonl(L.FACTS) if a.id in f.get("point_ids", [])]
    if facts:
        sys.exit(f"{a.id} is behind {', '.join(facts)}; correct the fact record first, or add a new point")
    p.update(point=a.point.strip(), status="extracted")
    for k in ("checked_by", "check"):
        p.pop(k, None)
    save(points)
    print(json.dumps({k: p[k] for k in ORDER if k in p}, ensure_ascii=False, indent=1))
    figure_note(p)


LOG_HEAD = ("# Verification log\n\nIndependent checks: each claim was reread in the saved copy by a reader who did not write it. "
            "Format: `METHOD.md`.\n\n| # | Claim | Source id | What the saved copy says | Result |\n|---|---|---|---|---|\n")


def log_row(path, p, result, saw=None):
    """Append one row for a checked point to a verification log under notes/; return its reference."""
    rel = os.path.normpath(path).replace(os.sep, "/")
    if not rel.startswith("notes/") or not rel.endswith(".md") or ".." in rel.split("/"):
        sys.exit("--log must name a .md file under notes/")
    full = L.P(rel)
    if not os.path.isfile(full):
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(LOG_HEAD)
    with open(full, encoding="utf-8") as f:
        text = f.read()
    nums = [int(m.group(1)) for m in re.finditer(r"^\|\s*(\d+)\s*\|", text, re.M)]
    n = max(nums or [0]) + 1
    esc = lambda s: str(s).replace("|", "\\|").replace("\n", " ").replace("](", "] (")   # quoted text is not a link in the log
    with open(full, "a", encoding="utf-8") as f:
        f.write(("" if text.endswith("\n") else "\n") + f"| {n} | {esc(p['point'])} | {p['source_id']} | \"{esc(saw or p['quote'])}\" | "
                f"{esc(result)} (point {p['id']}, checked by {esc(p.get('checked_by', ''))}) |\n")
    return f"{rel} #{n}"


def cmd_review(a):
    points = L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p:
        sys.exit(f"no point {a.id!r}")
    if a.status in ("checked", "returned") and a.by == p.get("extracted_by"):
        sys.exit(f"{a.by!r} extracted this point; it must be checked by a different reader")
    if a.status == "returned":             # the copy supports something, but not the point as worded: logged, not decided
        if not (a.log and a.result):
            sys.exit("--status returned needs --log and --result \"what the copy supports\"; the point stays unchecked "
                     "until its extractor rewords it (points.py reword) and it is checked again")
        ref = log_row(a.log, dict(p, checked_by=a.by), "returned for rewording: " + a.result, a.saw)
        print(json.dumps({"id": p["id"], "status": p.get("status", "extracted"), "returned": ref}, ensure_ascii=False, indent=1))
        return
    p.update(status=a.status, checked_by=a.by)
    if a.check:
        p["check"] = a.check
    if a.log:
        p["check"] = log_row(a.log, p, a.result or ("confirmed" if a.status == "checked" else "not supported"), a.saw)
    save(points)
    print(json.dumps(p, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add"); s.add_argument("source_id")
    s.add_argument("--point", required=True); s.add_argument("--quote", required=True)
    s.add_argument("--kind", choices=KINDS, default="finding")
    s.add_argument("--by", default="unnamed", help="who extracted it (default unnamed); the checker must be someone else")
    s.add_argument("--date")
    s = sub.add_parser("set-date"); s.add_argument("id"); s.add_argument("date")
    s = sub.add_parser("review"); s.add_argument("id")
    s.add_argument("--status", required=True, choices=("checked", "rejected", "returned"),
                   help="returned: the wording overstates or misreads; logs why and leaves the point unchecked for its extractor to reword")
    s.add_argument("--by", required=True, help="who checked it; must differ from the point's extracted_by")
    s.add_argument("--log", help="notes/<file>.md: append a verification-log row and store its reference as the check")
    s.add_argument("--result", help='the row\'s Result text (default "confirmed", or "not supported" when rejected)')
    s.add_argument("--saw", help="the source's own words for the row's 'What the saved copy says' column, when the checker read more than "
                                 "the stored quote; put page references and remarks in --result")
    s.add_argument("--check", help='reference to a log row written by hand, as "notes/x.md #3" (not needed with --log)')
    s = sub.add_parser("reword"); s.add_argument("id"); s.add_argument("--point", required=True)
    s = sub.add_parser("withdraw"); s.add_argument("id")
    s = sub.add_parser("recheck"); s.add_argument("sources", nargs="*")
    s = sub.add_parser("requote"); s.add_argument("id"); s.add_argument("--quote", required=True)
    s = sub.add_parser("keep"); s.add_argument("id"); s.add_argument("--reason", required=True)
    s = sub.add_parser("conflict"); s.add_argument("ids", nargs="+"); s.add_argument("--about", required=True)
    s = sub.add_parser("resolve"); s.add_argument("id"); s.add_argument("--resolution", required=True)
    s.add_argument("--not-a-conflict", action="store_true")
    sub.add_parser("check")
    a = ap.parse_args()
    if a.cmd == "add":
        cmd_add(a)
    elif a.cmd == "review":
        cmd_review(a)
    elif a.cmd == "reword":
        cmd_reword(a)
    elif a.cmd == "withdraw":
        cmd_withdraw(a)
    elif a.cmd == "set-date":
        points = L.read_jsonl(L.POINTS)
        p = next((x for x in points if x["id"] == a.id), None)
        if not p or not (EVENT.match(a.date) or a.date == "none"):
            sys.exit(f"no point {a.id!r}" if not p else "date must be YYYY, YYYY-MM or YYYY-MM-DD, or none to remove it")
        p["date"] = a.date
        if a.date == "none":
            del p["date"]
        save(points)
        print(json.dumps({k: p[k] for k in ORDER if k in p}, ensure_ascii=False, indent=1))
    elif a.cmd == "recheck":
        res = recheck(a.sources)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        print(f"STALE POINTS: {sum(is_stale(p) for p in L.read_jsonl(L.POINTS))}")
    elif a.cmd == "requote":
        cmd_requote(a)
    elif a.cmd == "keep":
        cmd_keep(a)
    elif a.cmd == "conflict":
        cmd_conflict(a)
    elif a.cmd == "resolve":
        cmd_resolve(a)
    else:
        points, conflicts = L.read_jsonl(L.POINTS), L.read_jsonl(L.CONFLICTS)
        bad, verified, unchecked = problems(points, L.read_jsonl(L.RECORDS))
        bad += conflict_problems(conflicts, points)
        for b in bad:
            print(b)
        print(f"POINT PROBLEMS: {len(bad)} (points {len(points)}, quotes found {verified}, not checkable {unchecked}, "
              f"conflicts {len(conflicts)}, open {sum(c.get('status') == 'open' for c in conflicts)})")
        print(f"STALE POINTS: {sum(is_stale(p) for p in points)}")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
