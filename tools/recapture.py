#!/usr/bin/env python3
"""Fetch a source's page again and record whether it changed.

Usage: python3 -I tools/recapture.py <id> [<id> ...]
       python3 -I tools/recapture.py --batch <name> [--dry-run]     every source added with that --batch
       python3 -I tools/recapture.py <id> --from-file PATH --fetched YYYY-MM-DD    no request: another copy of the same
           file that a person saved (an earlier one from a web archive, say), kept beside the others with the day it
           was captured. It is marked as placed by hand, and tools/q diff then compares it with the other copies.

- --dry-run fetches nothing and prints how many requests the run would make: say the number before a run of many.

- One GET per source with curl's own User-Agent (same rules as tools/add_source.py; a refusal is reported, not retried).
- Only for a record whose saved copy is a single file.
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
    caps.append({"path": rel, "fetched": day, "sha256": sha, "how": "saved by hand; not fetched by this tool"})
    L.write_jsonl(L.RECORDS, [L.ordered(x) for x in recs])
    captures.update()
    stale = PT.recheck([r["id"]]).get(r["id"], {})
    print(json.dumps({"id": r["id"], "result": "copy kept", "new_copy": rel, "captured": day, "points_gone": stale.get("gone", []),
                      "note": "placed by hand: say in the record's summary or credibility note where the copy came from. "
                              "What differs: " + (f"tools/q edits {r['id']}" if text_of(new) is not None and not rel.lower().endswith(DATA)
                                                  else f"tools/q diff {r['id']}")}))


def main():
    want, dry, batch = sys.argv[1:], False, None
    if "--from-file" in want:
        return by_hand(want)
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
        ok = lambda r: r and not L.is_own(r) and len(r.get("local", [])) == 1 and os.path.isfile(L.P(r["local"][0]["path"]))
        can = [w for w in want if ok(by.get(w))]
        return print(json.dumps({"would_request": len(can), "sources": can, "skipped": [w for w in want if w not in can],
                                 "note": "one GET each with curl's own User-Agent; nothing was fetched"}))
    ua = f"curl/{L.curl_version()}"
    changed = []
    for rid in want:
        r = by.get(rid)
        if not r:
            print(json.dumps({"id": rid, "result": "no such record"}))
            continue
        local = [i["path"] for i in r.get("local", [])]
        if L.is_own(r) or len(local) != 1 or local[0].endswith("/") or not os.path.isfile(L.P(local[0])):
            print(json.dumps({"id": rid, "result": "skipped: needs exactly one saved file, present on disk"}))
            continue
        old = L.P(local[0])
        caps = r.setdefault("captures", [])
        if not any(c["path"] == local[0] for c in caps):
            caps.append({"path": local[0], "sha256": L.sha256(old),
                         "fetched": datetime.date.fromtimestamp(os.path.getmtime(old)).isoformat()})
        stem = os.path.splitext(os.path.basename(old))[0]
        name, n = f"{stem}.{L.TODAY}", 2                # never overwrite a copy already kept today
        while any(f.startswith(name + ".") for f in os.listdir(os.path.dirname(old))):
            name, n = f"{stem}.{L.TODAY}-{n}", n + 1
        new, reason = L.fetch(r["url"], os.path.dirname(old), name)
        if reason:
            print(json.dumps({"id": rid, "result": "not fetched", "reason": reason, "user_agent": ua}))
            continue
        sha = L.sha256(new)
        newest = lambda cs: max(enumerate(cs), key=lambda t: (t[1].get("fetched", ""), t[0]))[1]
        latest = newest(caps)
        asked = [c for c in caps if not c.get("how")]      # a copy a person saved may differ from what a request gets:
        base = {c["path"]: c for c in ([newest(asked)] if asked else []) + [latest]}.values()      # compare with the last fetch too
        same_bytes = any(sha == c["sha256"] for c in base)
        same_text = (not same_bytes and text_of(new) is not None
                     and any(os.path.isfile(L.P(c["path"])) and text_of(new) == text_of(L.P(c["path"])) for c in base))
        if same_bytes or same_text:
            os.remove(new)
            hdr = os.path.join(os.path.dirname(old), f"{name}.hdr")
            if os.path.exists(hdr):
                os.remove(hdr)
            r["checked"] = L.TODAY
            print(json.dumps({"id": rid, "result": "unchanged", "user_agent": ua,
                              "compared": "text (bytes differ)" if same_text else "bytes"}))
        else:
            rel = os.path.relpath(new, L.ROOT)
            caps.append({"path": rel, "fetched": L.TODAY, "sha256": sha})
            changed.append({"id": rid, "result": "changed", "new_copy": rel, "previous": latest["path"], "user_agent": ua,
                            "note": "the text differs (or the format is compared by bytes); read the new copy before editing the record",
                            "see": f"tools/q edits {rid}" if text_of(new) is not None and not rel.lower().endswith(DATA)
                            else f"tools/q diff {rid}"})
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
