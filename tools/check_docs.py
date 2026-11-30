#!/usr/bin/env python3
"""Check Markdown files: relative links resolve; consecutive table rows have the header's column count.

Usage: python3 -I tools/check_docs.py [FILE...] ; prints one line per problem and "DOC PROBLEMS: n".
With no FILE: the root *.md files, index/, reports/, notes/, topics/ and templates/.
A link into a source directory that is not downloaded resolves when data/captures.jsonl lists it.
"""
import glob, os, re, sys
from urllib.parse import unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

saved = L.Saved()
LINK = re.compile(r"\]\((<[^>]*>|[^)\s]+)\)")


def resolves(p):
    if os.path.exists(p):
        return True
    rel = os.path.relpath(p, L.ROOT)
    return bool(saved.top(rel)) and not saved.downloaded(rel) and (saved.isfile(rel) or saved.isdir(rel))


def check(path):
    bad = 0
    with open(path, encoding="utf-8") as f:
        txt = re.sub(r"```.*?```", "", f.read(), flags=re.S)   # fenced code is not prose
    base = os.path.dirname(os.path.abspath(path))
    for m in LINK.finditer(re.sub(r"`[^`\n]*`", "", txt)):
        t = m.group(1).strip("<>")
        if re.match(r"^[a-z]+:", t) or t.startswith("#"):
            continue
        if not resolves(os.path.normpath(os.path.join(base, unquote(t.split("#")[0])))):
            bad += 1
            print("BROKEN", os.path.relpath(path, L.ROOT), "->", t)
    ncols = None
    for i, line in enumerate(txt.split("\n"), 1):
        if line.startswith("|"):
            n = len(re.findall(r"(?<!\\)\|", re.sub(r"`[^`]*`", "", line))) - 1
            if ncols is None:
                ncols = n
            elif n != ncols:
                bad += 1
                print("COLS", os.path.relpath(path, L.ROOT), "table row", i, "has", n, "expected", ncols)
        else:
            ncols = None
    return bad


files = sys.argv[1:]
if not files:
    files = sorted(glob.glob(L.P("*.md")))
    for top in ("index", "reports", "notes", "topics", "templates"):
        files += sorted(glob.glob(L.P(top, "**", "*.md"), recursive=True))
total = sum(check(p) for p in files)
print(f"DOC PROBLEMS: {total} (files {len(files)})")
sys.exit(1 if total else 0)
