#!/usr/bin/env python3
"""Integrity manifest of saved files: data/captures.jsonl (path, sha256, bytes, first_seen), one line per file in
a source directory a record links to. It lets a clone without the saved copies still describe them, and lets
tools/check.sh notice a saved copy that changed or disappeared.

tools/add_source.py, tools/recapture.py and tools/review.py update the manifest themselves; run update by hand
after placing files under sources/ yourself.

Usage: python3 -I tools/captures.py update [--accept-changes]   add new files; with the flag, also re-hash
                                                                changed files and drop missing ones
       python3 -I tools/captures.py verify                     exit 1 on a changed or missing file; lists new files
A file whose whole source directory is absent counts as not downloaded, not missing.
Reads bytes only; nothing under sources/ is opened as code.
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L


def compare(man, files):
    changed, missing, absent = [], [], []
    for p, e in man.items():
        full = L.P(p)
        if not os.path.isfile(full):
            (absent if not os.path.isdir(L.P(*p.split("/")[:2])) else missing).append(p)
        elif os.path.getsize(full) != e["bytes"] or L.sha256(full) != e["sha256"]:
            changed.append(p)
    new = sorted(p for p in files if p not in man and os.path.isfile(L.P(p)))
    return sorted(changed), sorted(missing), new, absent


def update(accept=False):
    """Add new files to the manifest; with accept, also re-hash changed files and drop missing ones."""
    man = {e["path"]: e for e in L.read_jsonl(L.MANIFEST)}
    files = L.linked_files(L.read_jsonl(L.RECORDS))
    changed, missing, new, _ = compare(man, files)
    for p in new:
        man[p] = {"path": p, "sha256": L.sha256(L.P(p)), "bytes": os.path.getsize(L.P(p)),
                  "first_seen": files[p] or L.TODAY}
    if accept:
        for p in changed:
            man[p].update(sha256=L.sha256(L.P(p)), bytes=os.path.getsize(L.P(p)))
        for p in missing:
            del man[p]
    L.write_jsonl(L.MANIFEST, [man[p] for p in sorted(man)])
    return man, new, ([], []) if accept else (changed, missing)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("update", "verify"):
        sys.exit(__doc__)
    if cmd == "update":
        L.lock("sources")
        man, new, (changed, missing) = update("--accept-changes" in sys.argv)
        if changed or missing:
            print(f"left as recorded: {len(changed)} changed, {len(missing)} missing "
                  "(rerun with --accept-changes after checking)")
        print(f"CAPTURES: {len(man)} in manifest, {len(new)} added")
        return
    man = {e["path"]: e for e in L.read_jsonl(L.MANIFEST)}
    files = L.linked_files(L.read_jsonl(L.RECORDS))
    changed, missing, new, absent = compare(man, files)
    if cmd == "verify":
        for tag, ps in (("CHANGED", changed), ("MISSING", missing), ("NEW (not in manifest)", new)):
            for p in ps:
                print(f"{tag}: {p}")
        print(f"CAPTURES: {len(man)} in manifest, {len(absent)} not downloaded, {len(changed)} changed, "
              f"{len(missing)} missing, {len(new)} new")
        sys.exit(1 if changed or missing or new else 0)


if __name__ == "__main__":
    main()
