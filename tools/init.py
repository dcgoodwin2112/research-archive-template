#!/usr/bin/env python3
"""Start a new archive from this template: remove the example content and write the config for your topic.

Usage: python3 -I tools/init.py --name "Short archive name" --topic "One sentence on what it covers"
         --theme "First theme" [--theme "Second theme" ...] [--type government --type press ...] [--force]

- Removes the example: its records, facts, key points, questions, conflicts, requirements, topic pages, reports, saved copies, notes, and its lines in .gitignore.
- Writes archive.json (themes, source types, flags, origins), GOAL.md and README.md from templates/, an empty
  facts-sheet template, and rebuilds the index and facts sheet.
- Refuses when archive.json is not the example's, unless --force (which deletes the records and notes).
Edit archive.json afterwards to add themes, types, flags or origin rules; tools/check.sh validates records against it.
"""
import argparse, glob, json, os, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

TYPES = ["government", "academic", "industry", "practitioner", "press", "reference"]
FLAGS = ["own-measurement", "vendor", "draft", "offline"]
SHEET_TEMPLATE = """# Verified facts sheet: {{name}}

Every number, date and quotation used in a report must be on this sheet, with its caveat. Each fact was checked
against a saved copy by a reader who did not write the claim; the Check column names the row of the verification
log that records the check. Facts marked ⟳ change quickly: recheck them by the date shown before quoting.
Generated from `data/facts.jsonl` by `tools/facts.py`; edit the records, not this page.

{{facts}}

## Do not quote

Claims that look supported but are not, one bullet each. `tools/q sql "SELECT text FROM do_not_quote"` lists them.

"""


def fill(path, values):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True)
    ap.add_argument("--topic", required=True)
    ap.add_argument("--theme", action="append", required=True)
    ap.add_argument("--type", action="append", help="source type; give it once per type. Replaces the default list: " + ", ".join(TYPES))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    old = L.config() if os.path.isfile(L.CONFIG) else {"example": True}
    if not old.get("example") and not a.force:
        sys.exit("archive.json is not the template's example; rerun with --force to delete this archive's records and notes")
    slugs = [L.slug(t, 40) for t in a.theme]
    if len(set(slugs)) != len(slugs) or not all(slugs):
        sys.exit("theme names must give distinct, non-empty slugs")

    for r in L.read_jsonl(L.RECORDS):                      # saved copies of the records being removed
        for i in r.get("local", []):
            d = L.P("sources", i["path"].split("/")[1])
            if os.path.isdir(d):
                shutil.rmtree(d)
    for path in (L.RECORDS, L.FACTS, L.POINTS, L.QUESTIONS, L.CONFLICTS, L.REQUIREMENTS, L.MANIFEST, L.P("queries", "eval.jsonl")):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").close()
    for top in ("notes", "index", "topics"):
        shutil.rmtree(L.P(top), ignore_errors=True)
        os.makedirs(L.P(top))
    with open(L.P("notes", "README.md"), "w", encoding="utf-8") as f:
        f.write("# Notes\n\nResearch notes and verification logs, one file per round. Format: `METHOD.md`.\n")
    for f in [L.DB] + glob.glob(L.P("reports", "*.md")):
        if os.path.exists(f):
            os.remove(f)
    gi = L.P(".gitignore")
    if os.path.isfile(gi):
        keep, skip = [], False
        with open(gi, encoding="utf-8") as f:
            for line in f.read().split("\n"):
                if line.startswith("# example-begin"):
                    skip = True
                elif line.startswith("# example-end"):
                    skip = False
                elif not skip:
                    keep.append(line)
        with open(gi, "w", encoding="utf-8") as f:
            f.write("\n".join(keep))

    cfg = {"name": a.name, "topic": a.topic, "themes": [{"name": t, "slug": s} for t, s in zip(a.theme, slugs)],
           "types": a.type or TYPES, "weak_types": [t for t in ["reference"] if t in (a.type or TYPES)],
           "flags": FLAGS,
           "origins": [{"name": "government", "host_suffixes": [".gov", ".mil"]}], "tables": []}
    with open(L.CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    values = {"name": a.name, "topic": a.topic, "date": L.TODAY, "themes": "\n".join(f"- {t}" for t in a.theme)}
    for name in ("GOAL.md", "README.md"):
        with open(L.P(name), "w", encoding="utf-8") as f:
            f.write(fill(L.P("templates", name), values))
    with open(L.SHEET_TEMPLATE, "w", encoding="utf-8") as f:
        f.write(SHEET_TEMPLATE)
    for tool, arg in (("build_index.py", None), ("facts.py", "build")):
        subprocess.run([sys.executable, "-I", os.path.join(L.TOOLS, tool)] + ([arg] if arg else []), check=True,
                       stdout=subprocess.DEVNULL)
    print(f"archive '{a.name}' ready: {len(a.theme)} themes. Next: fill in GOAL.md, then add a source:\n"
          f"  python3 -I tools/add_source.py <url> --theme \"{a.theme[0]}\" --type {cfg['types'][0]}\n"
          "archive.json still has the example's origin rule (hosts ending .gov or .mil count as government); edit it for your topic.\n"
          "A clone still has the template as its git remote. Before pushing: git remote set-url origin <your repository>, "
          "or git remote remove origin.")


if __name__ == "__main__":
    main()
