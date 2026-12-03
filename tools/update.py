#!/usr/bin/env python3
"""Bring an archive made from this template up to date with a newer copy of the template.

Run it from the newer template checkout, naming the archive:

    git clone <template repository> /tmp/template        (or git pull in an existing checkout)
    python3 -I /tmp/template/tools/update.py /path/to/my-archive [--keep-docs | --docs] [--dry-run] [--force]

Replaced in the archive (the template owns these): tools/, queries/*.sql, templates/ except facts-sheet.md,
.github/workflows/check.yml, and the method documents AGENTS.md, METHOD.md and CLAUDE.md.
A method document the archive has made its own is kept: one whose text was never a version of the template's
(checked against this checkout's git history, so run from a full clone; without history every document that
differs is kept). It is listed as kept; --docs replaces it all the same, and --keep-docs leaves all three alone.
Never touched (the archive owns these): archive.json, GOAL.md, README.md, data/, sources/, notes/, reports/,
topics/, index/, queries/eval.jsonl, templates/facts-sheet.md, saved queries the template does not ship.
Also: build products missing from .gitignore are added to it, and data files newer tools expect are created empty.

- Refuses when a file it would replace has uncommitted changes (--force overrides), so `git diff` afterwards
  shows exactly what the update changed.
- Tools the template has dropped are left in place and listed.
- Finishes by running the archive's tools/check.sh. A point whose quote is no longer found after an extraction
  change is listed there: requote it (tools/points.py requote) or fix the copy; the old tools are in git.
- Nothing is committed. Review `git diff`, then commit.
"""
import argparse, filecmp, glob, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = ["AGENTS.md", "METHOD.md", "CLAUDE.md"]
IGNORE = ["/dist/", "/data/archive.db", "/data/archive.db.tmp", "/data/cache/", "/private/", "__pycache__/", "*.pyc"]
DATA = ["points.jsonl", "questions.jsonl", "conflicts.jsonl", "requirements.jsonl", "captures.jsonl", "facts.jsonl"]


def template_text(path):
    """Whether the file's exact content is, or once was, a file in this template checkout's history."""
    h = subprocess.run(["git", "-C", HERE, "hash-object", "--", path], capture_output=True, text=True)
    if h.returncode != 0 or not h.stdout.strip():
        return False
    return subprocess.run(["git", "-C", HERE, "cat-file", "-e", h.stdout.strip() + "^{blob}"], capture_output=True).returncode == 0


def owned(keep_docs):
    """Paths, relative to the template root, of the files the template owns."""
    out = [os.path.relpath(p, HERE) for p in glob.glob(os.path.join(HERE, "tools", "*")) if os.path.isfile(p)]
    out += [os.path.relpath(p, HERE) for p in glob.glob(os.path.join(HERE, "queries", "*.sql"))]
    out += [os.path.relpath(p, HERE) for p in glob.glob(os.path.join(HERE, "templates", "*.md"))
            if os.path.basename(p) != "facts-sheet.md"]
    out += [p for p in [".github/workflows/check.yml"] + ([] if keep_docs else DOCS) if os.path.isfile(os.path.join(HERE, p))]
    return sorted(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive", help="the archive to update")
    ap.add_argument("--keep-docs", action="store_true", help="leave AGENTS.md, METHOD.md and CLAUDE.md as they are")
    ap.add_argument("--docs", action="store_true", help="replace a method document even when the archive has made it its own")
    ap.add_argument("--dry-run", action="store_true", help="list what would change and stop")
    ap.add_argument("--force", action="store_true", help="replace files even when they have uncommitted changes")
    a = ap.parse_args()
    dest = os.path.abspath(a.archive)
    if not os.path.isfile(os.path.join(dest, "archive.json")) or not os.path.isdir(os.path.join(dest, "tools")):
        sys.exit(f"{dest} is not an archive made from this template (no archive.json or tools/)")
    if os.path.samefile(dest, HERE):
        sys.exit("run this from the newer template checkout, naming a different folder as the archive")
    if a.keep_docs and a.docs:
        sys.exit("use one of --keep-docs and --docs")
    files = owned(a.keep_docs)
    new = [f for f in files if not os.path.isfile(os.path.join(dest, f))]
    changed = [f for f in files if f not in new and not filecmp.cmp(os.path.join(HERE, f), os.path.join(dest, f), shallow=False)]
    own = [] if a.docs else [f for f in changed if f in DOCS and not template_text(os.path.join(dest, f))]
    files, changed = [f for f in files if f not in own], [f for f in changed if f not in own]
    dropped = sorted(os.path.relpath(p, dest) for p in glob.glob(os.path.join(dest, "tools", "*"))
                     if os.path.isfile(p) and os.path.relpath(p, dest) not in files)
    print(f"update: {len(changed)} files changed, {len(new)} new, {len(files) - len(changed) - len(new)} already current")
    for label, group in (("changed", changed), ("new", new), ("kept, the archive's own version (--docs replaces it)", own),
                         ("in the archive but no longer in the template (left alone)", dropped)):
        for f in group:
            print(f"  {label}: {f}")
    if a.dry_run or not (changed or new):
        return
    if os.path.isdir(os.path.join(dest, ".git")) and not a.force:
        dirty = subprocess.run(["git", "-C", dest, "status", "--porcelain", "--"] + changed, capture_output=True, text=True).stdout
        if dirty.strip():
            sys.exit("these files have uncommitted changes; commit or stash them first, or pass --force:\n" + dirty.rstrip())
    for f in changed + new:
        os.makedirs(os.path.dirname(os.path.join(dest, f)) or dest, exist_ok=True)
        shutil.copy2(os.path.join(HERE, f), os.path.join(dest, f))        # copy2 keeps the executable bit
    gi = os.path.join(dest, ".gitignore")
    have = open(gi, encoding="utf-8").read().split("\n") if os.path.isfile(gi) else []
    missing = [l for l in IGNORE if l not in have]
    if missing:
        with open(gi, "a", encoding="utf-8") as f:
            f.write(("" if not have or have[-1] == "" else "\n") + "# Added by tools/update.py: build products\n" + "\n".join(missing) + "\n")
        print("  .gitignore: added " + ", ".join(missing))
    for name in DATA:
        p = os.path.join(dest, "data", name)
        if not os.path.exists(p):
            open(p, "w").close()
            print(f"  created empty data/{name}")
    if not os.path.isfile(os.path.join(dest, "data", "captures.jsonl")) or os.path.getsize(os.path.join(dest, "data", "captures.jsonl")) == 0:
        env = dict(os.environ, PROJECT_ROOT=dest)                       # an archive older than the manifest: record what is on disk
        subprocess.run([sys.executable, "-I", os.path.join(dest, "tools", "captures.py"), "update"], env=env, stdout=subprocess.DEVNULL)
        print("  data/captures.jsonl: written from the saved copies on disk")
    print("running tools/check.sh in the archive ...")
    done = subprocess.run([os.path.join(dest, "tools", "check.sh")], cwd=dest, capture_output=True, text=True)
    print(done.stdout.rstrip())
    print("Nothing is committed. Review `git diff` in the archive, then commit."
          + ("" if done.returncode == 0 else " The check failed: fix what it lists first; the old tools are in git."))
    sys.exit(done.returncode)


if __name__ == "__main__":
    main()
