#!/usr/bin/env python3
"""The facts sheet: data/facts.jsonl + templates/facts-sheet.md -> reports/facts-sheet.md.

Usage: python3 -I tools/facts.py build      write the sheet
       python3 -I tools/facts.py check [--strict]
                                            exit 1 if the sheet is out of step or a fact breaks a rule; lists as
                                            warnings the figures and quotations a fact holds that none of its points
                                            holds (--strict: exit 1 on those too)
       python3 -I tools/facts.py add --section "..." --fact "..." --as-of "..." --source ID [--source ID ...]
                                     [--check "notes/<file>.md #<n>"] [--point p004 ...] [--caveat "..."]
                                     [--recheck-by YYYY-MM-DD]
                                            append a fact (refused if it breaks a rule) and rebuild the sheet;
                                            --check defaults to the checks logged for the --point items;
                                            --recheck-by marks it fast-changing
       python3 -I tools/facts.py revise <id> [--fact "..."] [--caveat "..."] [--as-of "..."] [--add-point p012]
                                     [--drop-point p004] [--recheck-by YYYY-MM-DD|none]
                                            correct a fact: the old wording is kept in "was" with the day it was
                                            replaced; refused if the result breaks a rule; rebuilds the sheet
       python3 -I tools/facts.py supersede <id> --by <newer-id>|none
                                            mark a fact that still holds for its date but that a newer fact has
                                            overtaken (a later count of the same thing); pages citing it without the
                                            newer one are listed as warnings by topics.py check and check_reports.py

Fact fields: id, section, fact, as_of, source_ids (record ids), caveat, check, added, and optional fast_changing
(true) with recheck_by (YYYY-MM-DD), superseded_by (the fact that gives the newer state), and was (earlier wordings, each with the day it was replaced; set by revise). Rules checked:
- ids are unique; every source id is a record; at least one of them has verification "verified" and a type
  that is not in archive.json "weak_types" (for example an encyclopedia: fine for leads, not as sole support);
- `check` names at least one verification-log row as "notes/<file>.md #<n>", and that file has a table row
  whose first cell is <n>;
- a fast-changing fact has a recheck_by date;
- optional point_ids (data/points.jsonl): each must exist, be checked, belong to one of the fact's sources,
  and not be part of an open conflict (data/conflicts.jsonl).
Warnings, for a fact with point_ids: a number of two or more digits, or a quotation of four words and 15 characters or more, that is
in the fact and in none of its points (statement, quotation, event date). A figure is also accepted from the fact's
as_of or caveat and from the date or title of its sources, so a figure worked out from the points, or a count read
from the archive's own tables, is stated again in the caveat with how it was reached. A fact should say no more
than the points behind it. Facts without point_ids are not compared.
The template holds the prose; the line {{facts}} is replaced by one table per section, in file order.
"""
import os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

REF = re.compile(r"(notes/[^\s#;,]+\.md)\s+#(\d+)")
esc = lambda s: str(s).replace("|", "\\|").replace("\n", " ")


def render(facts, recs):
    by = {r["id"]: r for r in recs}
    sections = {}
    for f in facts:
        src = f.get("source_text") or "; ".join("[{}]({})".format(esc(by[s]["title"]).replace("[", "(").replace("]", ")"), L.href(by[s], "../"))
                        if s in by else f"unknown source {s}" for s in f.get("source_ids", []))
        row = [("⟳ " if f.get("fast_changing") else "") + ("(secondary) " if f.get("secondary") else "")
               + (f"(superseded by {f['superseded_by']}) " if f.get("superseded_by") else "") + esc(f["fact"]), esc(f["as_of"]), src,
               esc(f.get("caveat", "")), esc(f["check"]), f.get("recheck_by") or ""]
        sections.setdefault(f["section"], []).append("| " + " | ".join(row) + " |")
    head = "| Fact | As of | Source | Caveat | Check | Recheck by |\n|---|---|---|---|---|---|\n"
    with open(L.SHEET_TEMPLATE, encoding="utf-8") as fh:
        tpl = fh.read()
    for name in list(sections):             # a section with its own {{facts:Name}} line is placed there, under the template's prose
        mark = "{{facts:" + name + "}}"
        if mark in tpl:
            tpl = tpl.replace(mark, head + "\n".join(sections.pop(name)))
    tpl = re.sub(r"\{\{facts:[^}\n]+\}\}", "No facts recorded yet.", tpl)
    body = "\n\n".join(f"## {name}\n\n" + head + "\n".join(rows) for name, rows in sections.items())
    assert "{{facts}}" in tpl or not sections, ("templates/facts-sheet.md needs a {{facts}} line, or a {{facts:Section}} line "
                                               "for each of: " + "; ".join(sections))
    return tpl.replace("{{name}}", L.config()["name"]).replace("{{facts}}", body or "No facts recorded yet.")


def log_rows(path, cache={}):
    if path not in cache:
        rows = set()
        if os.path.isfile(L.P(path)):
            with open(L.P(path), encoding="utf-8") as f:
                rows = {l.split("|")[1].strip() for l in f if l.startswith("|") and l.count("|") > 2}
        cache[path] = rows if os.path.isfile(L.P(path)) else None
    return cache[path]


def problems(facts, recs):
    by = {r["id"]: r for r in recs}
    weak = set(L.config().get("weak_types", []))
    points = {p["id"]: p for p in L.read_jsonl(L.POINTS)}
    disputed = {}
    for c in L.read_jsonl(L.CONFLICTS):
        if c.get("status") == "open":
            for i in c.get("point_ids", []):
                disputed.setdefault(i, []).append(c["id"])
    bad, seen = [], set()
    for f in facts:
        fid = f.get("id", "?")
        miss = [k for k in ("id", "section", "fact", "as_of", "source_ids", "check") if not f.get(k)]
        if miss:
            bad.append(f"{fid}: missing {', '.join(miss)}")
            continue
        if fid in seen:
            bad.append(f"{fid}: duplicate id")
        seen.add(fid)
        unknown = [s for s in f["source_ids"] if s not in by]
        if unknown:
            bad.append(f"{fid}: unknown source id {', '.join(unknown)}")
        elif not any(by[s]["verification"] == "verified" for s in f["source_ids"]):
            if not (f.get("secondary") and f.get("caveat")):    # an attributed claim: allowed only when it says so
                bad.append(f"{fid}: no verified source (unreviewed, snippet and secondary sources do not support a fact alone; "
                           "a claim that is only reported needs a `secondary` reason and a caveat)")
        elif all(by[s]["type"] in weak for s in f["source_ids"] if by[s]["verification"] == "verified"):
            bad.append(f"{fid}: its only verified sources have a weak type ({', '.join(sorted(weak))}); add a primary source")
        refs = REF.findall(f["check"])
        if not refs:
            bad.append(f"{fid}: check must name a verification-log row as notes/<file>.md #<n>")
        for path, n in refs:
            rows = log_rows(path)
            if rows is None:
                bad.append(f"{fid}: no file {path}")
            elif n not in rows:
                bad.append(f"{fid}: {path} has no table row {n}")
        for pid in f.get("point_ids", []):
            pt = points.get(pid)
            if not pt:
                bad.append(f"{fid}: unknown point {pid}")
            elif pt["status"] != "checked" or pt["source_id"] not in f["source_ids"]:
                bad.append(f"{fid}: point {pid} must be checked and belong to one of the fact's sources")
            elif [i["source"] for i in (pt.get("compute") or {}).get("inputs", []) if i.get("source") and i["source"] not in f["source_ids"]]:
                bad.append(f"{fid}: point {pid} also reads a file of "
                           + ", ".join(sorted({i["source"] for i in pt["compute"]["inputs"] if i.get("source") and i["source"] not in f["source_ids"]}))
                           + ": name it among the fact's sources (--source), so that its verification counts too")
            elif pid in disputed:
                bad.append(f"{fid}: point {pid} is in open conflict {', '.join(disputed[pid])}; resolve it first")
        if f.get("superseded_by") and (f["superseded_by"] == fid or f["superseded_by"] not in {x.get("id") for x in facts}):
            bad.append(f"{fid}: superseded_by must name another fact")
        if f.get("fast_changing") and not L.DATE.match(f.get("recheck_by") or ""):
            bad.append(f"{fid}: a fast-changing fact needs recheck_by (YYYY-MM-DD)")
    return bad


def beyond_points(f, points, recs=None):
    """What a fact states that none of its points holds: (figures, quotations). Empty for a fact with no point_ids.
    A figure also counts as held when it is in the fact's as_of or caveat (a date, or a figure the caveat says was
    worked out) or in the date or title of one of its sources ("the 2025 inventory", "the report of 11 June 2026")."""
    held = [points[i] for i in f.get("point_ids", []) if i in points]
    if not held:
        return [], []
    import points as PT, check_reports as CR
    text = " ".join(" ".join([p["point"], p["quote"], p.get("date") or ""]) for p in held)
    by = {r["id"]: r for r in (recs if recs is not None else L.read_jsonl(L.RECORDS))}
    own = " ".join([f.get("as_of", ""), f.get("caveat", "")] + [" ".join(str(by[s].get(k) or "") for k in ("date", "sort_date", "title"))
                                                                for s in f.get("source_ids", []) if s in by])
    figs = sorted(PT.figures(f["fact"]) - PT.figures(text) - PT.figures(own))
    have = CR.qnorm(text)
    quotes = [q for q in CR.quotes(f["fact"]) if CR.qnorm(q) not in have]
    return figs, quotes


def warnings(facts):
    points, recs = {p["id"]: p for p in L.read_jsonl(L.POINTS)}, L.read_jsonl(L.RECORDS)
    out = []
    for f in facts:
        figs, quotes = beyond_points(f, points, recs)
        if figs:
            out.append(f"warn {f['id']}: {', '.join(figs)} in the fact is in none of its points ({', '.join(f['point_ids'])})")
        out += [f"warn {f['id']}: quotation \"{q[:60]}\" is in none of its points" for q in quotes]
    return out


def add(argv):
    import argparse, json
    ap = argparse.ArgumentParser(prog="facts.py add")
    for k in ("section", "fact", "as-of"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--check")
    ap.add_argument("--source", action="append", required=True, help="a source id; repeat for more")
    ap.add_argument("--point", action="append", default=[], help="a checked key point the fact rests on; repeat for more")
    ap.add_argument("--caveat", default="")
    ap.add_argument("--recheck-by")
    a = ap.parse_args(argv)
    L.lock("facts")                                     # several agents may add at once: ids are given one at a time
    facts, recs = L.read_jsonl(L.FACTS), L.read_jsonl(L.RECORDS)
    if not a.check:                                     # the checks already logged for the points it is promoted from
        pts = {p["id"]: p for p in L.read_jsonl(L.POINTS)}
        a.check = "; ".join(dict.fromkeys(pts[i]["check"] for i in a.point if pts.get(i, {}).get("check")))
        if not a.check:
            sys.exit("give --check \"notes/<file>.md #<n>\", or promote from points whose check was logged "
                     "(tools/points.py review --log)")
    n = max([int(f["id"][1:]) for f in facts if re.fullmatch(r"f\d+", f.get("id", ""))] or [0]) + 1
    f = {"id": f"f{n:03d}", "section": a.section, "fact": a.fact.strip(), "as_of": a.as_of, "source_ids": a.source,
         "caveat": a.caveat, "check": a.check, "added": L.TODAY}
    if a.point:
        f["point_ids"] = a.point
    if a.recheck_by:
        f.update(fast_changing=True, recheck_by=a.recheck_by)
    bad = [b for b in problems(facts + [f], recs) if b.startswith(f["id"] + ":")]
    if bad:
        sys.exit("not saved: " + "; ".join(bad))
    L.write_jsonl(L.FACTS, facts + [f])
    with open(L.SHEET, "w", encoding="utf-8") as fh:
        fh.write(render(facts + [f], recs))
    print(json.dumps(f, ensure_ascii=False, indent=1))
    have = sorted({x["section"] for x in facts})
    if have and a.section not in have:
        print(f"note: {a.section!r} is a new section of the facts sheet. Sections so far: {'; '.join(have)}", file=sys.stderr)
    figs, quotes = beyond_points(f, {p["id"]: p for p in L.read_jsonl(L.POINTS)})   # a fact should say no more than its points
    if figs:
        print(f"note: {', '.join(figs)} in the fact is in none of its points ({', '.join(a.point)}). "
              "Add the point that carries it, with --point.", file=sys.stderr)
    for q in quotes:
        print(f"note: the quotation \"{q[:60]}\" is in none of its points: quote a point's own words.", file=sys.stderr)


def revise(argv):
    import argparse, json
    ap = argparse.ArgumentParser(prog="facts.py revise")
    ap.add_argument("id")
    for k in ("fact", "caveat", "as-of", "recheck-by"):
        ap.add_argument("--" + k)
    ap.add_argument("--add-point", action="append", default=[])
    ap.add_argument("--drop-point", action="append", default=[])
    a = ap.parse_args(argv)
    L.lock("facts")
    facts, recs = L.read_jsonl(L.FACTS), L.read_jsonl(L.RECORDS)
    f = next((x for x in facts if x.get("id") == a.id), None)
    if not f:
        sys.exit(f"no fact {a.id!r}")
    before = json.dumps(f, sort_keys=True)
    old = {k: f.get(k, "") for k, v in (("fact", a.fact), ("caveat", a.caveat), ("as_of", a.as_of)) if v is not None and v.strip() != f.get(k, "")}
    for k, v in (("fact", a.fact), ("caveat", a.caveat), ("as_of", a.as_of)):
        if v is not None:
            f[k] = v.strip()
    missing = [i for i in a.drop_point if i not in f.get("point_ids", [])]
    if missing:
        sys.exit(f"{a.id} does not rest on {', '.join(missing)}")
    pts = {p["id"]: p for p in L.read_jsonl(L.POINTS)}
    ids = [i for i in f.get("point_ids", []) if i not in a.drop_point] + [i for i in a.add_point if i not in f.get("point_ids", [])]
    if a.add_point or a.drop_point:
        f["point_ids"] = ids
        if not ids:
            del f["point_ids"]
        for i in a.add_point:                           # a new point brings its source and its logged check with it
            pt = pts.get(i, {})
            if pt.get("source_id") and pt["source_id"] not in f["source_ids"]:
                f["source_ids"].append(pt["source_id"])
            if pt.get("check") and pt["check"] not in f["check"]:
                f["check"] = "; ".join(x for x in (f["check"], pt["check"]) if x)
    if a.recheck_by == "none":
        f.pop("fast_changing", None), f.pop("recheck_by", None)
    elif a.recheck_by:
        f.update(fast_changing=True, recheck_by=a.recheck_by)
    if json.dumps(f, sort_keys=True) == before:
        sys.exit("nothing to revise: give --fact, --caveat, --as-of, --add-point, --drop-point or --recheck-by with a new value")
    if old:
        f.setdefault("was", []).append(old | {"replaced": L.TODAY})
    bad = [b for b in problems(facts, recs) if b.startswith(f["id"] + ":")]
    if bad:
        sys.exit("not saved: " + "; ".join(bad))
    L.write_jsonl(L.FACTS, facts)
    with open(L.SHEET, "w", encoding="utf-8") as fh:
        fh.write(render(facts, recs))
    print(json.dumps(f, ensure_ascii=False, indent=1))
    figs, quotes = beyond_points(f, pts)
    if figs:
        print(f"note: {', '.join(figs)} in the fact is in none of its points ({', '.join(f.get('point_ids', []))}).", file=sys.stderr)
    for q in quotes:
        print(f"note: the quotation \"{q[:60]}\" is in none of its points: quote a point's own words.", file=sys.stderr)


def supersede(argv):
    import argparse, json
    ap = argparse.ArgumentParser(prog="facts.py supersede")
    ap.add_argument("id")
    ap.add_argument("--by", required=True, help="the newer fact's id, or none to remove the mark")
    a = ap.parse_args(argv)
    L.lock("facts")
    facts, recs = L.read_jsonl(L.FACTS), L.read_jsonl(L.RECORDS)
    f = next((x for x in facts if x.get("id") == a.id), None)
    if not f:
        sys.exit(f"no fact {a.id!r}")
    f.pop("superseded_by", None)
    if a.by != "none":
        f["superseded_by"] = a.by
        if next((x for x in facts if x.get("id") == a.by), {}).get("superseded_by"):
            sys.exit(f"{a.by} is itself superseded: name the newest fact")
    bad = [b for b in problems(facts, recs) if b.startswith(f["id"] + ":")]
    if bad:
        sys.exit("not saved: " + "; ".join(bad))
    for x in facts:                                     # facts that pointed at this one now point at the newest
        if a.by != "none" and x.get("superseded_by") == a.id:
            x["superseded_by"] = a.by
    L.write_jsonl(L.FACTS, facts)
    with open(L.SHEET, "w", encoding="utf-8") as fh:
        fh.write(render(facts, recs))
    print(json.dumps(f, ensure_ascii=False, indent=1))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "supersede":
        return supersede(sys.argv[2:])
    if cmd == "add":
        return add(sys.argv[2:])
    if cmd == "revise":
        return revise(sys.argv[2:])
    if cmd not in ("build", "check"):
        sys.exit(__doc__)
    facts, recs = L.read_jsonl(L.FACTS), L.read_jsonl(L.RECORDS)
    text = render(facts, recs)
    if cmd == "build":
        os.makedirs(os.path.dirname(L.SHEET), exist_ok=True)
        with open(L.SHEET, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"facts sheet written: {len(facts)} facts")
        return
    bad = problems(facts, recs)
    on_disk = open(L.SHEET, encoding="utf-8").read() if os.path.isfile(L.SHEET) else None
    if on_disk != text:
        bad.append("reports/facts-sheet.md is out of step; run: python3 -I tools/facts.py build")
    warn = warnings(facts)
    for b in bad + warn:
        print(b)
    print(f"FACT WARNINGS: {len(warn)}")
    print(f"FACT PROBLEMS: {len(bad)} (facts {len(facts)})")
    sys.exit(1 if bad or (warn and "--strict" in sys.argv[2:]) else 0)


if __name__ == "__main__":
    main()
