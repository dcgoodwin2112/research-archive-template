#!/usr/bin/env python3
"""Count personal details in tracked files before the repository is shared.

Usage: python3 -I tools/privacy_scan.py [FILE...]
Looks for: the home directory path, this checkout's git user.name and user.email, and each line of the terms
file private/terms.txt (git-ignored; "#" starts a comment; a line "allow <glob>" exempts matching paths, for
example "allow LICENSE"). Case-insensitive. With no FILE it scans `git ls-files` (text files only).
Never prints a term: hits are named by kind (home, git-name, git-email, term N = line N of the terms file).
Writes file:line:kind rows to private/privacy-scan.md and prints per-file counts and "PERSONAL HITS: n".
Always exits 0: the count is reported by tools/check.sh, and what to do about a hit is the owner's decision.
"""
import fnmatch, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L


def git(*a):
    p = subprocess.run(["git", *a], cwd=L.ROOT, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def main(files):
    pats, allow = [], []
    terms = L.P("private", "terms.txt")
    if os.path.isfile(terms):
        with open(terms, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                t = line.strip()
                if t.startswith("allow "):
                    allow.append(t[6:].strip())
                elif t and not t.startswith("#"):
                    pats.append((f"term {n}", t))
    home = os.path.expanduser("~")
    fixed = [("home", home)] if home not in ("", "/") else []
    for kind, key in (("git-name", "user.name"), ("git-email", "user.email")):
        v = git("config", key)
        if v:
            fixed.append((kind, v))
    rx = [(k, re.compile(re.escape(t), re.I)) for k, t in fixed + pats]
    files = files or [f for f in git("ls-files", "-z").split("\0") if f]
    hits, per_file = [], {}
    for rel in files:
        if any(fnmatch.fnmatch(rel, g) for g in allow):
            continue
        try:
            with open(L.P(rel), "rb") as f:
                data = f.read()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        for n, line in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
            for kind, r in rx:
                c = len(r.findall(line))
                if c:
                    hits.append((rel, n, kind, c))
                    per_file[rel] = per_file.get(rel, 0) + c
    os.makedirs(L.P("private"), exist_ok=True)
    with open(L.P("private", "privacy-scan.md"), "w", encoding="utf-8") as out:
        out.write("# Personal-detail scan (private; never commit)\n\n| File | Line | Kind | Count |\n|---|---|---|---|\n")
        for rel, n, kind, c in hits:
            out.write(f"| {rel} | {n} | {kind} | {c} |\n")
    for rel in sorted(per_file, key=lambda r: -per_file[r]):
        print(f"{per_file[rel]:5d}  {rel}  ({', '.join(sorted({h[2] for h in hits if h[0] == rel}))})")
    print("PERSONAL HITS:", sum(h[3] for h in hits))


if __name__ == "__main__":
    main(sys.argv[1:])
