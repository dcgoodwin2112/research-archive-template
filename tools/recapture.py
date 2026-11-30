#!/usr/bin/env python3
"""Fetch a source's page again and record whether it changed.

Usage: python3 -I tools/recapture.py <id> [<id> ...]

- One GET per source with curl's own User-Agent (same rules as tools/add_source.py; a refusal is reported, not retried).
- Only for a record whose saved copy is a single file.
- Unchanged: the new download is deleted and the record's `checked` date is set to today.
- Changed: the new copy is kept beside the old one as <name>.<YYYY-MM-DD><ext> and added to `captures`. The record
  keeps pointing at the original copy; read the new one and edit the record if the facts changed.
Prints one JSON line per source. Then run: python3 -I tools/captures.py update
"""
import datetime, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L


def main():
    want = sys.argv[1:]
    if not want:
        sys.exit(__doc__)
    recs = L.read_jsonl(L.RECORDS)
    by = {r["id"]: r for r in recs}
    ua = f"curl/{L.curl_version()}"
    for rid in want:
        r = by.get(rid)
        if not r:
            print(json.dumps({"id": rid, "result": "no such record"}))
            continue
        local = [i["path"] for i in r.get("local", [])]
        if len(local) != 1 or local[0].endswith("/") or not os.path.isfile(L.P(local[0])):
            print(json.dumps({"id": rid, "result": "skipped: needs exactly one saved file, present on disk"}))
            continue
        old = L.P(local[0])
        caps = r.setdefault("captures", [])
        if not any(c["path"] == local[0] for c in caps):
            caps.append({"path": local[0], "sha256": L.sha256(old),
                         "fetched": datetime.date.fromtimestamp(os.path.getmtime(old)).isoformat()})
        stem = os.path.splitext(os.path.basename(old))[0]
        new, reason = L.fetch(r["url"], os.path.dirname(old), f"{stem}.{L.TODAY}")
        if reason:
            print(json.dumps({"id": rid, "result": "not fetched", "reason": reason, "user_agent": ua}))
            continue
        sha = L.sha256(new)
        if sha in {c["sha256"] for c in caps}:
            os.remove(new)
            hdr = os.path.join(os.path.dirname(old), f"{stem}.{L.TODAY}.hdr")
            if os.path.exists(hdr):
                os.remove(hdr)
            r["checked"] = L.TODAY
            print(json.dumps({"id": rid, "result": "unchanged", "user_agent": ua}))
        else:
            rel = os.path.relpath(new, L.ROOT)
            caps.append({"path": rel, "fetched": L.TODAY, "sha256": sha})
            print(json.dumps({"id": rid, "result": "changed", "new_copy": rel, "previous": local[0], "user_agent": ua,
                              "note": "bytes differ; pages often change in markup only, so compare the text before editing the record"}))
    L.write_jsonl(L.RECORDS, [L.ordered(r) for r in recs])


if __name__ == "__main__":
    main()
