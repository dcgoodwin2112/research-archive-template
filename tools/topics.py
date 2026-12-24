#!/usr/bin/env python3
"""Topic pages: written syntheses in topics/<slug>.md in which every paragraph cites the facts and key points it
rests on. They are the most consolidated layer of the archive: what the sources add up to, in prose, for a person
or an agent to read first.

Usage: python3 -I tools/topics.py draft <slug> --title "..." [--theme NAME] [--query "words"]
       python3 -I tools/topics.py show <slug>
       python3 -I tools/topics.py check

How to cite: put ids in square brackets at the end of the sentence or paragraph they support: [f003], [p012],
or several: [f003, p012]. Allowed ids: facts (f...), key points (p...), and, where the text is about a gap or a
disagreement, open questions (q...) and conflicts (c...), and requirements or commitments (r...). Sources are not cited directly: record a key point
from the source and cite that.

check fails (TOPIC PROBLEMS) when:
- a paragraph or list item has no citation (headings, tables, code blocks and HTML comments are exempt; so is a
  paragraph that contains <!-- nocite -->, for navigation or a note to the reader);
- a cited id does not exist, or is a rejected point.
check warns (TOPIC WARNINGS, does not fail) when the evidence under a page has shifted and the prose may need
revising: a cited point is unchecked, stale or in an open conflict, or a cited fact rests on a stale point, is
past its recheck date, or is superseded by a newer fact the paragraph does not also cite. Warnings name the page and the id.

draft writes a new page with a title and, inside an HTML comment, the facts and checked points available for
the theme or query, so the writer starts from evidence. show prints a page followed by the text of everything
it cites, for a reader who wants to check it.
"""
import argparse, glob, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import tracker as TR
import points as PT

CITE = re.compile(r"\[((?:[fpqcr]\d{3,})(?:\s*,\s*[fpqcr]\d{3,})*)\](?!\()")
DIR = L.P("topics")


def pages():
    return sorted(p for p in glob.glob(os.path.join(DIR, "*.md")) if os.path.basename(p) != "README.md")


def blocks(text):
    """Yield (number, text, needs_citation) for each paragraph or list item."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    n, buf = 0, []

    def flush():
        nonlocal n, buf
        if buf:
            raw = " ".join(buf).strip()
            buf = []
            if raw:
                n += 1
                body = re.sub(r"<!--.*?-->", "", raw, flags=re.S).strip()
                if body:
                    return n, body, not ("<!-- nocite -->" in raw or body.startswith(("#", "|")))
        return None

    in_comment = False
    for line in text.split("\n"):
        if in_comment:                       # a multi-line HTML comment is never prose
            in_comment = "-->" not in line
            continue
        s = line.strip()
        if s.startswith("<!--") and "-->" not in s:
            b = flush()
            if b:
                yield b
            in_comment = True
            continue
        new_item = re.match(r"^\s*([-*+]|\d+[.)])\s+", line)
        if not s or s.startswith("#") or new_item:
            b = flush()
            if b:
                yield b
        if s:
            buf.append(s)
            if s.startswith("#"):
                b = flush()
                if b:
                    yield b
    b = flush()
    if b:
        yield b


def cited(text):
    return [i.strip() for m in CITE.finditer(text) for i in m.group(1).split(",")]


def evidence():
    facts = {f["id"]: f for f in L.read_jsonl(L.FACTS)}
    points = {p["id"]: p for p in L.read_jsonl(L.POINTS)}
    qs = {q["id"]: q for q in L.read_jsonl(L.QUESTIONS)}
    cs = {c["id"]: c for c in L.read_jsonl(L.CONFLICTS)}
    rs = {r["id"]: r for r in TR.load()}
    return facts, points, qs, cs, rs


def check_page(path, ev):
    facts, points, qs, cs, rs = ev
    disputed = PT.open_conflicts(list(cs.values()))
    rel = os.path.relpath(path, L.ROOT)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    bad, warn, ids, said = [], [], [], {}
    for n, body, needs in blocks(text):
        here = cited(body)
        ids += here
        for i in here:
            said.setdefault(i, []).append(body)
        if needs and not here:
            bad.append(f"{rel}: paragraph {n} has no citation: \"{body[:70]}\"")
    for i in dict.fromkeys(ids):
        kind = {"f": facts, "p": points, "q": qs, "c": cs, "r": rs}[i[0]]
        if i not in kind:
            bad.append(f"{rel}: cites {i}, which does not exist")
        elif i[0] == "p":
            p = points[i]
            if p["status"] == "rejected":
                bad.append(f"{rel}: cites {i}, a rejected point")
            elif p["status"] != "checked":
                warn.append(f"{rel}: {i} is not checked yet")
            if PT.is_stale(p):
                warn.append(f"{rel}: {i} is stale (its quotation is gone from the newest copy)")
            if i in disputed and not all(set(disputed[i]) & set(cited(b)) for b in said[i]):   # a paragraph citing the conflict reports it
                warn.append(f"{rel}: {i} is in open conflict {', '.join(disputed[i])}")
        elif i[0] == "f":
            f = facts[i]
            gone = [x for x in f.get("point_ids", []) if x in points and PT.is_stale(points[x])]
            if gone:
                warn.append(f"{rel}: {i} rests on stale point {', '.join(gone)}")
            if f.get("recheck_by") and f["recheck_by"] <= L.TODAY:
                warn.append(f"{rel}: {i} is past its recheck date ({f['recheck_by']})")
            if f.get("superseded_by") and not all(f["superseded_by"] in cited(b) for b in said[i]):   # citing both shows the change
                warn.append(f"{rel}: {i} is superseded by {f['superseded_by']}; give the newer state, or cite both")
        elif i[0] == "r":
            loose = [x for x in rs[i]["point_ids"] if points.get(x, {}).get("status") != "checked"]
            if loose:
                warn.append(f"{rel}: {i} rests on {', '.join(loose)}, not checked yet")
            if rs[i]["status"] != "open" and not all("closed" in b.lower() for b in said.get(i, [""])):   # saying so is enough
                warn.append(f"{rel}: {i} is closed ({rs[i].get('closed_reason', '')})")
    return bad, warn, list(dict.fromkeys(ids))


def cmd_draft(a):
    if not L.ID.match(a.slug):
        sys.exit("slug must be lower-case letters, digits, dots and hyphens")
    path = os.path.join(DIR, a.slug + ".md")
    if os.path.exists(path):
        sys.exit(f"{os.path.relpath(path, L.ROOT)} already exists")
    facts, points, _, _, _ = evidence()
    recs = {r["id"]: r for r in L.read_jsonl(L.RECORDS)}
    words = [w.lower() for w in (a.query or "").split() if len(w) > 2]

    def keep(text, source_ids):
        in_theme = not a.theme or any(a.theme.lower() in t.lower() for s in source_ids if s in recs for t in recs[s]["themes"])
        return in_theme and (not words or any(w in text.lower() for w in words))

    f_lines = [f"  {f['id']}: {f['fact']}" + (f" (caveat: {f['caveat']})" if f.get("caveat") else "")
               for f in facts.values() if keep(f["fact"], f["source_ids"])]
    promoted = {p for f in facts.values() for p in f.get("point_ids", [])}
    p_lines = [f"  {p['id']} [{p['source_id']}]: {p['point']}" for p in points.values()
               if p["status"] == "checked" and p["id"] not in promoted and keep(p["point"] + " " + p["quote"], [p["source_id"]])]
    other = len(facts) + sum(p["status"] == "checked" and p["id"] not in promoted for p in points.values()) - len(f_lines) - len(p_lines)
    os.makedirs(DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# {a.title}\n\n<!--\nEvidence available" + (f" for theme {a.theme}" if a.theme else "")
                + (f" matching \"{a.query}\"" if a.query else "") + f", {L.TODAY}. Write from these; cite as [f001] or [p004].\n"
                "Delete this comment when the page is written. Rules: tools/topics.py.\n\nFacts:\n"
                + ("\n".join(f_lines) or "  none") + "\n\nChecked key points not yet promoted to a fact:\n"
                + ("\n".join(p_lines) or "  none")
                + (f"\n\n{other} more facts and checked points are outside this theme or query; they may be cited too "
                   "(tools/q facts, tools/q points --status checked)." if other else "") + "\n-->\n")
    print(f"wrote {os.path.relpath(path, L.ROOT)}: {len(f_lines)} facts and {len(p_lines)} points listed")


def cmd_show(a):
    path = os.path.join(DIR, a.slug + ".md")
    if not os.path.isfile(path):
        sys.exit(f"no topic page {a.slug!r}; have: " + ", ".join(os.path.basename(p)[:-3] for p in pages()))
    ev = evidence()
    facts, points, qs, cs, rs = ev
    _, warn, ids = check_page(path, ev)
    with open(path, encoding="utf-8") as f:
        print(f.read().rstrip())
    print("\n---\n\n## Evidence cited\n")
    for i in ids:
        if i in facts:
            print(f"- {i} (fact): {facts[i]['fact']}" + (f" Caveat: {facts[i]['caveat']}." if facts[i].get("caveat") else ""))
        elif i in points:
            p = points[i]
            print(f"- {i} ({p['status']} point, {p['source_id']}): {p['point']} " + L.evidence(p["quote"], L.data_names(p)))
        elif i in qs:
            print(f"- {i} ({qs[i]['status']} question): {qs[i]['question']}")
        elif i in cs:
            print(f"- {i} ({cs[i]['status']} conflict): {cs[i]['about']}")
        elif i in rs:
            r = rs[i]
            print(f"- {i} ({r['status']} {r['kind']}{', due ' + TR.due_text(r) if r.get('due') else ''}): {r['text']} "
                  + "; ".join(f"{p}: {TR.cell(TR.state(r, p, points))}" for p in r["applies_to"]))
        else:
            print(f"- {i}: NOT FOUND")
    if warn:
        print("\n## Needs attention\n\n" + "\n".join("- " + w.split(": ", 1)[1] for w in warn))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("draft"); s.add_argument("slug"); s.add_argument("--title", required=True)
    s.add_argument("--theme"); s.add_argument("--query")
    s = sub.add_parser("show"); s.add_argument("slug")
    sub.add_parser("check")
    a = ap.parse_args()
    if a.cmd == "draft":
        cmd_draft(a)
    elif a.cmd == "show":
        cmd_show(a)
    else:
        ev, bad, warn = evidence(), [], []
        for path in pages():
            b, w, _ = check_page(path, ev)
            bad, warn = bad + b, warn + w
        for line in bad + ["warning: " + w for w in warn]:
            print(line)
        print(f"TOPIC PROBLEMS: {len(bad)} (pages {len(pages())})")
        print(f"TOPIC WARNINGS: {len(warn)}")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
