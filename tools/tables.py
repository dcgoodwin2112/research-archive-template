#!/usr/bin/env python3
"""Saved data files as tables, and read-only queries over them. A library: the commands are `tools/q data`
(explore a source's data files) and `tools/points.py compute` (record a figure worked out from them).

Formats: CSV, TSV, JSON (an array of objects, or one object as one row; `at` is the dot path to the rows, such as
"dataset" or "results.0.items"), JSONL and XLSX (`at` is the sheet's name or position, the first sheet when not
given; `header_row` is the row that holds the column names, 1 when not given). How values load:
- CSV and TSV: a cell is a number only when it is written as a plain number with no leading zero (075 and 1,200
  and 12% stay text; cast them in the query). An empty cell is NULL. A row longer than the header is refused.
- XLSX: what the file stores, not what Excel displays: a date is its serial number, a percentage its fraction, a
  formula its last saved result; text stays text. See tools/xlsx.py.
- JSON: values keep their JSON types (a string of digits stays text); true and false are 1 and 0; null is NULL;
  an object or array inside a row is stored as JSON text for json_extract and json_each.
- Column names: characters other than letters, digits and _ become _ ("Award Amount" is Award_Amount, "@type" is
  _type); a repeated name gets _2, _3. `tools/q data` prints the names to use.
- NULL covers an empty CSV cell, a JSON null and a key an object does not have; `tools/q data` counts them as empty.
A file is data, never code: it is parsed and loaded as values. Limits per file: archive.json "data_max_mb"
(default 50) and "data_max_rows" (default 1,000,000).

Queries (run): one SELECT over the named tables, in a private in-memory database. Only reading the input tables
and a fixed list of functions is allowed, so a query cannot write, attach a file, read the clock or draw a random
number; it is stopped after 5 seconds. A result is a figure or a short table: at most 20 rows, 8 columns and 600
characters, and more than one row needs ORDER BY (without it the order is not defined, so the result could not be
compared later). SQLite's round(x, -3) does not round to thousands: write round(x / 1000.0) * 1000.
`tools/q data --sql` shows up to 200 rows for looking at the data and says when a result is
too big to record. Refusals raise Refused with a message for the user.

Loaded tables are cached in data/cache/tables/ by the file's SHA-256, so a file is parsed once.
"""
import csv, hashlib, io, json, math, os, re, sqlite3, time

import lib as L

VERSION = 1
CACHE = L.P("data", "cache", "tables")
EXT = {".csv": "csv", ".tsv": "tsv", ".json": "json", ".jsonl": "jsonl", ".ndjson": "jsonl", ".xlsx": "xlsx"}
ROWS, COLS, CHARS, SECONDS = 20, 8, 600, 5
INT, FLOAT = re.compile(r"-?(0|[1-9]\d*)"), re.compile(r"-?(0|[1-9]\d*)\.\d+")
NAME = re.compile(r"[A-Za-z_]\w*")
LIKE_NUMBER = re.compile(r"[\s$€£(+-]*\.?\d[\d,.\s]*(?:[eE][+-]?\d+)?[%)]?\s*")      # 1,200  12%  075  $3.50: text that a reader takes for a number
FUNCTIONS = set("""abs round min max sum total avg count group_concat string_agg coalesce ifnull nullif iif length lower upper
    trim ltrim rtrim substr substring replace instr printf format like glob typeof sign ceil ceiling floor trunc unicode char hex quote
    json json_extract json_each json_tree json_array_length json_type json_valid json_array json_object json_quote -> ->>
    row_number rank dense_rank lag lead first_value last_value ntile""".split())


class Refused(Exception):
    """A file or query the rules above do not allow; the message is written for the person at the keyboard."""


def kind(path):
    return EXT.get(os.path.splitext(path)[1].lower())


_JSON = []


def _need():
    """Queries use SQLite's JSON functions. Builds before 3.38 have them only when compiled in (most are); the
    -> and ->> operators need 3.38."""
    if not _JSON:
        try:
            _JSON.append(sqlite3.connect(":memory:").execute("SELECT json_extract('{\"a\": 1}', '$.a')").fetchone() == (1,))
        except sqlite3.Error:
            _JSON.append(False)
    if not _JSON[0]:
        raise Refused(f"queries over data files need SQLite's JSON functions, which this Python's SQLite {sqlite3.sqlite_version} was built without")


def _limits():
    try:
        cfg = L.config()
    except (OSError, ValueError):
        cfg = {}
    return cfg.get("data_max_mb", 50), cfg.get("data_max_rows", 1_000_000)


def _names(header):
    out = []
    for i, c in enumerate(header):
        base = re.sub(r"\W", "_", str(c).strip()) or f"col{i + 1}"
        name, n = base, 2
        while name.lower() in (x.lower() for x in out):
            name, n = f"{base}_{n}", n + 1
        out.append(name)
    return out


def _cell(v):
    """A CSV cell as the value to store."""
    s = v.strip()
    if s == "":
        return None
    if INT.fullmatch(s) and abs(int(s)) < 2 ** 63:
        return int(s)
    if FLOAT.fullmatch(s):
        return float(s)
    return v


def _value(v):
    """A JSON value as the value to store."""
    if v is None or isinstance(v, str):
        return v
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v if abs(v) < 2 ** 63 else str(v)
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    return json.dumps(v, ensure_ascii=False)


def _text(path):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def _objects(items, rel):
    cols, rows = [], []
    if not all(isinstance(x, dict) for x in items):
        return ["value"], [[_value(x)] for x in items], {}
    for x in items:
        for k in x:
            if k not in cols:
                cols.append(k)
    return cols, [[_value(x.get(k)) for k in cols] for x in items], {}


def _read(path, at, header_row=None):
    """(header, rows, hints) for a data file. hints: for a JSON object, its keys that hold arrays, with lengths; for
    a workbook, its sheet names and how full the header row is."""
    rel, k = os.path.relpath(path, L.ROOT), kind(path)
    if not k:
        raise Refused(f"{rel}: not a format the tools can load as a table (CSV, TSV, JSON, JSONL, XLSX)")
    if header_row and k != "xlsx":
        raise Refused("--header-row is for XLSX files")
    if k == "xlsx":
        import xlsx
        max_mb, max_rows = _limits()
        if os.path.getsize(path) > max_mb * 1024 * 1024:
            raise Refused(f"{rel}: larger than {max_mb} MB (archive.json \"data_max_mb\")")
        try:
            header, rows, name, names = xlsx.read(path, at, header_row or 1, max_mb * 1024 * 1024, max_rows)
        except xlsx.Unreadable as x:
            raise Refused(f"{rel}: {x}")
        if len(header) > 1500:
            raise Refused(f"{rel}: {len(header)} columns; more than 1,500 is not a table these tools load")
        filled = sum(bool(h.strip()) for h in header)
        return _names(header), rows, {"sheets": names, "sheet": name, "header_cells": [filled, len(header)]}
    max_mb, max_rows = _limits()
    if os.path.getsize(path) > max_mb * 1024 * 1024:
        raise Refused(f"{rel}: larger than {max_mb} MB (archive.json \"data_max_mb\")")
    text = _text(path)
    if k in ("csv", "tsv"):
        if at:
            raise Refused("--at is for JSON files")
        csv.field_size_limit(1_000_000)
        reader = csv.reader(io.StringIO(text, newline=""), delimiter="\t" if k == "tsv" else ",")
        try:
            header = next(reader, None)
            if not header:
                raise Refused(f"{rel}: no header row")
            if len(header) > 1500:
                raise Refused(f"{rel}: {len(header)} columns; more than 1,500 is not a table these tools load")
            rows, n = [], len(header)
            for r in reader:
                if not any(c.strip() for c in r):
                    continue
                if len(r) > n:
                    raise Refused(f"{rel} line {reader.line_num}: {len(r)} cells where the header has {n}; the file is not a clean table")
                rows.append([_cell(c) for c in r + [""] * (n - len(r))])
        except csv.Error as x:
            raise Refused(f"{rel} line {reader.line_num}: not readable as a table ({x})")
        hints = {}
    elif k == "jsonl":
        if at:
            raise Refused("--at is for JSON files, not JSONL")
        try:
            items = [json.loads(line) for line in text.split("\n") if line.strip()]
        except ValueError as x:
            raise Refused(f"{rel}: a line is not valid JSON ({x})")
        header, rows, hints = _objects(items, rel)
    else:
        try:
            doc = json.loads(text)
        except ValueError as x:
            raise Refused(f"{rel}: not valid JSON ({x})")
        for key in [p for p in (at or "").split(".") if p]:
            try:
                doc = doc[int(key)] if isinstance(doc, list) else doc[key]
            except (KeyError, IndexError, ValueError, TypeError):
                raise Refused(f"{rel}: nothing at {at!r} (stopped at {key!r})")
        if isinstance(doc, list):
            header, rows, hints = _objects(doc, rel)
        elif isinstance(doc, dict):
            header, rows, _ = _objects([doc], rel)
            rows_in = lambda v: isinstance(v, list) and v and all(isinstance(x, dict) for x in v)
            hints = {key: len(v) for key, v in doc.items() if rows_in(v)}
            hints.update({f"{key}.{k2}": len(v2) for key, v in doc.items() if isinstance(v, dict) for k2, v2 in v.items() if rows_in(v2)})
        else:
            raise Refused(f"{rel}: the value at {at or 'the top'} is not an array or an object")
    if len(rows) > max_rows:
        raise Refused(f"{rel}: more than {max_rows:,} rows (archive.json \"data_max_rows\")")
    if not header:
        raise Refused(f"{rel}: no columns" + (f" at {at!r}" if at else ""))
    return _names(header), rows, hints


def load(path, at=None, header_row=None):
    """Cache database for a data file and what it holds: (cache path, {"rows", "columns", "types", "arrays"}).
    The cache has one table, t. types: per column, how many values are numbers, text or empty, and how many of the
    text values are written like numbers (1,200 or 12% or 075), which SQL arithmetic would misread."""
    _need()
    sha = L.sha256(path)
    place = f"{at or ''}\n{header_row or ''}"
    where = hashlib.sha256(place.encode("utf-8")).hexdigest()[:12] if place.strip() else "-"       # "a b" and "a_b" are different places
    cache = os.path.join(CACHE, f"{sha}.{where}.v{VERSION}.db")
    if os.path.isfile(cache):
        db = sqlite3.connect(f"file:{cache}?mode=ro", uri=True)
        try:
            info = json.loads(db.execute("SELECT value FROM _info").fetchone()[0])
        finally:
            db.close()
        return cache, dict(info, sha256=sha)
    cols, rows, hints = _read(path, at, header_row)
    types = {c: {"number": 0, "text": 0, "empty": 0, "number_like_text": 0} for c in cols}
    for r in rows:
        for c, v in zip(cols, r):
            types[c]["empty" if v is None else "text" if isinstance(v, str) else "number"] += 1
            if isinstance(v, str) and LIKE_NUMBER.fullmatch(v):
                types[c]["number_like_text"] += 1
    info = {"rows": len(rows), "columns": cols, "types": types, "arrays": hints}
    os.makedirs(CACHE, exist_ok=True)
    tmp = f"{cache}.{os.getpid()}.tmp"              # written whole, then moved: an overlapping run never sees half a table
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    try:
        db.execute("CREATE TABLE t (" + ", ".join('"' + c.replace('"', '""') + '"' for c in cols) + ")")
        db.executemany("INSERT INTO t VALUES (" + ",".join("?" * len(cols)) + ")", rows)
        db.execute("CREATE TABLE _info (value TEXT)")
        db.execute("INSERT INTO _info VALUES (?)", (json.dumps(info, ensure_ascii=False),))
        db.commit()
    except (sqlite3.Error, OverflowError) as x:
        db.close()
        os.remove(tmp)
        raise Refused(f"{os.path.relpath(path, L.ROOT)}: cannot be held as a table ({x})")
    finally:
        db.close()
    os.replace(tmp, cache)
    return cache, dict(info, sha256=sha)


_OPEN = {}


def _connect(inputs):
    """An in-memory database holding a copy of each input table, with the query rules installed. Kept per set of
    inputs for the life of the process, so a check that runs many queries over one file copies it once."""
    key = tuple((i["table"], os.path.abspath(i["path"]), i.get("at") or "", i.get("header_row") or 0, os.path.getmtime(i["path"])) for i in inputs)
    if key in _OPEN:
        return _OPEN[key]
    names = [i["table"] for i in inputs]
    for n in names:
        if not NAME.fullmatch(n) or n.lower().startswith("sqlite_") or [x.lower() for x in names].count(n.lower()) > 1:
            raise Refused(f"table name {n!r}: use letters, digits and _, each name once")
    con, types = sqlite3.connect(":memory:", cached_statements=0), {}     # a cached statement is not shown to the authorizer again
    for i in inputs:
        cache, info = load(i["path"], i.get("at"), i.get("header_row"))
        types[i["table"].lower()] = {c.lower(): (c, t) for c, t in info["types"].items()}
        con.execute("ATTACH DATABASE ? AS src", (cache,))
        con.execute(f'CREATE TABLE main."{i["table"]}" AS SELECT * FROM src.t')
        con.commit()
        con.execute("DETACH DATABASE src")
    state = {"read": set(), "cols": set(), "denied": "", "deadline": 0.0, "types": types}
    tables = {n.lower() for n in names}

    def allow(action, a1, a2, _db, _inner):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            if (a1 or "").lower() in tables:
                state["read"].add(a1.lower())
                state["cols"].add((a1.lower(), (a2 or "").lower()))
                return sqlite3.SQLITE_OK
            if (a1 or "").lower() in ("json_each", "json_tree"):
                return sqlite3.SQLITE_OK
            state["denied"] = f"reading {a1}"
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION:
            if (a2 or "").lower() in FUNCTIONS:
                return sqlite3.SQLITE_OK
            state["denied"] = f"the function {a2}()"
            return sqlite3.SQLITE_DENY
        state["denied"] = "anything but one SELECT over the input tables"
        return sqlite3.SQLITE_DENY

    con.set_authorizer(allow)
    con.set_progress_handler(lambda: time.monotonic() > state["deadline"], 20000)
    _OPEN[key] = (con, state, names)
    return _OPEN[key]


def tidy(v):
    """A result value in the form it is stored and compared: floats at 15 significant digits (what a double holds
    exactly, and enough to drop the noise of binary arithmetic), whole floats as integers."""
    if isinstance(v, float):
        if not math.isfinite(v):
            raise Refused("the result holds a value that is not a finite number")
        v = float(f"{v:.15g}")
        return int(v) if v == int(v) and abs(v) < 2 ** 53 else v
    if isinstance(v, (bytes, bytearray)):
        raise Refused("the result holds binary data")
    return v


def too_big(cols, rows, sql):
    """Why a result cannot stand as a computed point's evidence, or "" when it can."""
    if len(rows) > ROWS or len(cols) > COLS:
        return f"the result has more than {ROWS} rows or {COLS} columns: a result is a figure or a short table; aggregate, filter or LIMIT"
    if len(rows) > 1 and not re.search(r"\border\s+by\b", re.sub(r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'", " ", sql, flags=re.S), re.I):
        return "a result of more than one row needs ORDER BY, or its order is not defined and it cannot be compared later"
    if len(render(cols, rows)) > CHARS:
        return f"the result is longer than {CHARS} characters: select fewer or shorter columns"
    return ""


def run(inputs, sql, limits=True, notes=None, most=ROWS):
    """(columns, rows) of one SELECT over the inputs ([{"table", "path", "at"}]). Raises Refused.
    limits=False is for looking at the data (tools/q data): up to `most` rows come back and the size rules are not applied.
    notes, when given a list, receives a warning for each column the query read that mixes numbers with text or
    holds text written like numbers: arithmetic over such a column is quietly wrong."""
    _need()
    con, state, names = _connect(inputs)
    state.update(read=set(), cols=set(), denied="", deadline=time.monotonic() + SECONDS)
    try:
        cur = con.execute(sql.strip().rstrip(";"))
        if cur.description is None:
            raise Refused("the query returns nothing: write one SELECT")
        cols = [d[0] for d in cur.description]
        rows = [[tidy(v) for v in r] for r in cur.fetchmany(most + 1)]
    except (sqlite3.Error, sqlite3.Warning) as x:
        msg = str(x)
        if "interrupted" in msg:
            raise Refused(f"the query ran longer than {SECONDS} seconds and was stopped")
        if state["denied"] or "not authorized" in msg or "prohibited" in msg:
            raise Refused(f"not allowed: {state['denied'] or msg}. A query is one SELECT over the tables {', '.join(names)}, "
                          "with arithmetic, text, aggregate, window and JSON functions only (no clock, no random numbers, no writes)")
        raise Refused(f"sql error: {msg} (tables: {', '.join(names)})")
    if not state["read"]:
        raise Refused(f"the query reads none of the tables ({', '.join(names)}): a figure must come from the data")
    if notes is not None:
        for table, col in sorted(state["cols"]):
            name, t = state["types"].get(table, {}).get(col, (col, None))
            if (t and t["number_like_text"] and (t["number"] or 2 * t["number_like_text"] >= t["text"])
                    and not re.search(r"(?is)\b(cast|replace)\s*\((?:[^()]|\([^()]*\))*\b" + re.escape(name) + r"\b", sql)):   # already handled
                notes.append(f"column {name}: {t['number_like_text']} of its values are text written like numbers (such as 1,200 or 12% or 075) "
                             f"and {t['number']} are numbers. Sums and comparisons misread such text: strip the symbols and cast it, for "
                             f"example cast(replace(replace({name}, ',', ''), '$', '') AS REAL), or filter it out")
    if limits and too_big(cols, rows, sql):
        raise Refused(too_big(cols, rows, sql))
    return cols, rows[:most] if not limits else rows


def render(cols, rows):
    """A result as text: `share = 44.7` or `month = July, n = 1875; month = August, n = 2093`. Numbers are written
    without thousands separators so the report check reads them as it reads figures in prose."""
    def show(v):
        return "NULL" if v is None else str(v)
    return "; ".join(", ".join(f"{c} = {show(v)}" for c, v in zip(cols, r)) for r in rows) or "(no rows)"


def solid(rows):
    """True when a result can stand as evidence: at least one row and no NULL in it."""
    return bool(rows) and all(v is not None for r in rows for v in r)


def data_files(rec, saved):
    """Relative paths of a source's saved files that load as tables and are on disk, original copy and later ones."""
    out = []
    for p in [i["path"] for i in rec.get("local", [])] + [c["path"] for c in rec.get("captures", [])]:
        for rel in saved.files(p):
            if kind(rel) and rel not in out and os.path.isfile(L.P(rel)):
                out.append(rel)
    return out


def pick(files, want):
    """The one file `want` names: an exact relative path, or text found in exactly one path."""
    if want in files:
        return want
    hits = [f for f in files if want in f]
    if len(hits) != 1:
        raise Refused(f"{want!r} matches {len(hits)} of this source's data files" + (": " + ", ".join(hits[:6]) if hits else "")
                      + ". Name one by a part of its path that no other has (tools/q data <source-id> lists them)")
    return hits[0]


def short_name(path, files):
    """The shortest tail of a path that `pick` resolves to it among the source's files: page.json, or 2026-11/page.json
    when two folders hold a page.json."""
    parts = path.split("/")
    for n in range(1, len(parts) + 1):
        tail = "/".join(parts[-n:])
        if [f for f in files if tail in f] == [path]:
            return tail
    return path


def place(i):
    """The part of an input that says where in the file its rows are, for messages: " at dataset", " (header row 2)"."""
    return (f" at {i['at']}" if i.get("at") else "") + (f" (header row {i['header_row']})" if i.get("header_row") else "")


def info_of(i):
    """What an input holds (see load); its path may be relative to the archive."""
    return load(i["path"] if os.path.isabs(i["path"]) else L.P(i["path"]), i.get("at"), i.get("header_row"))[1]


def inputs_for(rec, saved, file=None, tables=None, at=None, header_row=None):
    """The inputs a command line names, each a file among the source's own saved copies:
    --file PART [--at PATH] gives one table t; --table name=PART[::at] (repeatable) gives named tables;
    neither is allowed when the source has exactly one data file. `at` is a JSON path or a sheet;
    --header-row applies to every XLSX file named."""
    files = data_files(rec, saved)
    if not files:
        raise Refused(f"{rec['id']} has no saved CSV, TSV, JSON, JSONL or XLSX file on disk")
    head = lambda p: {"header_row": int(header_row)} if header_row and kind(p) == "xlsx" else {}
    if header_row and (not str(header_row).isdigit() or int(header_row) < 1):
        raise Refused("--header-row takes the number of the row that holds the column names, counting from 1")
    if tables and (file or at):
        raise Refused("use --file (one table, t) or --table name=FILE (several), not both; put a JSON path after :: in --table")
    if tables:
        out = []
        for spec in tables:
            name, _, rest = spec.partition("=")
            part, _, path = rest.partition("::")
            if not name or not part:
                raise Refused(f"--table {spec!r}: write name=FILE or name=FILE::json.path")
            chosen = pick(files, part)
            out.append({"table": name, "path": chosen, **({"at": path} if path else {}), **head(chosen)})
        return out
    if not file and len(files) > 1:
        raise Refused(f"{rec['id']} has {len(files)} data files: name one with --file (tools/q data {rec['id']} lists them)")
    chosen = pick(files, file) if file else files[0]
    if header_row and kind(chosen) != "xlsx":
        raise Refused("--header-row is for XLSX files")
    return [{"table": "t", "path": chosen, **({"at": at} if at else {}), **head(chosen)}]


def absolute(inputs):
    return [dict(i, path=L.P(i["path"])) for i in inputs]
