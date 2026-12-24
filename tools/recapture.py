#!/usr/bin/env python3
"""Fetch a source's page again and record whether it changed.

Usage: python3 -I tools/recapture.py <id> [<id> ...]
       python3 -I tools/recapture.py --batch <name> [--dry-run]     every source added with that --batch
       python3 -I tools/recapture.py <id> --file PART [--url URL]   one file of a source that holds several: PART is
           a part of that file's path; --url is the address it came from when that is not the record's own
       python3 -I tools/recapture.py <id> --from-file PATH --fetched YYYY-MM-DD [--agent-browser]    no request: another copy of the same
           file that a person saved (an earlier one from a web archive, say), kept beside the others with the day it
           was captured. It is marked as placed by hand, and tools/q diff then compares it with the other copies.

- --dry-run fetches nothing and prints how many requests the run would make: say the number before a run of many.

- One GET per source with curl's own User-Agent (same rules as tools/add_source.py; a refusal is reported, not retried).
- With --file, the new copy is kept as a later copy of that one file (its capture names it in `of`), and only points
  quoted from that file are tested against it. An address given with --url is remembered for that file (`url` in its
  capture), so later runs need no --url. Without --file: a record with one saved file is fetched at its remembered
  address, else the record's; a record with several is fetched file by file where addresses are remembered, else skipped.
- The download must have the saved file's format, or it is refused: a wrong address is not recorded as a change. When
  the record's address serves another format than the saved file (a page saved as Markdown), --any-format keeps it.
- Unchanged: the new download is deleted and the record's `checked` date is set to today. HTML and text copies
  are compared by extracted text, so a page whose markup differs on every load is not reported as changed; a JSON
  file is compared with its keys in order, so the same content written in another key order is not stored again.
- Changed: the new copy is kept beside the old one as <name>.<YYYY-MM-DD><ext> and added to `captures`. The record
  keeps pointing at the original copy; read the new one and edit the record if the facts changed.
- The comparison is with the newest copy already held, and with the newest one a request fetched when a copy saved by
  hand is newer (a browser can be served another page than curl), so a page that changed once is not stored again on every
  run, and a page that changes back is stored as a change.
- To read a change: tools/q edits <id> (a page: paragraphs reworded, removed and added) or tools/q diff <id> (a data file).
- After a change, each key point of the source is tested against the new copy. Points whose quotation is no
  longer there are marked stale and listed under "points_gone" (tools/points.py explains how to settle them).
Prints one JSON line per source and adds kept files to data/captures.jsonl.
"""
import datetime, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import captures
import extract_text as X
import points as PT


DATA = (".json", ".jsonl", ".csv", ".tsv")


def text_of(path):
    """Extracted text of an HTML or text file; None for other formats (those are compared by bytes)."""
    k = X.kind(path)
    if k not in ("html", "text"):
        return None
    with open(path, "rb") as f:
        raw = f.read()
    if path.lower().endswith(".json"):
        try:
            def pairs(items):               # a repeated key has no one reading: compare such a file as plain text
                if len({k for k, _ in items}) != len(items):
                    raise ValueError("repeated key")
                return dict(items)
            return json.dumps(json.loads(X.decode(raw, path), object_pairs_hook=pairs), sort_keys=True, ensure_ascii=False)
        except (ValueError, RecursionError):
            pass
    return X.html_text(raw, path) if k == "html" else X.plain_text(raw, path)


def by_hand(args):
    """Keep a copy a person saved as one more copy of a single-file source."""
    import re, shutil
    opt = lambda name: args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None
    src, day = opt("--from-file"), opt("--fetched")
    ids = [a for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] not in ("--from-file", "--fetched"))]
    if len(ids) != 1 or not src or not day or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        sys.exit("usage: recapture.py <id> --from-file PATH --fetched YYYY-MM-DD (the day that copy was captured, not today)")
    try:
        if datetime.date.fromisoformat(day).isoformat() > L.TODAY:
            raise ValueError
    except ValueError:
        sys.exit(f"--fetched {day}: give the real day the copy was captured, not after today")
    if not os.path.isfile(src):
        sys.exit(f"no file {src}")
    if os.path.getsize(src) == 0:
        sys.exit(f"{src} is empty")
    recs = L.read_jsonl(L.RECORDS)
    r = next((x for x in recs if x["id"] == ids[0]), None)
    local = [i["path"] for i in (r or {}).get("local", [])]
    if not r or L.is_own(r) or len(local) != 1 or local[0].endswith("/") or not os.path.isfile(L.P(local[0])):
        sys.exit(f"{ids[0]}: needs a record with exactly one saved file, present on disk")
    old = L.P(local[0])
    stem, ext = os.path.splitext(os.path.basename(old))
    if os.path.splitext(src)[1].lower() not in ("", ext.lower()):
        sys.exit(f"{src} is not a {ext} file like the saved copy; a copy of the same file keeps its format")
    caps = r.setdefault("captures", [])
    if not any(c["path"] == local[0] for c in caps):
        caps.append({"path": local[0], "sha256": L.sha256(old), "fetched": datetime.date.fromtimestamp(os.path.getmtime(old)).isoformat()})
    sha = L.sha256(src)
    if any(c.get("sha256") == sha for c in caps):
        sys.exit(f"{ids[0]} already holds this copy (the same bytes)")
    name, n = f"{stem}.{day}", 2
    while any(f.startswith(name + ".") for f in os.listdir(os.path.dirname(old))):
        name, n = f"{stem}.{day}-{n}", n + 1
    new = os.path.join(os.path.dirname(old), name + ext)
    shutil.copyfile(src, new)
    rel = os.path.relpath(new, L.ROOT)
    caps.append({"path": rel, "fetched": day, "sha256": sha, "how": L.how_saved("--agent-browser" in args)})
    L.write_jsonl(L.RECORDS, [L.ordered(x) for x in recs])
    captures.update()
    stale = PT.recheck([r["id"]]).get(r["id"], {})
    print(json.dumps({"id": r["id"], "result": "copy kept", "new_copy": rel, "captured": day, "points_gone": stale.get("gone", []),
                      "note": "placed by hand: say in the record's summary or credibility note where the copy came from. "
                              "What differs: " + (f"tools/q edits {r['id']}" if text_of(new) is not None and not rel.lower().endswith(DATA)
                                                  else f"tools/q diff {r['id']}")}))


def one_file(rec, part):
    """The one saved file of a source whose path holds `part`, later copies left out; exits when none or several match."""
    later = {c["path"] for c in rec.get("captures", []) if c.get("of")}
    saved, files = L.Saved(), []
    for i in rec.get("local", []):
        files += [f for f in saved.files(i["path"]) if f not in files and f not in later and not f.endswith(".hdr")]
    hits = [f for f in files if part in f]
    exact = [f for f in hits if f.endswith(part)]
    hits = exact if len(exact) == 1 else hits
    if len(hits) != 1 or not os.path.isfile(L.P(hits[0])):
        sys.exit(f"--file {part!r} matches {len(hits)} saved files of {rec['id']}, present on disk; it has: " + ", ".join(files))
    return hits[0]


def lineage(caps, rel):
    """The captures that are copies of one file: the file itself and those whose `of` names it."""
    return [c for c in caps if c["path"] == rel or c.get("of") == rel]


def jobs_for(rec, part, url):
    """What to fetch for one source, as (saved file, address, one-of-several) triples. One file: the record's address,
    or the one remembered for that file. Several: the file --file names, else every file whose address is remembered."""
    if L.is_own(rec):
        return []
    local = [i["path"] for i in rec.get("local", [])]
    known = {c["path"]: c["url"] for c in rec.get("captures", []) if c.get("url") and not c.get("of")}
    if part:
        rel = one_file(rec, part)
        return [(rel, url or known.get(rel) or rec["url"], True)]
    if len(local) == 1 and not local[0].endswith("/") and os.path.isfile(L.P(local[0])):
        return [(local[0], known.get(local[0]) or rec["url"], False)]
    return [(rel, addr, True) for rel, addr in known.items() if os.path.isfile(L.P(rel))]


def main():
    L.lock("sources")                                   # records and manifest: one writer at a time, from read to write
    want, dry, batch, part, url = sys.argv[1:], False, None, None, None
    anyfmt = "--any-format" in want
    want = [w for w in want if w != "--any-format"]
    if "--from-file" in want:
        return by_hand(want)
    for name in ("--file", "--url"):
        if name in want:
            i = want.index(name)
            if i + 1 >= len(want):
                sys.exit(f"{name} takes a value")
            part, url = (want[i + 1], url) if name == "--file" else (part, want[i + 1])
            want = want[:i] + want[i + 2:]
    if (part or url) and (not part or len(want) != 1 or "--batch" in want or "--dry-run" in want):
        sys.exit("--file names one file of one source: recapture.py <id> --file PART [--url URL]")
    if "--dry-run" in want:
        want, dry = [w for w in want if w != "--dry-run"], True
    if "--batch" in want:
        i = want.index("--batch")
        if i + 1 >= len(want):
            sys.exit("--batch takes the name the sources were added with (add_source.py --batch NAME)")
        batch, want = want[i + 1], want[:i] + want[i + 2:]
    if not want and not batch or any(w.startswith("-") for w in want):
        sys.exit(__doc__)
    recs = L.read_jsonl(L.RECORDS)
    by = {r["id"]: r for r in recs}
    if batch:
        want += [r["id"] for r in recs if r.get("batch") == batch and r["id"] not in want]
        if not want:
            sys.exit(f"no source was added with --batch {batch}")
    if dry:
        n = {w: len(jobs_for(by[w], None, None)) if w in by else 0 for w in want}
        can = [w for w in want if n[w]]
        return print(json.dumps({"would_request": sum(n.values()), "sources": can, "skipped": [w for w in want if w not in can],
                                 "note": "one GET each with curl's own User-Agent; nothing was fetched"}))
    ua = f"curl/{L.curl_version()}"
    changed, part0 = [], part
    for rid in want:
        r = by.get(rid)
        if not r:
            print(json.dumps({"id": rid, "result": "no such record"}))
            continue
        local = [i["path"] for i in r.get("local", [])]
        jobs = jobs_for(r, part0, url)
        if not jobs:
            print(json.dumps({"id": rid, "result": "skipped: needs exactly one saved file, present on disk"
                              + ("" if L.is_own(r) or not local else "; name one file of several with --file PART")}))
            continue
        for rel, addr, part in jobs:
            old = L.P(rel)
            caps = r.setdefault("captures", [])
            if not any(c["path"] == rel for c in caps):
                caps.append({"path": rel, "sha256": L.sha256(old),
                             "fetched": datetime.date.fromtimestamp(os.path.getmtime(old)).isoformat()})
            stem = os.path.splitext(os.path.basename(old))[0]
            name, n = f"{stem}.{L.TODAY}", 2                # never overwrite a copy already kept today
            while any(f.startswith(name + ".") for f in os.listdir(os.path.dirname(old))):
                name, n = f"{stem}.{L.TODAY}-{n}", n + 1
            new, reason = L.fetch(addr, os.path.dirname(old), name)
            if reason:
                print(json.dumps({"id": rid, "result": "not fetched", "reason": reason, "user_agent": ua}))
                continue
            if (os.path.splitext(new)[1].lower() != os.path.splitext(old)[1].lower()
                    and X.kind(new) == X.kind(old) == "text"):      # a README or .toml served as text/plain: the same plain text
                kept = os.path.splitext(new)[0] + os.path.splitext(old)[1]
                os.replace(new, kept)
                new = kept
            if not anyfmt and os.path.splitext(new)[1].lower() != os.path.splitext(old)[1].lower():
                got = os.path.splitext(new)[1]
                for f in (new, os.path.join(os.path.dirname(old), f"{name}.hdr")):
                    if os.path.exists(f):
                        os.remove(f)
                print(json.dumps({"id": rid, "result": "not kept", "user_agent": ua, "reason": f"{addr} returned a {got} file "
                                  f"and {rel} is a {os.path.splitext(old)[1]} file: give the address that file came from, once, with "
                                  f"recapture.py {rid} --file {os.path.basename(rel)} --url URL, or keep the download with --any-format"}))
                continue
            if url:                         # remembered, so that later runs and sweeps ask the right address
                next(c for c in caps if c["path"] == rel)["url"] = url
            sha = L.sha256(new)
            newest = lambda cs: max(enumerate(cs), key=lambda t: (t[1].get("fetched", ""), t[0]))[1]
            mine = lineage(caps, rel) if part else caps
            latest = newest(mine)
            asked = [c for c in mine if not c.get("how")]      # a copy a person saved may differ from what a request gets:
            base = {c["path"]: c for c in ([newest(asked)] if asked else []) + [latest]}.values()      # compare with the last fetch too
            same_bytes = any(sha == c["sha256"] for c in base)
            same_text = (not same_bytes and text_of(new) is not None
                         and any(os.path.isfile(L.P(c["path"])) and text_of(new) == text_of(L.P(c["path"])) for c in base))
            if same_bytes or same_text:
                os.remove(new)
                hdr = os.path.join(os.path.dirname(old), f"{name}.hdr")
                if os.path.exists(hdr):
                    os.remove(hdr)
                if not part:                    # one file of several says nothing about the others
                    r["checked"] = L.TODAY
                print(json.dumps({"id": rid, "result": "unchanged", "user_agent": ua, **({"file": rel} if part else {}),
                                  "compared": "text (bytes differ)" if same_text else "bytes"}))
            else:
                kept = os.path.relpath(new, L.ROOT)
                caps.append({"path": kept, "fetched": L.TODAY, "sha256": sha} | ({"of": rel} if part else {}))
                pair = f" --from {os.path.basename(latest['path'])} --to {os.path.basename(kept)}" if part else ""
                changed.append({"id": rid, "result": "changed", "new_copy": kept, "previous": latest["path"], "user_agent": ua,
                                "note": "the text differs (or the format is compared by bytes); read the new copy before editing the record",
                                "see": f"tools/q edits {rid}{pair}" if text_of(new) is not None and not kept.lower().endswith(DATA)
                                else f"tools/q diff {rid}{pair}"})
    L.write_jsonl(L.RECORDS, [L.ordered(r) for r in recs])
    captures.update()
    stale = PT.recheck([c["id"] for c in changed]) if changed else {}
    for c in changed:
        if c["id"] in stale:
            c["points_gone"], c["points_still_present"] = stale[c["id"]]["gone"], stale[c["id"]]["present"]
            if stale[c["id"]].get("results"):      # computed points: what the query gave, and gives on the new copy
                c["results_changed"] = stale[c["id"]]["results"]
        print(json.dumps(c))


if __name__ == "__main__":
    main()
