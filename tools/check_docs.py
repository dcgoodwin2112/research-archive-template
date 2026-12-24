#!/usr/bin/env python3
"""Check Markdown files: relative links resolve; consecutive table rows have the header's column count; and, in
AGENTS.md, METHOD.md and README.md, an option written beside a tool (and its subcommand) is one that tool has.

Usage: python3 -I tools/check_docs.py [FILE...] ; prints one line per problem and "DOC PROBLEMS: n".
With no FILE: the root *.md files, index/, reports/, notes/, topics/ and templates/.
A link into a source directory that is not downloaded resolves when data/captures.jsonl lists it.
"""
import glob, os, re, sys

if any(x in ("-h", "--help") for x in sys.argv[1:]):
    print(__doc__)
    sys.exit(0)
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
    base = os.path.dirname(os.path.realpath(path))        # a folder reached through a symlink: links are relative to where the file is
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
    import fnmatch
    skip = L.config().get("docs_skip", [])                  # for example old report versions kept for the record
    files = sorted(glob.glob(L.P("*.md")))
    for top in ("index", "reports", "notes", "topics", "templates"):
        files += sorted(glob.glob(L.P(top, "**", "*.md"), recursive=True))
    files = [p for p in files if not any(fnmatch.fnmatch(os.path.relpath(p, L.ROOT), g) for g in skip)]
total = sum(check(p) for p in files)
goal, tpl = L.P("GOAL.md"), L.P("templates", "GOAL.md")
if not sys.argv[1:] and os.path.isfile(goal) and os.path.isfile(tpl):       # a new archive's goal must be written, not left as issued
    with open(goal, encoding="utf-8") as f:
        have = {l.strip() for l in f}
    with open(tpl, encoding="utf-8") as f:
        left = [l.strip() for l in f if re.match(r"\s*(- )?(State who|In: the period|Out: what is deliberately|Add rules specific)", l) and l.strip() in have]
    for l in left:
        total += 1
        print("PLACEHOLDER GOAL.md still has the template line:", l)


OPT = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]+")
TOOL = re.compile(r"(?:tools/)?([a-z_]+\.(?:py|sh))|tools/(q)\b")
INSTRUCTIONS = ("AGENTS.md", "METHOD.md", "README.md")
NOT_OURS = {"--help", "--version"}          # every tool has them; git, curl and the like are not checked


def tool_options():
    """{tool file name: {subcommand or "": options}}. A tool built with argparse subparsers has a set per subcommand
    (the options of its add_argument calls between one add_parser and the next), with the options declared before the
    first subcommand under ""; a tool that reads its arguments another way has every "--name" its source mentions under
    "". Options that appear only in a message are not counted for an argparse tool."""
    out = {}
    for f in os.listdir(L.TOOLS):
        full = os.path.join(L.TOOLS, f)
        if not (os.path.isfile(full) and (f.endswith((".py", ".sh")) or f == "q")) or f.startswith("test_"):
            continue
        with open(full, encoding="utf-8", errors="replace") as h:
            src = h.read()
        names = lambda text: {"--" + w.replace("_", "-") for w in re.findall(r"[\"']([a-z][a-z_-]{1,})[\"']", text)}
        declared = lambda text: ({o for call in re.findall(r"add_argument\(([^\n]*)", text) for o in OPT.findall(call)}
                                 | (names(text) if re.search(r"[\"']--[\"']\s*\+", text) else set()))    # "--" + name, in a loop over names
        declared_all = declared
        declared = lambda text: declared_all(text) | {o for line in re.findall(r"(?m)^\s*for \w+ in \(([^\n]*)\):", text) for o in OPT.findall(line)}   # for o in ("--a", "--b"): add_argument(o)
        parts = re.split(r"add_parser\(\s*[\"']([a-z0-9_-]+)[\"']", src)
        if len(parts) > 1:
            sets = {"": declared(parts[0])}
            for name, body in zip(parts[1::2], parts[2::2]):
                sets[name] = sets.get(name, set()) | declared(body)
        else:                       # one parser, or arguments read by hand: any option the source names, and any built
            sets = {"": set(OPT.findall(src)) | names(src)}     # also those built from a list of field names
        out[f] = sets
    return out


def check_options(path, known):
    """An option written beside a tool's name in a code span or command line must be one that tool has, and, where the
    span names a subcommand, one that subcommand has: instructions drift from the tools one renamed flag at a time.
    Returns the number of problems."""
    bad = 0
    everything = set().union(*(o for sets in known.values() for o in sets.values()))
    with open(path, encoding="utf-8") as f:
        text = f.read()
    spans = [(m.start(), m.group(1)) for m in re.finditer(r"`([^`\n]+)`", re.sub(r"```.*?```", lambda m: " " * len(m.group(0)), text, flags=re.S))]
    spans += [(m.start(1), line) for m in re.finditer(r"```[a-z]*\n(.*?)```", text, re.S) for line in m.group(1).split("\n")]
    for at, span in spans:
        opts = [o for o in OPT.findall(span) if o not in NOT_OURS]
        if not opts:
            continue
        named = [(m.group(1) or m.group(2), m.end()) for m in TOOL.finditer(span) if (m.group(1) or m.group(2)) in known]
        if not named and re.match(r"\s*(git|curl|gh|pip|python3? -m|brew|sqlite3|swift|pdftotext|tar|zip|textutil)\b", span):
            continue                                   # another program's options
        have, who = set(), []
        for tool, end in named:
            sets = known[tool]
            sub = re.match(r"\s+([a-z0-9_-]+)", span[end:])
            if sub and sub.group(1) in sets:           # the subcommand's own options, and those every subcommand takes
                have |= sets[sub.group(1)] | sets[""]
                who.append(f"{tool} {sub.group(1)}")
            else:
                have |= set().union(*sets.values())
                who.append(tool)
        if not named:
            have = everything
        for o in opts:
            if o not in have and not (o in everything and len(named) > 1):
                line = text.count("\n", 0, at) + 1
                print(f"{os.path.relpath(path, L.ROOT)}:{line}: option {o} is not one {' or '.join(sorted(set(who))) or 'any tool'} has: `{span.strip()[:80]}`")
                bad += 1
    return bad


if not sys.argv[1:]:
    known = tool_options()
    for name in INSTRUCTIONS:
        if os.path.isfile(L.P(name)):
            total += check_options(L.P(name), known)
print(f"DOC PROBLEMS: {total} (files {len(files)})")
sys.exit(1 if total else 0)
