#!/usr/bin/env python3
"""Build data/archive.db (SQLite, FTS5) from the archive's text files. The database is disposable: never edit it.

Usage: python3 -I tools/build_db.py [--quiet]
Reads: archive.json, data/sources.jsonl, data/facts.jsonl, data/points.jsonl, data/questions.jsonl,
data/conflicts.jsonl, data/requirements.jsonl, data/captures.jsonl, saved copies under sources/ (as
data; a source directory that is not downloaded is described from the manifest and has no text), notes/**/*.md,
topics/*.md, reports/*.md, the root guides, and any CSV named in archive.json "tables".
Schema and examples: tools/q schema
"""
import csv, datetime, glob, json, os, re, sqlite3, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import extract_text as X
import tracker as TR

QUIET = "--quiet" in sys.argv
say = (lambda *a: None) if QUIET else (lambda *a: print(*a, file=sys.stderr))
GUIDES = ("GOAL.md", "README.md", "AGENTS.md", "METHOD.md")

SCHEMA = """
CREATE TABLE sources (
  id TEXT PRIMARY KEY, title TEXT, url TEXT, publisher TEXT, date TEXT,
  sort_date TEXT,                  -- YYYY-MM-DD, 00 for an unknown month or day; '' when undated
  modified TEXT, type TEXT, verification TEXT, primary_theme TEXT,
  themes TEXT, flags TEXT,         -- '; '-joined copies of the link tables
  origin TEXT,                     -- own | a name from archive.json "origins" | third-party
  archived INTEGER,                -- 1 when a saved copy exists
  link_only_reason TEXT, added TEXT, batch TEXT, checked TEXT, credibility_note TEXT, summary TEXT);
CREATE TABLE source_themes (source_id TEXT, theme TEXT, is_primary INTEGER);
CREATE TABLE source_flags (source_id TEXT, flag TEXT);
CREATE TABLE source_urls (source_id TEXT, url TEXT, label TEXT, is_primary INTEGER);
CREATE TABLE captures (            -- one row per saved file
  source_id TEXT, path TEXT, sha256 TEXT, bytes INTEGER,
  fetched TEXT,                    -- from the record when stated, else the date the file entered the manifest
  text_chars INTEGER,              -- NULL: not a text format or not downloaded; 0: no text extracted
  later_copy INTEGER,              -- 1: a copy kept by tools/recapture.py because the page changed
  how TEXT);                       -- 'saved by hand; ...' for a copy a person gave the archive, whose date is the day they say; '' when a request fetched it
CREATE TABLE docs (                -- one row per searchable chunk; text is in docs_fts (same rowid)
  id INTEGER PRIMARY KEY, kind TEXT,   -- record | source-copy | point | fact | question | requirement | topic | note | report | guide
  source_id TEXT, path TEXT, heading TEXT, origin TEXT, seq INTEGER, chars INTEGER);
CREATE VIRTUAL TABLE docs_fts USING fts5(title, heading, text,
  context,                         -- for source text: publisher, date and summary, so a chunk carries what it is from
  tokenize='porter unicode61');
CREATE TABLE facts (               -- from data/facts.jsonl
  id TEXT PRIMARY KEY, section TEXT, fact TEXT, as_of TEXT, caveat TEXT, check_ref TEXT,
  fast_changing INTEGER,
  recheck_by TEXT,                 -- YYYY-MM-DD, or '' when no recheck is scheduled
  added TEXT,                      -- date the fact was recorded; '' for facts older than this field
  secondary TEXT);                 -- why the fact rests on sources that are not verified; '' for ordinary facts
CREATE TABLE fact_sources (fact_id TEXT, source_id TEXT);
CREATE TABLE fact_points (fact_id TEXT, point_id TEXT);
CREATE TABLE points (              -- from data/points.jsonl: one statement per row, anchored to a quotation or a computed result
  id TEXT PRIMARY KEY, source_id TEXT, point TEXT,
  quote TEXT,                      -- the source's words; for a computed point, the query's result as text
  kind TEXT,
  status TEXT,                     -- extracted (not yet checked) | checked | rejected
  path TEXT,
  location TEXT,                   -- section heading or "Page N" where the quote sits; '' when unknown
  extracted_by TEXT, checked_by TEXT, check_ref TEXT, added TEXT,
  gone_from TEXT, gone_on TEXT,    -- newest copy that no longer holds the quote, and when that was noticed; '' otherwise
  historical TEXT,                 -- reason the point is kept although the page no longer says it; '' otherwise
  stale INTEGER,                   -- 1: quote gone from the newest copy and not yet settled
  event_date TEXT,                 -- when the thing described happened (YYYY, YYYY-MM or YYYY-MM-DD); '' if undated
  computed INTEGER,                -- 1: worked out from a data file by a query (tools/points.py compute), not quoted
  input_paths TEXT,                -- computed: the data files queried, '; '-joined; '' otherwise
  compute_sql TEXT,                -- computed: the query, shown once the point is checked ('' until then, so a checker writes their own)
  now_result TEXT,                 -- computed and stale: what the query gives on the newest copy; '' otherwise
  returned TEXT,                   -- log row of a checker's return for rewording, not yet acted on; '' otherwise
  like_point TEXT);                -- computed with the query of this earlier point (the same measurement on another dataset); '' otherwise
CREATE INDEX i_points_source ON points(source_id);
CREATE TABLE point_inputs (        -- the data files a computed point's query reads
  point_id TEXT, source_id TEXT,   -- the source the file belongs to: the point's own, or another named with @source-id/
  path TEXT);
CREATE TABLE questions (           -- from data/questions.jsonl: what the archive does not know yet
  id TEXT PRIMARY KEY, question TEXT, status TEXT,   -- open | answered | dropped
  theme TEXT, why TEXT, would_settle TEXT, answer TEXT, added TEXT, closed TEXT);
CREATE TABLE question_links (question_id TEXT, kind TEXT, ref_id TEXT);   -- kind: source (a lead) | fact | point
CREATE TABLE conflicts (           -- from data/conflicts.jsonl: points that cannot all be right
  id TEXT PRIMARY KEY, about TEXT, status TEXT,       -- open | resolved | not-a-conflict
  resolution TEXT, added TEXT, closed TEXT, resolved_by TEXT);
CREATE TABLE conflict_points (conflict_id TEXT, point_id TEXT);
CREATE TABLE requirements (        -- from data/requirements.jsonl: who must do what by when (tools/tracker.py)
  id TEXT PRIMARY KEY, kind TEXT,  -- requirement (set on others) | commitment (one party's own promise)
  text TEXT, status TEXT,          -- open | closed
  theme TEXT, set_by TEXT,
  due TEXT,                        -- YYYY, YYYY-MM or YYYY-MM-DD; '' if undated
  due_end TEXT,                    -- the last day that covers, as YYYY-MM-DD text: compare it with a date
  due_basis TEXT, due_note TEXT,   -- stated | computed (worked out from the text; the working is in due_note)
  added TEXT, closed TEXT, closed_reason TEXT);
CREATE TABLE requirement_points (requirement_id TEXT, point_id TEXT);   -- the key points that state it
CREATE TABLE requirement_parties ( -- one row for each party a requirement applies to
  requirement_id TEXT, party TEXT, seq INTEGER,
  state TEXT,                      -- met | claimed | not-met | not-found; '' when there is no evidence either way
  point_id TEXT,                   -- the key point behind the state ('' for not-found); unchecked: the state is a lead
  as_of TEXT, searched TEXT, note TEXT, marked TEXT);
CREATE TABLE requirement_history ( -- marks that were replaced or removed, and texts that were revised
  requirement_id TEXT, replaced TEXT, party TEXT,   -- party '' for an earlier text
  state TEXT, point_id TEXT, was TEXT);             -- was: the earlier text, or where a not-found mark had looked   -- overdue is not stored: due_end < today and state not met or claimed
CREATE TABLE topics (path TEXT PRIMARY KEY, title TEXT, chars INTEGER);   -- topics/*.md: cited syntheses
CREATE TABLE topic_cites (path TEXT, ref_id TEXT);                        -- the fact, point, question or conflict ids a page cites
CREATE TABLE do_not_quote (id INTEGER PRIMARY KEY, text TEXT);   -- bullets under "Do not quote" on the facts sheet
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX i_docs_source ON docs(source_id);
CREATE INDEX i_cap_source ON captures(source_id);
CREATE INDEX i_st ON source_themes(theme);
"""


def load_csv(db, table, path, extra):
    """Load a CSV as a table of its own columns (numbers stored as numbers), with a leading source_file column."""
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return 0
    cols = list(extra) + [re.sub(r"\W", "_", c.strip()) or f"col{i}" for i, c in enumerate(rows[0])]
    have = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
    if not have:
        db.execute(f'CREATE TABLE "{table}" (' + ", ".join(f'"{c}"' for c in cols) + ")")
        have = list(cols)
    for c in cols:                       # files of one table can differ by a column or two: keep the union
        if c not in have:
            db.execute(f'ALTER TABLE "{table}" ADD COLUMN "{c}"')
            have.append(c)

    def num(v):
        if re.fullmatch(r"-?\d+", v):
            return int(v)
        if re.fullmatch(r"-?\d+\.\d+", v):
            return float(v)
        return v
    n = len(rows[0])
    data = [list(extra.values()) + [num(v) for v in (r + [""] * n)[:n]] for r in rows[1:] if r]
    db.executemany(f'INSERT INTO "{table}" (' + ", ".join(f'"{c}"' for c in cols) + ") VALUES ("
                   + ",".join("?" * len(cols)) + ")", data)
    return len(data)


def main():
    t0 = time.time()
    cfg = L.config()
    saved = L.Saved()
    tmp = f"{L.DB}.{os.getpid()}.tmp"     # one per process: two queries may both find the database out of date
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    doc_id = [0]

    def add_doc(kind, source_id, path, heading, origin, seq, title, text, context=""):
        doc_id[0] += 1
        db.execute("INSERT INTO docs VALUES (?,?,?,?,?,?,?,?)",
                   (doc_id[0], kind, source_id, path, heading, origin, seq, len(text)))
        db.execute("INSERT INTO docs_fts(rowid, title, heading, text, context) VALUES (?,?,?,?,?)",
                   (doc_id[0], title or "", heading or "", text, context))

    # ---------------------------------------------------------------- sources
    recs = L.read_jsonl(L.RECORDS)
    later = set()                             # copies kept after the first, because the page changed
    files, origin_of, title_of, context_of = {}, {}, {}, {}   # files: path -> [(source id, stated capture or None)]
    for r in recs:
        sid = r["id"]
        org = origin_of[sid] = L.origin(r, cfg)
        title_of[sid] = r["title"]
        context_of[sid] = f"{r['publisher']}. {r['date']}. {r['summary']}"
        local = [i["path"] for i in r.get("local", [])]
        present = [p for p in local if saved.exists(p)]
        db.execute("INSERT INTO sources VALUES (" + ",".join("?" * 20) + ")", (
            sid, r["title"], r["url"], r["publisher"], r["date"], r["sort_date"], r.get("modified"), r["type"],
            r["verification"], r["themes"][0], "; ".join(r["themes"]), "; ".join(r.get("flags", [])), org,
            int(bool(present)), r.get("link_only_reason") or "", r["added"], r.get("batch"), r.get("checked"),
            r["credibility_note"], r["summary"]))
        db.executemany("INSERT INTO source_themes VALUES (?,?,?)",
                       [(sid, t, int(i == 0)) for i, t in enumerate(r["themes"])])
        db.executemany("INSERT INTO source_flags VALUES (?,?)", [(sid, f) for f in r.get("flags", [])])
        db.execute("INSERT INTO source_urls VALUES (?,?,?,1)", (sid, r["url"], ""))
        db.executemany("INSERT INTO source_urls VALUES (?,?,?,0)",
                       [(sid, u["url"], u.get("label", "")) for u in r.get("other_urls", [])])
        add_doc("record", sid, "data/sources.jsonl", "", org, 0, r["title"],
                f"{r['summary']}\n\n{r['credibility_note']}\n\n{r['publisher']}. {r['date']}.")
        stated = {c["path"]: c for c in r.get("captures", [])}
        later |= {c for c in stated if c not in local}
        for p in local + [c for c in stated if c not in local]:
            for rel in saved.files(p):
                files.setdefault(rel, []).append((sid, stated.get(rel)))

    # ---------------------------------------------------------------- captures and source text
    hashed = []
    for rel in sorted(files):
        full = L.P(rel)
        if os.path.isfile(full):
            hashed.append((rel, full, (saved.man.get(rel) or {}).get("sha256") or L.sha256(full)))
        else:                               # not downloaded: described from the manifest, no text
            hashed.append((rel, None, saved.man[rel]["sha256"]))
    todo = [(full, sha) for rel, full, sha in hashed if full and X.kind(rel)]
    say(f"sources {len(recs)} | saved files {len(files)} | extracting text from {len(todo)} (cached by hash)")
    texts = X.extract_all(todo)
    no_text, little, left, cut = [], [], [], 0
    for rel, full, sha in hashed:
        sid = files[rel][0][0]              # text is indexed under the first record that links the file
        man = saved.man.get(rel) or {}
        size = os.path.getsize(full) if full else man["bytes"]
        seen = man.get("first_seen") or (datetime.date.fromtimestamp(os.path.getmtime(full)).isoformat() if full else "")
        text = texts.get(sha, "") if (full and X.kind(rel)) else None
        if text is not None and len(text) > X.MAX_CHARS:
            text, cut = text[:X.MAX_CHARS], cut + 1
        for osid, cap in files[rel]:
            db.execute("INSERT INTO captures VALUES (?,?,?,?,?,?,?,?)",
                       (osid, rel, sha, size, (cap or {}).get("fetched") or seen, None if text is None else len(text),
                        int(rel in later), (cap or {}).get("how", "")))
        if text is None:
            continue
        if not text.strip():
            no_text.append(rel)
            continue
        if X.kind(rel) == "html" and size > 20000 and len(text) < 500:
            little.append(rel)
        if X.kind(rel) == "html" and X.left_out_cached(sha) >= 1000:
            left.append(f"{rel} ({X.left_out_cached(sha):,})")
        n = 0
        for heading, body in X.md_sections(text):
            for ch in X.chunks(body):
                add_doc("source-copy", sid, rel, heading, origin_of[sid], n, title_of[sid], ch,
                        (context_of[sid] + " " + X.joined_words(ch)).strip())
                n += 1

    # ---------------------------------------------------------------- notes, reports, guides
    md = []
    for d, _, ff in os.walk(L.P("notes")):
        md += [(os.path.join(d, f), "note") for f in sorted(ff) if f.endswith(".md")]
    md += [(p, "report") for p in sorted(glob.glob(L.P("reports", "*.md")))
           if os.path.abspath(p) != os.path.abspath(L.SHEET)]     # the generated facts sheet repeats the fact rows
    md += [(p, "topic") for p in sorted(glob.glob(L.P("topics", "*.md"))) if os.path.basename(p) != "README.md"]
    md += [(L.P(f), "guide") for f in GUIDES if os.path.isfile(L.P(f))]
    for path, kind in md:
        rel = os.path.relpath(path, L.ROOT)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        title = (re.search(r"^#\s+(.*)", text, re.M) or [None, os.path.basename(rel)])[1]
        if kind == "topic":
            text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
            db.execute("INSERT INTO topics VALUES (?,?,?)", (rel, title, len(text)))
            ids = dict.fromkeys(i.strip() for m in re.finditer(r"\[((?:[fpqcr]\d{3,})(?:\s*,\s*[fpqcr]\d{3,})*)\](?!\()", text)
                                for i in m.group(1).split(","))
            db.executemany("INSERT INTO topic_cites VALUES (?,?)", [(rel, i) for i in ids])
        n = 0
        for heading, body in X.md_sections(text):
            for ch in X.chunks(body):
                add_doc(kind, None, rel, heading, "own", n, title, ch)
                n += 1

    # ---------------------------------------------------------------- facts
    facts = L.read_jsonl(L.FACTS)
    for f in facts:
        db.execute("INSERT INTO facts VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (f["id"], f["section"], f["fact"], f["as_of"], f.get("caveat", ""), f["check"],
                    int(bool(f.get("fast_changing"))), f.get("recheck_by") or "", f.get("added", ""), f.get("secondary", "")))
        db.executemany("INSERT INTO fact_sources VALUES (?,?)", [(f["id"], s) for s in f["source_ids"]])
        db.executemany("INSERT INTO fact_points VALUES (?,?)", [(f["id"], x) for x in f.get("point_ids", [])])
        add_doc("fact", None, "data/facts.jsonl", f["id"], "own", 0, f["section"],
                f"{f['fact']}\n\n{f.get('caveat', '')}",
                " ".join(f"{title_of[s]}. {context_of[s]}" for s in f["source_ids"] if s in title_of))
    points = L.read_jsonl(L.POINTS)
    for x in points:
        c = x.get("compute") or {}
        db.execute("INSERT INTO points VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (x["id"], x["source_id"], x["point"], x["quote"], x.get("kind", "finding"), x["status"],
                    x.get("path"), x.get("where", ""), x.get("extracted_by"), x.get("checked_by"), x.get("check"), x.get("added"),
                    x.get("gone_from", ""), x.get("gone_on", ""), x.get("historical", ""),
                    int(bool(x.get("gone_from")) and not x.get("historical") and x["status"] != "rejected"),
                    x.get("date", ""), int(bool(c)),
                    "; ".join(i["path"] + (" at " + i["at"] if i.get("at") else "") + (f" (header row {i['header_row']})" if i.get("header_row") else "")
                              for i in c.get("inputs", [])),
                    c.get("sql", "") if x["status"] == "checked" else "", x.get("now", ""), x.get("returned", ""), c.get("like", "")))
        db.executemany("INSERT INTO point_inputs VALUES (?,?,?)",
                       [(x["id"], n.get("source") or x["source_id"], n["path"]) for n in c.get("inputs", [])])
        if x["status"] != "rejected" and x["source_id"] in title_of:
            add_doc("point", x["source_id"], "data/points.jsonl", x["id"], origin_of[x["source_id"]], 0,
                    title_of[x["source_id"]], f"{x['point']}\n\n{x['quote']}", context_of[x["source_id"]])
    questions, conflicts = L.read_jsonl(L.QUESTIONS), L.read_jsonl(L.CONFLICTS)
    for x in questions:
        db.execute("INSERT INTO questions VALUES (?,?,?,?,?,?,?,?,?)",
                   (x["id"], x["question"], x["status"], x.get("theme", ""), x.get("why", ""), x.get("would_settle", ""),
                    x.get("answer", ""), x.get("added"), x.get("closed", "")))
        for kind, key in (("source", "source_ids"), ("fact", "fact_ids"), ("point", "point_ids")):
            db.executemany("INSERT INTO question_links VALUES (?,?,?)", [(x["id"], kind, r) for r in x.get(key, [])])
        add_doc("question", None, "data/questions.jsonl", x["id"], "own", 0, x["status"] + " question",
                "\n\n".join(t for t in (x["question"], x.get("why"), x.get("would_settle"), x.get("answer")) if t))
    for x in conflicts:
        db.execute("INSERT INTO conflicts VALUES (?,?,?,?,?,?,?)",
                   (x["id"], x["about"], x["status"], x.get("resolution", ""), x.get("added"), x.get("closed", ""), x.get("resolved_by", "")))
        db.executemany("INSERT INTO conflict_points VALUES (?,?)", [(x["id"], i) for i in x["point_ids"]])
    requirements, party_names = TR.load(), TR.labels()
    for x in requirements:
        db.execute("INSERT INTO requirements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (x["id"], x["kind"], x["text"], x["status"], x.get("theme", ""), x.get("set_by", ""), x.get("due", ""),
                    TR.due_end(x["due"]) if x.get("due") else "", x.get("due_basis", ""), x.get("due_note", ""),
                    x.get("added"), x.get("closed", ""), x.get("closed_reason", "")))
        db.executemany("INSERT INTO requirement_points VALUES (?,?)", [(x["id"], i) for i in x["point_ids"]])
        marks = {}
        for m in x.get("marks", []):        # one mark for each party; a second is a problem tracker.py check reports
            marks.setdefault(m["party"], m)
        for n, p in enumerate(x["applies_to"]):
            m = marks.get(p, {})
            db.execute("INSERT INTO requirement_parties VALUES (?,?,?,?,?,?,?,?,?)",
                       (x["id"], p, n, m.get("state", ""), m.get("point_id", ""), m.get("as_of", ""), m.get("searched", ""),
                        m.get("note", ""), m.get("added", "")))
        db.executemany("INSERT INTO requirement_history VALUES (?,?,?,?,?,?)",
                       [(x["id"], m.get("replaced", ""), m["party"], m["state"], m.get("point_id", ""), m.get("searched", ""))
                        for m in x.get("history", [])]
                       + [(x["id"], w.get("replaced", ""), "", "", "", w.get("text", "")) for w in x.get("was", [])])
        add_doc("requirement", None, "data/requirements.jsonl", x["id"], "own", 0, x["status"] + " " + x["kind"],
                "\n\n".join(t for t in (x["text"], "Applies to: " + ", ".join(p + (f" ({party_names[p]})" if party_names.get(p, p) != p else "") for p in x["applies_to"]),
                                        "Due " + TR.due_text(x) if x.get("due") else "", x.get("due_note"),
                                        x.get("closed_reason")) if t))
    if os.path.isfile(L.SHEET_TEMPLATE):
        on = False
        with open(L.SHEET_TEMPLATE, encoding="utf-8") as fh:
            for line in fh.read().split("\n"):
                if line.startswith("#"):
                    on = line.lstrip("# ").strip().lower() == "do not quote"
                elif on and line.startswith("- "):
                    db.execute("INSERT INTO do_not_quote(text) VALUES (?)", (line[2:],))

    # ---------------------------------------------------------------- own datasets (archive.json "tables")
    tables = {}
    for t in cfg.get("tables", []):
        name = re.sub(r"\W", "_", t["name"])
        for path in sorted(glob.glob(L.P(t["glob"]))):
            tables[name] = tables.get(name, 0) + load_csv(db, name, path, {"source_file": os.path.relpath(path, L.ROOT)})

    # ---------------------------------------------------------------- meta
    try:
        commit = subprocess.run(["git", "-C", L.ROOT, "rev-parse", "--short", "HEAD"], capture_output=True,
                                text=True).stdout.strip()
    except Exception:
        commit = ""
    one = lambda q: db.execute(q).fetchone()[0]
    pdfs = sum(1 for rel, full, _ in hashed if full and X.kind(rel) == "pdf")
    meta = {
        "built": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "git_commit": commit,
        "sources": len(recs), "sources_archived": one("SELECT coalesce(sum(archived), 0) FROM sources"),
        "saved_files": len(files), "saved_files_not_downloaded": sum(1 for _, full, _ in hashed if not full),
        "saved_files_no_text": len(no_text), "saved_files_little_text": len(little), "saved_files_text_left_out": len(left), "saved_files_text_cut": cut,
        "extract_version": X.VERSION, "doc_extractor": "textutil" if X.doc_tool() else "none: old-format .doc files have no text on this machine", "pdf_extractor": X.pdf_tool() or ("none: PDF text is not searchable" if pdfs else "none"),
        "docs": one("SELECT count(*) FROM docs"), "facts": len(facts), "points": len(points),
        "points_checked": sum(x["status"] == "checked" for x in points),
        "points_stale": one("SELECT count(*) FROM points WHERE stale = 1"),
        "questions_open": sum(x["status"] == "open" for x in questions),
        "requirements_open": sum(x["status"] == "open" for x in requirements),
        "build_started": repr(t0), "conflicts_open": sum(x["status"] == "open" for x in conflicts), "tables": json.dumps(tables),
        "no_text_files": json.dumps(no_text), "little_text_files": json.dumps(little), "text_left_out_files": json.dumps(left),
    }
    db.executemany("INSERT INTO meta VALUES (?,?)", [(k, str(v)) for k, v in meta.items()])
    db.commit()
    db.execute("INSERT INTO docs_fts(docs_fts) VALUES ('optimize')")
    db.commit()
    db.close()
    os.utime(tmp, (t0, t0))                             # dated at the start, before it is published: an input written during the
    os.replace(tmp, L.DB)                               # build is newer, so the next read rebuilds; so is an older build that lands last
    say(" | ".join(f"{k} {v}" for k, v in meta.items() if k not in ("build_started", "no_text_files", "little_text_files", "text_left_out_files")))
    say(f"built data/archive.db in {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
