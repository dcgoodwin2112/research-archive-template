#!/usr/bin/env python3
"""Key points: what each source says, one statement at a time, each anchored to an exact quotation from the saved
copy. Stored in data/points.jsonl. Facts are points that passed an independent check and were promoted.

Usage: python3 -I tools/points.py add <source-id> --point "One statement." --quote "exact words from the copy"
                                      [--kind finding|number|date|definition|quotation|recommendation|limitation]
                                      [--by NAME] [--date YYYY[-MM[-DD]]]
       python3 -I tools/points.py compute <source-id> --point "One statement." --sql "SELECT ..." | --like <point-id>
                                      [--file PART [--at json.path|sheet] [--header-row N] | --table name=PART[::json.path|sheet] ...]
                                      [--kind ...] [--by NAME] [--date YYYY[-MM[-DD]]]
       python3 -I tools/points.py set-date <point-id> YYYY[-MM[-DD]] | none
       python3 -I tools/points.py review <point-id> --status checked|rejected|returned --by NAME
                                         [--log notes/verification-<round>.md [--result "confirmed"] [--saw "..."]]
                                         [--check "notes/x.md #3"]
                                         [--sql "the checker's own SELECT"]      (a computed point cannot be checked without it)
       python3 -I tools/points.py reword <point-id> --point "The corrected statement."   (needs a new check)
       python3 -I tools/points.py withdraw <point-id>      remove a point added by mistake, before anyone has reviewed it
       python3 -I tools/points.py recheck [<source-id> ...]
       python3 -I tools/points.py requote <point-id> --quote "the words in the newest copy"
       python3 -I tools/points.py recompute <point-id> [--point "The corrected statement."]   (a computed point; needs a new check)
       python3 -I tools/points.py requery <point-id> --sql "SELECT ..." [--point "..."] [--file/--at/--header-row/--table]
                                          replace the query of a computed point that is not checked and that no fact
                                          rests on (one a checker returned, usually); it stays for a check
       python3 -I tools/points.py keep <point-id> --reason "why the point still stands as history"
       python3 -I tools/points.py conflict <point-id> <point-id> [...] --about "what the sources disagree on"
       python3 -I tools/points.py resolve <conflict-id> --resolution "which reading holds, and why" --by <name>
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
- review --status returned logs why a point's wording does not fit its evidence and leaves it unchecked (a point that
  was checked before becomes unchecked again); the point carries the log row in `returned` until it is reworded,
  requoted, recomputed or reviewed again.
- status is extracted (default), checked or rejected. checked needs checked_by, and it must differ from
  extracted_by: the reader who checks a point is not the one who wrote it.
- When the copy is not downloaded, or no text could be extracted from it, the quote is reported as not
  checkable and does not fail the check.
- A conflict (data/conflicts.jsonl) links two or more points that cannot all be right, or that give different
  figures for the same thing. It is open until resolved with a stated resolution; --not-a-conflict records that
  the points only looked contradictory (different dates, scopes or definitions). A fact may not rest on a
  point in an open conflict (tools/facts.py check). --by names who decided; check lists as a warning a conflict
  closed by the extractor of one of its points, until a second reader closes it again under their own name.
Because the quote is tested against the saved copy on every check, a copy that is replaced or edited shows up as
a point whose quote is gone.

Computed points. A figure worked out from a saved data file (a count, a share, a sum) has no words to quote. compute
records it with the query that gives it: one SELECT over the source's own CSV, TSV, JSON, JSONL or XLSX files, run by
tools/tables.py (its rules: read-only, no clock or random numbers, a result of at most 20 rows); --table
name=@other-source-id/FILE adds a file of another source, for a measurement repeated into separate datasets. Explore the
files first with tools/q data <source-id>. The point's quote field then holds the result as text, written by the
tool, and its compute field holds the inputs, the query and the result.
- Every number in the statement, single digits included, must be in the result, the query or --date (METHOD.md,
  "Computed points", lists what else counts: a quoted column name, a year in the data file's name, the day a copy was fetched), compared as
  values: 44.7% matches 44.7, and 45 does not match 44.7. Round in the query, not in your head, and select each
  count the statement gives as a column.
- The result must have at least one row and no NULL, and every column a name (AS share).
- A number the query only calculates with (100.0 * x, round(x, 1), LIMIT 20) is not evidence for the statement;
  a number it filters on (status = 403, IN (7, 8), a quoted date) is.
- The check re-runs the query on the files as they are now; a different result fails it.
- When the source has a later copy of the file (tools/recapture.py), recheck runs the query on it. A different
  result marks the point stale and records it as `now`. Settle it with recompute (adopt the new result; the point
  returns to "extracted"), keep (the old figure stands as history) or review --status rejected.
- A measurement repeated into a new dataset (a rescan, next year's file) is recorded with compute <new-source>
  --like <point-id>: the earlier point's query on the new source's file of the same name, with a statement of its
  own. The points form a series (compute.like names the first), each checked like any other.
- A computed point is checked with a second query: review --status checked --sql "...". The checker writes it
  from the statement alone (tools/q points --blind <id> shows the statement, the files and the result's column
  names, not the query or the values). Its result must hold every figure the point records, in the same number
  of rows (further columns are fine), and it may not be the same text as the point's query. Two queries can still share a wrong reading of the data, and a
  query can be written to return a number that is not in the data at all: the checker also judges whether the
  statement says what the query measures.

Stale points. A source can have later copies (tools/recapture.py keeps one whenever the page's text changes).
recheck tests every point's quote against the newest copy of its source; recapture runs it for you. A point
whose quote is no longer there is marked stale (gone_from, gone_on): the page stopped saying it, or says it in
other words. A stale point is not an error and does not fail the check, but briefs flag it and facts promoted
from it are listed by `tools/q facts --stale`. Settle each one:
- the page says the same thing in new words: requote (the point returns to "extracted" and needs a new check);
- the page no longer says it, and the point matters as a record of what it said: keep, with the reason;
- the point is no longer true or useful: review --status rejected.
"""
import argparse, collections, decimal, json, os, re, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import extract_text as X
import tables as T

KINDS = ("finding", "number", "date", "definition", "quotation", "recommendation", "limitation")
STATUS = ("extracted", "checked", "rejected")
EVENT = re.compile(r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$")
ORDER = ("id", "source_id", "point", "quote", "compute", "kind", "date", "status", "path", "where", "extracted_by", "checked_by",
         "check", "returned", "added", "gone_from", "gone_on", "now", "historical")
_MAP = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u2039": "'", "\u203a": "'",
                      "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00ab": '"', "\u00bb": '"',
                      "\u2013": "-", "\u2014": "-", "\u2011": "-", "\u00a0": " ",
                      "\u2060": None, "\u200b": None, "\u200c": None, "\u200d": None, "\u00ad": None, "\ufeff": None})


def norm(s):
    rows = X.TABLES.findall(s)                           # a PDF's tables row by row, moved out of the way: a sentence can run
    if rows:                                             # from one page to the next, past the section between them
        s = "\n".join([X.TABLES.sub("", s)] + rows)
    s = X.PAGE.sub("\n", s)                              # "# Page N" lines are added by extraction, not by the source
    s = re.sub(r"(^|\n)\\?#{1,6} ", r"\1", s)             # so are the hashes in front of a heading (escaped in text files)
    s = re.sub(r"(?<=\s)\|(?=\s)|^\s*\||\|\s*$", " ", s)   # so is the bar between, before or after the cells of a table row
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s).translate(_MAP)).strip()
    return re.sub(r"(?<=\w)-\s*(?=\w)", "", s)           # a hyphen inside or across a line break: "800-\n63B" = "800-63B"


def figures(text):
    """Numbers of two or more digits in a statement, for warning when its evidence does not contain them."""
    text = re.sub(r"(§+|\b(Art|Abs|Nr|Sec|Section|Article|Paragraph)\b\.?)\s*\d+\w*", " ", text, flags=re.I)   # references, not figures
    text = re.sub(r"\b\d+ (?:U\.S\.C\.|USC|C\.F\.R\.|CFR)(?: §+)? ?\d+(?:\.\d+)*\w*", " ", text)   # 15 U.S.C. 260a, 45 CFR 155.220: a citation
    text = re.sub(r"\b(?:S|H|A)\.?\s?(?:B|R|J\.?\s?Res|Res)\.?\s?\d+\b", " ", text)  # S.B. 275, H.R. 9643, SB 1234: a bill number
    text = re.sub(r"\b(?:Public Act|Pub\.\s?L\.|P\.\s?L\.|Public Law)\s?(?:No\.\s?)?\d+-\d+\b", " ", text)   # Public Act 25-9, Pub. L. 118-5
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


def lineages(rec):
    """Copies of single files inside a source that holds several (recapture.py --file): [(newest path, [paths, oldest
    first])], one per file that has a later copy. Empty for a source whose captures name no file in `of`."""
    out = []
    for root in dict.fromkeys(c["of"] for c in rec.get("captures", []) if c.get("of")):
        caps = [c for c in rec["captures"] if c["path"] == root or c.get("of") == root]
        paths = [c["path"] for _, c in sorted(enumerate(caps), key=lambda t: (t[1].get("fetched", ""), t[0]))]
        out.append((paths[-1], paths if root in paths else [root] + paths))
    return out


def newest_for(rec, path):
    """The newest copy of the file a point was quoted from: within that file's own copies when the source holds
    several files, else the source's newest copy."""
    for newest, paths in lineages(rec):
        if path in paths:
            return newest
    return None if lineages(rec) else newest_copy(rec)


def recheck_files(r, mine, worked, saved):
    """recheck for a source whose later copies each belong to one of its files: a quoted point is tested only against
    the newest copy of the file that held its quote; a point quoted from another file is left as it is."""
    res = {"newest": "", "gone": [], "present": 0}
    for newest, paths in lineages(r):
        if newest == paths[0]:
            continue
        res["newest"] = newest
        texts = source_texts({"local": [{"path": x} for x in paths]}, saved)
        for p in worked:
            now = result_on(p, r, newest, set(paths))
            if now is None:
                continue
            if now == p["quote"]:
                res["present"] += 1
                p.pop("gone_from", None), p.pop("gone_on", None), p.pop("now", None)
            else:
                res["gone"].append(p["id"])
                res.setdefault("results", {})[p["id"]] = {"was": p["quote"], "now": now}
                if p.get("gone_from") != newest or p.get("now") != now:
                    p.update(gone_from=newest, gone_on=L.TODAY, now=now)
        if newest not in texts:             # not downloaded, or no extractor for the format: nothing can be said
            continue
        for p in mine:
            q = norm(p["quote"])
            if q in texts[newest]:
                res["present"] += 1
                if p.get("gone_from") in paths:
                    p.pop("gone_from", None), p.pop("gone_on", None)
            elif any(q in texts[x] for x in paths if x != newest and x in texts):
                res["gone"].append(p["id"])
                if p.get("gone_from") != newest:
                    p.update(gone_from=newest, gone_on=L.TODAY)
    return res if res["newest"] else None


def is_stale(p):
    return bool(p.get("gone_from")) and not p.get("historical") and p.get("status") != "rejected"


def lock():
    """One writer at a time on data/points.jsonl (tools/lib.py, lock)."""
    L.lock("points")


def recheck(source_ids=None):
    """Test each point's quote against the newest copy of its source and mark or clear gone_from; a computed
    point's query is run on the newest copy instead, and a different result is recorded in `now`.
    Returns {source id: {"newest": path, "gone": [point ids], "present": n, "results": {point id: {"was", "now"}}}}
    for sources that have a later copy."""
    lock()
    recs, points, saved = {r["id"]: r for r in L.read_jsonl(L.RECORDS)}, L.read_jsonl(L.POINTS), L.Saved()
    out = {}
    for sid in sorted({p["source_id"] for p in points if p.get("status") != "rejected"}):
        r = recs.get(sid)
        if not r or (source_ids and sid not in source_ids):
            continue
        newest = newest_copy(r)
        mine = [p for p in points if p["source_id"] == sid and p.get("status") != "rejected" and not p.get("compute")]
        worked = [p for p in points if p["source_id"] == sid and p.get("status") != "rejected" and p.get("compute")]
        if lineages(r):
            res = recheck_files(r, mine, worked, saved)
            if res:
                out[sid] = res
            continue
        if not newest or newest in [i["path"] for i in r.get("local", [])]:     # no copy later than the original
            for p in mine + worked:
                p.pop("gone_from", None), p.pop("gone_on", None), p.pop("now", None)
            continue
        res = {"newest": newest, "gone": [], "present": 0}
        for p in worked:
            now = result_on(p, r, newest)
            if now is None:                 # the newest copy is not on disk, or the query does not read a file that has a later copy
                continue
            out[sid] = res
            if now == p["quote"]:
                res["present"] += 1
                p.pop("gone_from", None), p.pop("gone_on", None), p.pop("now", None)
            else:
                res["gone"].append(p["id"])
                res.setdefault("results", {})[p["id"]] = {"was": p["quote"], "now": now}
                if p.get("gone_from") != newest or p.get("now") != now:
                    p.update(gone_from=newest, gone_on=L.TODAY, now=now)
        text = source_texts({"local": [{"path": newest}]}, saved).get(newest)
        if not text:                        # not downloaded, or no extractor for the format: nothing can be said
            continue
        out[sid] = res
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


def on_newest(p, r, newest, copies=None):
    """A computed point's inputs with each file that has a later copy replaced by the newest one; None when none has.
    `copies` limits the files replaced to the copies of one file, for a source that holds several."""
    copies = copies or {i["path"] for i in r.get("local", [])} | {c["path"] for c in r.get("captures", [])}
    if len({i["path"] for i in p["compute"]["inputs"]} & copies) > 1:       # it compares copies with each other: nothing to move
        return None
    inputs = [{k: v for k, v in i.items() if k in ("table", "at", "header_row", "source")} | {"path": newest if i["path"] in copies else i["path"]}
              for i in p["compute"]["inputs"]]
    return inputs if (any(i["path"] == newest for i in inputs) and T.kind(newest)
                      and all(os.path.isfile(L.P(i["path"])) for i in inputs)) else None


def result_on(p, r, newest, copies=None):
    """The text a computed point's query gives on the newest copy, or why it gives none; None when nothing can be said."""
    inputs = on_newest(p, r, newest, copies)
    if not inputs:
        return None
    try:
        cols, rows = T.run(T.absolute(inputs), p["compute"]["sql"])
    except T.Refused as x:
        return f"the query fails on this copy: {x}"
    if cols == p["compute"]["columns"] and nine(rows) == p["compute"]["result"]:      # recorded at nine digits: the same figure
        return p["quote"]
    return T.render(cols, rows)


def cmd_recompute(a):
    """Adopt what a computed point's query gives now (on the newest copy, or on its file after a correction)."""
    recs, points = {r["id"]: r for r in L.read_jsonl(L.RECORDS)}, L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p or not p.get("compute"):
        sys.exit(f"no point {a.id!r}" if not p else f"{a.id} is quoted, not computed; use requote")
    r, c = recs[p["source_id"]], p["compute"]
    newest = newest_copy(r)
    if p.get("gone_from") and not os.path.isfile(L.P(p["gone_from"])):
        sys.exit(f"{a.id} is stale against {p['gone_from']}, which is not on this disk: fetch the saved copies before recomputing")
    for i in c["inputs"]:
        if not os.path.isfile(L.P(i["path"])):
            sys.exit(f"{i['path']} is not on this disk: fetch the saved copies first")
    files = None
    for last, paths in lineages(r):         # a source that holds several files: move only within the copies of the point's file
        if {i["path"] for i in c["inputs"]} & set(paths):
            newest, files = last, set(paths)
    if lineages(r) and not files:
        newest = None
    inputs = (newest and on_newest(p, r, newest, files)) or [{k: v for k, v in i.items() if k in ("table", "path", "at", "header_row", "source")} for i in c["inputs"]]
    cols, rows = run_or_exit(inputs, c["sql"])
    if not T.solid(rows):
        sys.exit(f"the query now gives {T.render(cols, rows)}: no figure to record. Withdraw or reject the point, or keep it as history "
                 "(points.py keep)")
    for i in inputs:
        info = T.info_of(i)
        i.update(sha256=info["sha256"], rows=info["rows"])
    if (rows == c["result"] or nine(rows) == c["result"]) and inputs == c["inputs"] and not a.point:
        sys.exit(f"{a.id}: nothing changed; the query still gives {p['quote']} on the same file")
    new = {"inputs": inputs, "sql": c["sql"], "columns": cols, "result": rows} | ({"like": c["like"]} if c.get("like") else {})
    statement = (a.point or p["point"]).strip()
    extra = unsupported_numbers(statement, new, p.get("date", ""), fetched_dates(new, r))
    if extra:
        sys.exit(f"the query now gives {T.render(cols, rows)}, and {', '.join(extra)} in the statement is no longer in it: "
                 "give the corrected statement with --point \"...\"")
    p.update(point=statement, quote=T.render(cols, rows), compute=new, path=own_path(inputs), status="extracted")
    for k in ("gone_from", "gone_on", "now", "historical", "checked_by", "check", "returned"):
        p.pop(k, None)
    save(points)
    print(json.dumps({k: p[k] for k in ORDER if k in p}, ensure_ascii=False, indent=1))
    facts = [f["id"] for f in L.read_jsonl(L.FACTS) if a.id in f.get("point_ids", [])]
    if facts:
        print(f"note: {', '.join(facts)} rests on this point: it needs a new check, and the fact's wording may need the new figure.", file=sys.stderr)


def cmd_requery(a):
    """Replace the query of a computed point that is not checked and that no fact rests on (a returned point, usually)."""
    recs, points = {r["id"]: r for r in L.read_jsonl(L.RECORDS)}, L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p or not p.get("compute"):
        sys.exit(f"no point {a.id!r}" if not p else f"{a.id} is quoted, not computed; use requote")
    facts = [f["id"] for f in L.read_jsonl(L.FACTS) if a.id in f.get("point_ids", [])]
    if p["status"] != "extracted" or facts:
        sys.exit(f"{a.id} is {p['status']}" + (f" and behind {', '.join(facts)}" if facts else "") + ": a query is replaced only on a point "
                 "that is not checked and that no fact rests on. Compute a new point, have it checked, and reject this one")
    if is_stale(p):
        sys.exit(f"{a.id} is stale: settle it first (points.py recompute, keep or review --status rejected)")
    r, c = recs[p["source_id"]], p["compute"]
    try:
        inputs = (T.inputs_for(r, L.Saved(), a.file, a.table, a.at, a.header_row) if a.file or a.table else
                  [{k: v for k, v in i.items() if k in ("table", "path", "at", "header_row", "source")} for i in c["inputs"]])
    except T.Refused as x:
        sys.exit(str(x))
    cols, rows = run_or_exit(inputs, a.sql)
    if not T.solid(rows):
        sys.exit(f"the result is {T.render(cols, rows)}: a computed point needs at least one row and no NULL")
    unnamed = [x for x in cols if not re.fullmatch(r"[A-Za-z_]\w*", x)]
    if unnamed:
        sys.exit(f"name every column with AS (for example ... AS share): {unnamed[0]!r} is an expression")
    for i in inputs:
        info = T.info_of(i)
        i.update(sha256=info["sha256"], rows=info["rows"])
    new = {"inputs": inputs, "sql": a.sql.strip(), "columns": cols, "result": rows}
    statement = (a.point or p["point"]).strip()
    extra = unsupported_numbers(statement, new, p.get("date", ""), fetched_dates(new, r))
    if extra:
        sys.exit(f"the new query gives {T.render(cols, rows)}, and {', '.join(extra)} in the statement is not in it, the query or the "
                 "point's date: give the corrected statement with --point \"...\"")
    p.update(point=statement, quote=T.render(cols, rows), compute=new, path=own_path(inputs))
    for k in ("checked_by", "check", "returned"):
        p.pop(k, None)
    save(points)
    print(json.dumps({k: p[k] for k in ORDER if k in p}, ensure_ascii=False, indent=1))


def cmd_requote(a):
    recs, points = {r["id"]: r for r in L.read_jsonl(L.RECORDS)}, L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p:
        sys.exit(f"no point {a.id!r}")
    if p.get("compute"):
        sys.exit(f"{a.id} is computed from data: it has no quotation to replace. To adopt what its query gives now, use "
                 "points.py recompute; to correct its statement, points.py reword")
    r = recs[p["source_id"]]
    newest = (newest_for(r, p.get("gone_from") or p.get("path", "")) if lineages(r) else newest_copy(r)) or p.get("path") or r["local"][0]["path"]
    raws = source_texts({"local": [{"path": newest}]}, L.Saved(), raw=True)
    if not 12 <= len(norm(a.quote)) <= 600:
        sys.exit("quote must be 12 to 600 characters")
    hit = next((rel for rel, t in sorted(raws.items()) if norm(a.quote) in norm(t)), None)   # the newest copy may be a folder
    if not hit:
        sys.exit(f"quote not found in the newest copy ({newest}). Find the words with: tools/q text {r['id']} --grep \"...\"")
    newest = hit
    p.update(quote=a.quote.strip(), path=newest, status="extracted")
    for k in ("gone_from", "gone_on", "historical", "checked_by", "check", "returned", "where"):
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
        if not p.get("compute") and not 12 <= len(norm(p["quote"])) <= 600:
            bad.append(f"{pid}: quote must be 12 to 600 characters")
        if p.get("date") and not EVENT.match(p["date"]):
            bad.append(f"{pid}: date must be YYYY, YYYY-MM or YYYY-MM-DD")
        r = by.get(p["source_id"])
        if not r:
            bad.append(f"{pid}: unknown source {p['source_id']}")
            continue
        if p.get("compute"):                # evidence is a query and its result, not words in the extracted text
            if p["status"] == "rejected":
                continue
            found, counted = computed_problems(p, r, saved)
            bad += found
            verified, unchecked = verified + (counted and not found), unchecked + (not counted)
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


C_ORDER = ("id", "point_ids", "about", "status", "resolution", "resolved_by", "added", "closed")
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


def own_resolutions(conflicts, points):
    """Warnings: a closed conflict whose resolver extracted one of its points. Nobody else has read the decision."""
    by = {p["id"]: p for p in points}
    out = []
    for c in conflicts:
        mine = [i for i in c.get("point_ids", []) if c.get("resolved_by") and by.get(i, {}).get("extracted_by") == c["resolved_by"]]
        if c.get("status") != "open" and mine:
            out.append(f"warn {c['id']}: closed by {c['resolved_by']}, who extracted {', '.join(mine)}; a second reader confirms it "
                       f"with points.py resolve {c['id']} --by <name> --resolution \"...\"")
    return out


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
    rest = [f["id"] for f in L.read_jsonl(L.FACTS) if set(f.get("point_ids", [])) & set(a.ids)]
    if rest:
        print(f"note: {', '.join(rest)} rest{'s' if len(rest) == 1 else ''} on a point in this conflict, and a fact cannot rest on a point in an "
              f"open conflict: facts.py check fails until it is closed. Have a second reader settle it now "
              f"(points.py resolve {c['id']} --resolution \"...\" --by <name>; add --not-a-conflict when only dates, scope or wording differ)",
              file=sys.stderr)


def cmd_resolve(a):
    conflicts = L.read_jsonl(L.CONFLICTS)
    c = next((x for x in conflicts if x["id"] == a.id), None)
    if not c:
        sys.exit(f"no conflict {a.id!r}")
    c.update(status="not-a-conflict" if a.not_a_conflict else "resolved", resolution=a.resolution.strip(), resolved_by=a.by.strip(),
             closed=L.TODAY)
    L.write_jsonl(L.CONFLICTS, [{k: x[k] for k in C_ORDER if k in x} for x in conflicts])
    print(json.dumps(c, ensure_ascii=False, indent=1))
    loose = [p["id"] for p in L.read_jsonl(L.POINTS) if p["id"] in c.get("point_ids", []) and p.get("status") != "checked"]
    if loose:
        print(f"note: {', '.join(loose)} {'is' if len(loose) == 1 else 'are'} not checked: the resolution rests on a reading nobody has confirmed", file=sys.stderr)
    for w in own_resolutions([c], L.read_jsonl(L.POINTS)):
        print("note: " + w[5:], file=sys.stderr)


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
                 + (f". These saved files are in formats the tools cannot read, so words in them cannot be quoted: {', '.join(unread[:6])}" if unread else "")
                 + (". In a Word file, text struck in tracked changes, headers, footnotes, comments and text boxes are not read and cannot be quoted"
                    if any(X.kind(f) in ("docx", "doc") for f in raws) else ""))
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


MONTHS = "January February March April May June July August September October November December".split()
ISO_DATE = re.compile(r"(?<![\w-])\d{4}-\d\d-\d\d(?![\w-])")
NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:[   ]\d{3})+|\d[\d.,]*\d|\d)(?!\w)")


def _readings(token):
    """The values a number as written can mean. 44.7 and 1,203 are plain; 6.000 may be six or six thousand, and 2,5 is
    the European 2.5, so an ambiguous form is accepted when either reading is in the evidence."""
    s = re.sub(r"[   ]", "", token)
    out = set()

    def add(x):
        try:
            out.add(decimal.Decimal(x).normalize())
        except decimal.InvalidOperation:
            pass
    dots, commas = s.count("."), s.count(",")
    groups = lambda sep: all(len(g) == 3 for g in s.split(sep)[1:])
    if dots and commas:                     # 1,234.56 or 1.234,56: the last mark is the decimal one
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        add(s.replace("," if dec == "." else ".", "").replace(dec, "."))
    elif commas:
        if groups(","):
            add(s.replace(",", ""))
        if commas == 1:
            add(s.replace(",", "."))
    elif dots:
        if dots == 1:
            add(s)
        if groups("."):
            add(s.replace(".", ""))
    else:
        add(s)
    return out


def _plain(x):
    """The one value a number written by a program means: a result value, a literal in the query."""
    try:
        return {decimal.Decimal(str(x)).normalize()}
    except decimal.InvalidOperation:
        return set()


def _written_out(text, dates, days_only=()):
    """text without the written forms of ISO dates (YYYY-MM or YYYY-MM-DD): 19 November 2026, Nov. 19, 2026,
    November 2026. Every day form goes first, so that one date's month and year do not take another's.
    days_only dates lose their day forms alone: the day a copy was fetched says nothing about its month's data."""
    forms = []
    for n, date in enumerate([*dates, *days_only]):
        m = re.fullmatch(r"(\d{4})-(\d\d)(?:-(\d\d))?", date or "")
        if m and 1 <= int(m.group(2)) <= 12:
            full = MONTHS[int(m.group(2)) - 1]
            month = full if len(full) <= 4 else rf"(?:{full}|{full[:3]}\.?|{full[:4]}\.?)"        # November, Nov, Nov., Sept.
            forms.append((m.group(1), month, m.group(3), n < len(dates)))
    for y, month, d, _ in forms:
        if d:
            day = rf"0?{int(d)}(?:st|nd|rd|th)?"
            text = re.sub(rf"\b{day} {month} {y}\b|\b{month} {day},? {y}\b", " ", text, flags=re.I)
    for y, month, d, whole in forms:
        if whole:
            text = re.sub(rf"\b{month} {y}\b", " ", text, flags=re.I)
    return text


def _stated(statement, date="", dates=(), fetched=()):
    """[(as written, readings)] for every number a statement gives. Left out: ordinals (1st), words that mix letters
    and digits (an award id, p1023), a reference such as Section 508, and a date written out when it is the point's
    own or one the evidence holds (dates)."""
    import check_reports as CR              # imported here: check_reports itself imports this module
    text, out = statement, []
    for d in ISO_DATE.findall(text):
        out.append((d, {d}))
    text = ISO_DATE.sub(" ", text)
    text = _written_out(text, [date, *sorted(dates)], sorted(fetched))
    text = CR.REF.sub(" ", text)
    text = re.sub(r"\b\d+(?:st|nd|rd|th)\b", " ", text)
    for k in re.finditer(r"(?<![\w.])(\d[\d.,]*)(?:[kKmMbB]n?)\b", text):        # 45k, 3M: the number still needs evidence
        out.append((k.group(0), _readings(k.group(1).rstrip(".,"))))
    text = re.sub(r"(?<![\w.])\d[\d.,]*(?:[kKmMbB]n?)\b", " ", text)
    text = re.sub(r"\b[A-Za-z]+(?:\.[A-Za-z]+)*-\d[\w-]*", " ", text)            # M-26-18, SA-CONTRIB-2026-269
    text = re.sub(r"\b(?=\w*[A-Za-z_])(?=\w*\d)\w+\b", " ", text)                # 75FCMC22F0001, p1023, visits_2019
    for k in NUMBER.finditer(text):
        out.append((k.group(1), _readings(k.group(1))))
    return out


def _sql_parts(sql):
    """(quoted strings, quoted names, what is left) of a query, comments dropped. Read left to right, so that `--`
    inside a string is not taken for a comment."""
    strings, names, rest = [], [], []
    for m in re.finditer(r"'((?:[^']|'')*)'|\"((?:[^\"]|\"\")*)\"|--[^\n]*|/\*.*?\*/|([^'\"/-]+|.)", sql, flags=re.S):
        if m.group(1) is not None:
            strings.append(m.group(1)), rest.append(" '' ")
        elif m.group(2) is not None:
            names.append(m.group(2)), rest.append(' "" ')
        else:
            rest.append(m.group(3) or " ")
    return strings, names, "".join(rest)


def _evidence(c, date=""):
    """(values, dates) a computed point's evidence holds: its result; the literals its query filters on (either side
    of a comparison, IN lists, BETWEEN) and what is inside its quoted strings and quoted column names; a year in an
    input file's name; the point's date and its year. A number the query only calculates with (100.0 * x,
    round(x, 1), LIMIT 20) is not evidence. dates are the ISO dates found, for dates the statement writes out."""
    have, dates = set(), set()
    for r in c["result"]:
        for v in r:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                have |= _plain(repr(abs(v)) if isinstance(v, int) else format(abs(v), ".15g"))     # 0.125 is not 125
            elif isinstance(v, str):
                dates |= set(ISO_DATE.findall(v))
                for k in NUMBER.finditer(ISO_DATE.sub(" ", v)):
                    have |= _readings(k.group(1))
    strings, names, bare = _sql_parts(c["sql"])
    for s in strings:
        dates |= set(ISO_DATE.findall(s))
        for k in NUMBER.finditer(ISO_DATE.sub(" ", s)):
            have |= _readings(k.group(1))
    for s in names:                         # SELECT "2023" FROM t: the column is named for its year
        for k in NUMBER.finditer(s):
            have |= _readings(k.group(1))
    num, op = r"-?(\d+(?:\.\d+)?)", r"(?:=|<>|!=|<=|>=|<|>)"
    lits = []
    for text in (bare, re.sub(rf"(?<!\w)\(\s*({num})\s*\)", r" \1 ", bare)):      # year = (2020), BETWEEN (2019) AND (2022)
        lits += re.findall(rf"{op}\s*{num}\b", text)
        lits += re.findall(rf"(?:^|\(|\b(?:WHERE|AND|OR|ON|WHEN|HAVING|NOT)\s)\s*{num}\s*{op}", text, flags=re.I)    # 2019 <= year
        for inner in re.findall(r"\bIN\s*\(([^()]*)\)", text, flags=re.I):
            lits += re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", inner)
        for lo, hi in re.findall(rf"\bBETWEEN\s+{num}\s+AND\s+{num}", text, flags=re.I):
            lits += [lo, hi]
    for x in lits:
        have |= _plain(x)
    for i in c.get("inputs", []):           # NST-EST2024-POP.xlsx: "the 2024 file"
        name = re.sub(r"\.\d{4}-\d\d-\d\d(?:-\d+)?(?=\.[^.]*$)", "", os.path.basename(i.get("path", "")))     # not page.2026-12-02.json, a later copy
        for y in re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", name):
            have |= _plain(y)
    for d in dates:                         # date >= '2026-01-01' is evidence for "in 2026"
        have |= {d} | _plain(d[:4])
    if date:
        have |= {date} | _plain(date[:4])
    return have, dates


def fetched_dates(c, rec):
    """The days the copies a computed point reads were fetched, from the record. A copy a person attached by hand
    carries the day it was attached, not fetched, and lends none."""
    words = _sql_parts(c.get("sql", ""))[2]         # a table the query never names lends no date
    paths = {i.get("path") for i in c.get("inputs", []) if re.search(rf"(?i)\b{re.escape(i.get('table', ''))}\b", words)}
    others = {i["source"] for i in c.get("inputs", []) if i.get("source")}      # a file of another source: its record holds the date
    caps = (rec or {}).get("captures", []) + [x for s in sorted(others) for x in T.records().get(s, {}).get("captures", [])]
    return {x["fetched"] for x in caps if x.get("path") in paths and ISO_DATE.fullmatch(x.get("fetched", "")) and not x.get("how")}


def unsupported_numbers(statement, c, date="", fetched=()):
    """Numbers the statement gives that are in neither the result, the query's filters nor the point's date.
    fetched: the days the input copies were fetched, which a statement may give as whole dates (never as a bare year)."""
    have, dates = _evidence(c, date)
    have |= set(fetched)
    return sorted({written for written, readings in _stated(statement, date, dates, fetched) if not readings & have})


def covers(theirs, mine):
    """Every row the point records is found, value for value, in a different row of the checker's result. The
    checker's rows may hold further columns, in any order; the number of rows must be the same."""
    if len(theirs) != len(mine):
        return False
    def key(v):                             # a list of names in one cell ("A, B") is the same list in another order or spacing
        v = T.tidy(v)
        if isinstance(v, str) and "," in v:
            v = ["list"] + sorted(x.strip() for x in v.split(",") if x.strip())
        return json.dumps(v, ensure_ascii=False)
    count = lambda r: collections.Counter(key(v) for v in r)
    have, need = [count(r) for r in theirs], [count(r) for r in mine]
    fits = [[i for i in range(len(have)) if not need[k] - have[i]] for k in range(len(need))]
    taken = {}                              # checker row -> point row, grown one augmenting path at a time

    def place(k, seen):
        for i in fits[k]:
            if i not in seen:
                seen.add(i)
                if i not in taken or place(taken[i], seen):
                    taken[i] = k
                    return True
        return False
    return all(place(k, set()) for k in range(len(need)))


def squash_sql(s):
    return re.sub(r"\s+", " ", s.strip().rstrip(";")).lower()


def run_or_exit(inputs, sql, notes=None):
    try:
        return T.run(T.absolute(inputs), sql, notes=notes)
    except T.Refused as x:
        sys.exit(str(x))


def cmd_compute(a):
    recs, points = L.read_jsonl(L.RECORDS), L.read_jsonl(L.POINTS)
    r = next((x for x in recs if x["id"] == a.source_id), None)
    if not r:
        sys.exit(f"no source {a.source_id!r}")
    if a.date and not EVENT.match(a.date):
        sys.exit("--date must be YYYY, YYYY-MM or YYYY-MM-DD")
    model = None
    if a.like:                              # the query of an earlier point, run on this source's file of the same name
        model = next((p for p in points if p["id"] == a.like and p.get("compute")), None)
        if not model:
            sys.exit(f"--like needs the id of a computed point; {a.like!r} is not one")
        if a.sql:
            sys.exit(f"--like takes its query from {a.like}; leave --sql out")
        a.sql = model["compute"]["sql"]
    elif not a.point:
        sys.exit("give the statement with --point \"...\"")
    elif not a.sql:
        sys.exit("give the query with --sql, or --like <point-id> to run an earlier point's query on this source")
    try:
        if model and not (a.file or a.table):
            files, inputs = T.data_files(r, L.Saved()), []
            if any(i.get("source") for i in model["compute"]["inputs"]):
                sys.exit(f"{a.like} reads files of more than one source: name the tables for {a.source_id} with --table "
                         "(tools/q points --blind " + a.like + " shows how it named them)")
            for i in model["compute"]["inputs"]:
                name = os.path.basename(i["path"])
                hits = [f for f in files if os.path.basename(f) == name]
                if len(hits) != 1:
                    sys.exit(f"{a.source_id} has {len(hits)} data files named {name} (the file {a.like} reads): name the file with --file, "
                             "or the tables with --table")
                inputs.append({k: v for k, v in i.items() if k in ("table", "at", "header_row")} | {"path": hits[0]})
        else:
            first = model["compute"]["inputs"][0] if model else {}
            inputs = T.inputs_for(r, L.Saved(), a.file, a.table, a.at or (first.get("at") if a.file else None),
                                  a.header_row or (first.get("header_row") if a.file else None))
    except T.Refused as x:
        sys.exit(str(x))
    if all(i.get("source") for i in inputs):
        sys.exit(f"none of the tables is a file of {a.source_id}: record the point on the source whose file it reads, and name "
                 "the other source's file with @source-id/")
    notes = []
    cols, rows = run_or_exit(inputs, a.sql, notes)
    if not T.solid(rows):
        sys.exit(f"the result is {T.render(cols, rows)}: a computed point needs at least one row and no NULL. An empty or NULL result "
                 "usually means a filter matched nothing; check the values with tools/q data")
    unnamed = [x for x in cols if not re.fullmatch(r"[A-Za-z_]\w*", x)]
    if unnamed:
        sys.exit(f"name every column with AS (for example ... AS share): {unnamed[0]!r} is an expression, and the column names are shown "
                 "to the checker in place of the query")
    for i in inputs:
        info = T.info_of(i)
        i.update(sha256=info["sha256"], rows=info["rows"])
    c = {"inputs": inputs, "sql": a.sql.strip(), "columns": cols, "result": rows}
    if model:
        c["like"] = model["compute"].get("like") or model["id"]         # the first of the series, however long the chain
        if not a.point:                     # a look before writing the statement: nothing is recorded
            return print(f"{a.like} says: {model['point']}\nIts query gives here: {T.render(cols, rows)}\n"
                         f"Nothing recorded. Add --point \"...\" with the statement for {a.source_id}.")
    extra = unsupported_numbers(a.point, c, a.date, fetched_dates(c, r))
    if extra:
        sys.exit(f"{', '.join(extra)} in the statement is not in the result ({T.render(cols, rows)}), the query or --date. A computed "
                 "point may only state numbers its evidence gives: round or scale in the query (round(x, 1), x / 1000000.0), "
                 "select the missing figure as another column, or take it out of the statement")
    if any(p.get("compute") and p["source_id"] == a.source_id and squash_sql(p["compute"]["sql"]) == squash_sql(a.sql)
           and norm(p["point"]) == norm(a.point) and p.get("status") != "rejected" for p in points):
        sys.exit("this point is already recorded")
    n = max([int(p["id"][1:]) for p in points if re.fullmatch(r"p\d+", p.get("id", ""))] or [0]) + 1
    p = {"id": f"p{n:03d}", "source_id": a.source_id, "point": a.point.strip(), "quote": T.render(cols, rows), "compute": c,
         "kind": a.kind, "status": "extracted", "path": own_path(inputs), "extracted_by": a.by, "added": L.TODAY}
    if a.date:
        p["date"] = a.date
    p = {k: p[k] for k in ORDER if k in p}
    with open(L.POINTS, "a", encoding="utf-8") as f:
        f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(json.dumps(p, ensure_ascii=False, indent=1))
    said = set().union(*[r for _, r in _stated(a.point, a.date or "")] or [set()])
    unsaid = [str(v) for r in rows for v in r if isinstance(v, (int, float)) and not _plain(format(abs(v), ".15g")) & said]
    if unsaid:
        notes.append(f"the result holds values the statement does not give ({', '.join(unsaid[:6])}). A checker must reproduce every "
                     "recorded value: select only what the statement states, or state it")
    folders = {os.path.dirname(L.P(i["path"])) for i in inputs}
    documented = any(re.search(r"readme|codebook|dictionar|columns|schema|metadata|method", f, re.I)
                     for d in folders if os.path.isdir(d) for f in os.listdir(d))
    if not documented:                      # what a column means must come from the dataset's own documentation, not its name
        notes.append("this source has no README, codebook or data dictionary beside its data file. A checker returns a statement that "
                     "explains what a column means without support: name the column you used in the statement and claim no more than "
                     "it holds, or save the dataset's own documentation as a source")
    for note in notes:
        print("note: " + note, file=sys.stderr)


def own_path(inputs):
    """The file a computed point is filed under: the first of its inputs that is its own source's."""
    return next((i["path"] for i in inputs if not i.get("source")), inputs[0]["path"])


def nine(rows):
    """A result as the tools recorded it before v0.3.1: numbers at nine significant digits."""
    return [[T.tidy(float(f"{v:.9g}")) if isinstance(v, (int, float)) and not isinstance(v, bool) else v for v in r] for r in rows]


def computed_problems(p, r, saved):
    """(problems, counted): re-run a computed point's query, and its checker's, on the files as they are now.
    counted is False when a file is not on disk, so nothing can be said."""
    pid, c, bad = p["id"], p["compute"], []
    if not isinstance(c, dict) or any(k not in c for k in ("inputs", "sql", "columns", "result")) or not c["inputs"]:
        return [f"{pid}: compute needs inputs, sql, columns and result"], True
    held = lambda x: {f for i in x.get("local", []) + x.get("captures", []) for f in saved.files(i["path"])}
    own = held(r)
    every = c["inputs"] + (c.get("check_inputs") or [])     # the checker may have named tables of their own
    for i in every:
        if i.get("source"):                 # a file of another source, named with @source-id/
            if i["source"] not in T.records():
                return [f"{pid}: reads {i.get('path')} of source {i['source']}, which is no longer recorded"], True
            if i.get("path") not in held(T.records()[i["source"]]):
                return [f"{pid}: {i.get('path')} is not one of the saved files of {i['source']}"], True
        elif i.get("path") not in own:
            return [f"{pid}: {i.get('path')} is not one of the saved files of {r['id']}"], True
    if not any(not i.get("source") for i in c["inputs"]):
        return [f"{pid}: none of its tables is a file of {r['id']}, the source it is recorded on"], True
    if not all(os.path.isfile(L.P(i["path"])) for i in every):
        return [], False
    try:
        cols, rows = T.run(T.absolute(c["inputs"]), c["sql"])
    except T.Refused as x:
        return [f"{pid}: its query is refused: {x}"], True
    old = False                             # v0.3.0 recorded nine significant digits: on the very file it was recorded from,
    if rows != c["result"] and nine(rows) == c["result"]:       # the same query can only have given the same figure
        old = all(i.get("sha256") and T.info_of(i)["sha256"] == i["sha256"] for i in c["inputs"])
        rows = c["result"] if old else rows
    if rows != c["result"] or cols != c["columns"] or T.render(cols, rows) != p["quote"]:
        moved = [i["path"] for i in c["inputs"] if i.get("sha256") and T.info_of(i)["sha256"] != i["sha256"]]
        return [f"{pid}: the result no longer reproduces from {', '.join(moved or [i['path'] for i in c['inputs']])}: recorded {p['quote']!r}, now "
                f"{T.render(cols, rows)!r} (the file changed, or the record was edited by hand)"], True
    extra = unsupported_numbers(p["point"], c, p.get("date", ""), fetched_dates(c, r))
    if extra:
        bad.append(f"{pid}: {', '.join(extra)} in its statement is not in the result, the query's filters or the point's date")
    if p["status"] == "checked":
        if not c.get("check_sql"):
            bad.append(f"{pid}: a computed point is checked with a second query (points.py review --status checked --sql ...)")
        elif squash_sql(c["check_sql"]) == squash_sql(c["sql"]):
            bad.append(f"{pid}: the checker's query is the point's own query")
        else:
            try:
                _, again = T.run(T.absolute(c.get("check_inputs") or c["inputs"]), c["check_sql"])
                if not covers(nine(again) if old else again, rows):
                    bad.append(f"{pid}: the checker's query now gives {T.render(cols, again)!r}, the point's {p['quote']!r}")
            except T.Refused as x:
                bad.append(f"{pid}: the checker's query is refused: {x}")
    return bad, True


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
    if p.get("compute"):
        rec = next((r for r in L.read_jsonl(L.RECORDS) if r["id"] == p["source_id"]), None)
        extra = unsupported_numbers(a.point, p["compute"], p.get("date", ""), fetched_dates(p["compute"], rec))
        if extra:
            sys.exit(f"{', '.join(extra)} in the statement is not in the result ({p['quote']}), the query or the point's date. "
                     f"A new figure needs a new result: points.py requery {p['id']} --sql \"...\" --point \"...\"")
        p["compute"].pop("check_sql", None), p["compute"].pop("check_inputs", None)     # the new wording needs its own second query
    p.update(point=a.point.strip(), status="extracted")
    for k in ("checked_by", "check", "returned"):
        p.pop(k, None)
    save(points)
    print(json.dumps({k: p[k] for k in ORDER if k in p}, ensure_ascii=False, indent=1))
    if not p.get("compute"):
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
    earlier = [int(m.group(1)) for m in re.finditer(r"^\|\s*(\d+)\s*\|.*returned for rewording.*\(point " + re.escape(p["id"]) + r",", text, re.M)]
    if earlier and not result.startswith("returned"):
        result += f"; after the return in #{earlier[-1]}"
    seen = esc(saw) if saw else f"\"{esc(p['quote'])}\""          # the stored quote is verbatim; what a checker adds is their account
    with open(full, "a", encoding="utf-8") as f:
        f.write(("" if text.endswith("\n") else "\n") + f"| {n} | {esc(p['point'])} | {p['source_id']} | {seen} | "
                f"{esc(result)} (point {p['id']}, {'returned' if result.startswith('returned') else 'checked'} by {esc(p.get('checked_by', ''))}) |\n")
    return f"{rel} #{n}"


def _log_text(path, ref):
    """The log row a reference such as "notes/v.md #3" names, or ""."""
    n = ref.rsplit("#", 1)[-1].strip()
    try:
        with open(L.P(path), encoding="utf-8") as f:
            return next((l for l in f if l.startswith(f"| {n} |")), "")
    except OSError:
        return ""


def cmd_review(a):
    points = L.read_jsonl(L.POINTS)
    p = next((x for x in points if x["id"] == a.id), None)
    if not p:
        sys.exit(f"no point {a.id!r}")
    if a.status in ("checked", "returned") and a.by == p.get("extracted_by"):
        sys.exit(f"{a.by!r} extracted this point; it must be checked by a different reader: another person or a fresh agent "
                 "given only the point ids, never the extractor under another name")
    if a.status == "returned":             # the same return to the same log; a second reader, or another log, is a new row
        done = bool(a.log) and (p.get("returned") or "").startswith(a.log.strip() + " #") and a.result is not None \
            and a.result.strip() in _log_text(a.log, p["returned"])
    else:
        done = p.get("status") == a.status and p.get("checked_by") == a.by \
            and (not a.log or (p.get("check") or "").startswith(a.log.strip() + " #"))
    if done:                               # a retried command must not write a second log row for the same review
        ref = p.get("returned") if a.status == "returned" else p.get("check")
        print(json.dumps({"id": p["id"], "status": p["status"], "already_recorded": ref or True,
                          "note": "this review is already recorded; nothing was written" if a.status != "returned" else
                                  "already returned for rewording; nothing was written. Its extractor rewords it "
                                  "(points.py reword), then it is checked again"}, ensure_ascii=False, indent=1))
        return
    if a.status == "returned":             # the copy supports something, but not the point as worded: logged, not decided
        if not (a.log and a.result):
            sys.exit("--status returned needs --log and --result \"what the copy supports\"; the point stays unchecked "
                     "until its extractor rewords it (points.py reword) and it is checked again")
        if p.get("compute") and a.sql and not a.saw:        # the checker's differing query and result go in the log
            inputs = p["compute"]["inputs"]
            if a.file or a.table or a.at or a.header_row:   # the checker may bring another file as evidence
                r = next((x for x in L.read_jsonl(L.RECORDS) if x["id"] == p["source_id"]), None)
                try:
                    inputs = T.inputs_for(r, L.Saved(), a.file, a.table, a.at, a.header_row)
                except T.Refused as x:
                    sys.exit(str(x))
            cols, theirs = run_or_exit(inputs, a.sql)
            a.saw = f"computed: {p['quote']}; the checker's query gave {T.render(cols, theirs)}: {a.sql.strip()}"
        ref = p["returned"] = log_row(a.log, dict(p, checked_by=a.by), "returned for rewording: " + a.result, a.saw)
        was_checked = p.get("status") == "checked"      # a later reader found the wording wrong: the earlier check no longer stands
        if was_checked:
            p["status"] = "extracted"
            for k in ("checked_by", "check"):
                p.pop(k, None)
        facts = [f["id"] for f in L.read_jsonl(L.FACTS) if p["id"] in f.get("point_ids", [])] if was_checked else []
        save(points)
        note = "logged; the point stays unchecked until its extractor rewords it and it is checked again"
        if was_checked:
            note = "logged; the point was checked before and is unchecked again until its extractor rewords it and it is checked again"
        if facts:
            note += f". {', '.join(facts)} rest{'s' if len(facts) == 1 else ''} on it: add a corrected point, have it checked and put it in the fact"
        print(json.dumps({"id": p["id"], "status": p["status"], "result": "returned for rewording", "returned": ref, "note": note},
                         ensure_ascii=False, indent=1))
        return
    c = p.get("compute")
    if c and a.status == "checked":
        if not a.sql:
            sys.exit(f"{a.id} is computed from data: check it with your own query, written from the statement alone "
                     f"(tools/q points --blind {a.id}), as --sql \"SELECT ...\"")
        if squash_sql(a.sql) == squash_sql(c["sql"]):
            sys.exit("that is the point's own query; a check is a query written separately")
        inputs = c["inputs"]
        if a.file or a.table or a.at or a.header_row:
            r = next((x for x in L.read_jsonl(L.RECORDS) if x["id"] == p["source_id"]), None)
            try:
                inputs = T.inputs_for(r, L.Saved(), a.file, a.table, a.at, a.header_row)
            except T.Refused as x:
                sys.exit(str(x))
        for i in c["inputs"] + inputs:
            if not os.path.isfile(L.P(i["path"])):
                sys.exit(f"{i['path']} is not on this disk: a computed point is checked against the saved file")
        _, mine = run_or_exit(c["inputs"], c["sql"])
        cols, theirs = run_or_exit(inputs, a.sql)
        if not T.solid(theirs) or not covers(theirs, mine):
            sys.exit(f"your query gives {T.render(cols, theirs)}, which does not hold what the point records. It needs {len(mine)} "
                     f"row{'s' if len(mine) != 1 else ''} and, in each, every value the point records (a name or label as well as a number); further columns, other names and "
                     "another order are fine. The figures the statement takes from the data are what the point records, so select each "
                     "of them as a column, rounded as the statement gives it. If your figures differ from the statement's, return the "
                     "point: --status returned --sql \"...\" --log notes/verification-<round>.md --result \"what the data gives\"")
        c["check_sql"] = a.sql.strip()
        same = lambda x: [(i["table"], i["path"], i.get("at"), i.get("header_row")) for i in x]
        if same(inputs) != same(c["inputs"]):
            c["check_inputs"] = inputs
        a.saw = a.saw or f"computed: {p['quote']}; the checker's own query gave the same: {a.sql.strip()}"
        yours = T.render(cols, theirs)
    elif a.sql:
        sys.exit("--sql goes with --status checked or returned, on a computed point")
    earlier = (p.get("checked_by"), p.get("check")) if p.get("status") == "checked" and p.get("checked_by") != a.by else None
    p.update(status=a.status, checked_by=a.by)
    p.pop("returned", None)
    if a.check:
        p["check"] = a.check
    if a.log:
        p["check"] = log_row(a.log, p, a.result or ("confirmed" if a.status == "checked" else "not supported"), a.saw)
    save(points)
    shown = dict(p, compute={k: v for k, v in c.items() if k != "sql"}) if c else p    # a checker with more points to do does not see the author's query
    if c and a.status == "checked":
        shown = dict(shown, your_result=yours)
    if earlier:                          # a second reader's review: the record names one checker, the log keeps both rows
        shown = dict(shown, replaces=f"the check by {earlier[0]}" + (f" ({earlier[1]})" if earlier[1] else "")
                     + "; its row stays in its verification log")
    print(json.dumps(shown, ensure_ascii=False, indent=1))
    print(f"recorded: {p['id']} {a.status} by {a.by}" + (f" ({p['check']})" if p.get("check") else ""), file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add"); s.add_argument("source_id")
    s.add_argument("--point", required=True); s.add_argument("--quote", required=True)
    s.add_argument("--kind", choices=KINDS, default="finding")
    s.add_argument("--by", default="unnamed", help="who extracted it (default unnamed); the checker must be someone else")
    s.add_argument("--date")
    s = sub.add_parser("compute"); s.add_argument("source_id")
    s.add_argument("--point", help="the statement; with --like it may be left out to see the result first")
    s.add_argument("--sql", help="one SELECT over the source's data files")
    s.add_argument("--like", metavar="POINT-ID", help="instead of --sql: run an earlier computed point's query on this source's file of the "
                                                      "same name (a measurement repeated into a new dataset)")
    s.add_argument("--file", help="the data file whose path holds this text (table t); not needed when the source has one data file")
    s.add_argument("--at", help='where the rows are inside the file: a dot path in a JSON file, such as "dataset"; a sheet of a workbook')
    s.add_argument("--header-row", help="XLSX: the row that holds the column names, when it is not the first")
    s.add_argument("--table", action="append", metavar="name=PART[::json.path or sheet]", help="a named table, for a query over several files; repeat")
    s.add_argument("--kind", choices=KINDS, default="number")
    s.add_argument("--by", default="unnamed", help="who worked it out (default unnamed); the checker must be someone else")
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
    s.add_argument("--sql", help="for a computed point: your own SELECT, written from the statement alone; it must give the same rows")
    s.add_argument("--file", help="with --sql: run it over another of the source's data files than the point's (table t)")
    s.add_argument("--at", help="with --file: dot path to the rows inside a JSON file, or a sheet of a workbook")
    s.add_argument("--header-row", help="XLSX: the row that holds the column names")
    s.add_argument("--table", action="append", metavar="name=PART[::json.path]",
                   help="with --sql: name the tables yourself, to bring in another of the source's files, or one of another source (name=@source-id/FILE); repeat. Without --file or "
                        "--table the query runs over the point's own tables")
    s = sub.add_parser("reword"); s.add_argument("id"); s.add_argument("--point", required=True)
    s = sub.add_parser("withdraw"); s.add_argument("id")
    s = sub.add_parser("recheck"); s.add_argument("sources", nargs="*")
    s = sub.add_parser("requote"); s.add_argument("id"); s.add_argument("--quote", required=True)
    s = sub.add_parser("recompute"); s.add_argument("id"); s.add_argument("--point", help="the corrected statement, when its numbers changed")
    s = sub.add_parser("keep"); s.add_argument("id"); s.add_argument("--reason", required=True)
    s = sub.add_parser("conflict"); s.add_argument("ids", nargs="+"); s.add_argument("--about", required=True)
    s = sub.add_parser("resolve"); s.add_argument("id"); s.add_argument("--resolution", required=True)
    s.add_argument("--by", required=True, help="who decided; a conflict closed by the extractor of one of its points is listed by check "
                   "until a second reader closes it again under their own name")
    s.add_argument("--not-a-conflict", action="store_true")
    s = sub.add_parser("requery"); s.add_argument("id"); s.add_argument("--sql", required=True)
    s.add_argument("--point", help="the corrected statement, when the new result no longer carries the old one's numbers")
    s.add_argument("--file"); s.add_argument("--at"); s.add_argument("--header-row")
    s.add_argument("--table", action="append", metavar="name=PART[::json.path or sheet]")
    sub.add_parser("check")
    a = ap.parse_args()
    if a.cmd != "check":
        lock()
    if a.cmd == "add":
        cmd_add(a)
    elif a.cmd == "compute":
        cmd_compute(a)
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
    elif a.cmd == "recompute":
        cmd_recompute(a)
    elif a.cmd == "keep":
        cmd_keep(a)
    elif a.cmd == "conflict":
        cmd_conflict(a)
    elif a.cmd == "resolve":
        cmd_resolve(a)
    elif a.cmd == "requery":
        cmd_requery(a)
    else:
        points, conflicts = L.read_jsonl(L.POINTS), L.read_jsonl(L.CONFLICTS)
        bad, verified, unchecked = problems(points, L.read_jsonl(L.RECORDS))
        bad += conflict_problems(conflicts, points)
        for b in bad + own_resolutions(conflicts, points):
            print(b)
        print(f"POINT PROBLEMS: {len(bad)} (points {len(points)}, quotes found {verified}, not checkable {unchecked}, "
              f"conflicts {len(conflicts)}, open {sum(c.get('status') == 'open' for c in conflicts)})")
        print(f"STALE POINTS: {sum(is_stale(p) for p in points)}")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
