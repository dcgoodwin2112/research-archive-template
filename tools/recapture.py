#!/usr/bin/env python3
"""Fetch a source's page again and record whether it changed.

Usage: python3 -I tools/recapture.py <id> [<id> ...]
       python3 -I tools/recapture.py --batch <name> [--dry-run]     every source added with that --batch

- --dry-run fetches nothing and prints how many requests the run would make: say the number before a run of many.

- One GET per source with curl's own User-Agent (same rules as tools/add_source.py; a refusal is reported, not retried).
- Only for a record whose saved copy is a single file.
- Unchanged: the new download is deleted and the record's `checked` date is set to today. HTML and text copies
  are compared by extracted text, so a page whose markup differs on every load is not reported as changed; a JSON
  file is compared with its keys in order, so the same content written in another key order is not stored again.
- Changed: the new copy is kept beside the old one as <name>.<YYYY-MM-DD><ext> and added to `captures`. The record
  keeps pointing at the original copy; read the new one and edit the record if the facts changed.
- The comparison is with the newest copy already held, so a page that changed once is not stored again on every
  run, and a page that changes back is stored as a change.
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


def main():
    want, dry, batch = sys.argv[1:], False, None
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
        latest = max(enumerate(caps), key=lambda t: (t[1].get("fetched", ""), t[0]))[1]
        same_bytes = sha == latest["sha256"]
        same_text = (not same_bytes and text_of(new) is not None and os.path.isfile(L.P(latest["path"]))
                     and text_of(new) == text_of(L.P(latest["path"])))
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
                            "note": "the text differs (or the format is compared by bytes); read the new copy before editing the record"})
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
