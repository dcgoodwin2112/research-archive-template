#!/usr/bin/env python3
"""Requirements and commitments: who must do what by when, and who has. Stored in data/requirements.jsonl.
A requirement is set on others (a law, a memo, a standard); a commitment is one party's own promise. Each rests on
key points that state it, and holds one mark per party: what the evidence shows that party has done.

Usage: python3 -I tools/tracker.py add --kind requirement --text "..." --point p004 --applies-to A,B,group
                                       [--due YYYY-MM-DD --due-basis stated|computed --due-note "..."]
                                       [--theme NAME] [--set-by PARTY]
       python3 -I tools/tracker.py mark <id> <party> --state met|claimed|not-met --point p009 [--as-of DATE] [--note "..."]
       python3 -I tools/tracker.py mark <id> <party> --state not-found --searched "where you looked"
       python3 -I tools/tracker.py unmark <id> <party>
       python3 -I tools/tracker.py set-due <id> YYYY-MM-DD|none [--due-basis stated|computed] [--due-note "..."]
       python3 -I tools/tracker.py close <id> --reason "..."      |  reopen <id>  |  check

Rules (the commands refuse, check reports):
- The record cites the key point(s) that state the duty; a commitment needs the party's own words promising it.
- A mark says what the evidence shows, never what the date implies: met (the thing itself is held or measured),
  claimed (the party says so), not-met (evidence that it has not), not-found (looked on a date; says where).
  met, claimed and not-met rest on a key point; while that point is unchecked the mark is a lead.
- "Overdue" and "no evidence" are worked out when read (the due date has passed and no mark says met or claimed;
  there is no mark), and are never stored.
- A due date worked out from the text ("within 90 days") is recorded as computed, with the working in --due-note.
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

KINDS = ("requirement", "commitment")
STATUS = ("open", "closed")
STATES = ("met", "claimed", "not-met", "not-found")
BASIS = ("stated", "computed")
DUE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$")
ORDER = ("id", "kind", "text", "status", "theme", "set_by", "applies_to", "point_ids", "due", "due_basis", "due_note",
         "marks", "history", "added", "closed", "closed_reason")
MARK = ("party", "state", "point_id", "searched", "note", "as_of", "added", "replaced")


def _trim(d, order):
    return {k: d[k] for k in order if k in d and d[k] not in (None, "", [])}


def clean(r):
    out = _trim(r, ORDER)
    for k in ("marks", "history"):
        if k in out:
            out[k] = [_trim(m, MARK) for m in out[k]]
    return out


def save(rs):
    L.write_jsonl(L.REQUIREMENTS, [clean(r) for r in rs])


def vocabulary():
    """(party codes or None when the archive lists none, groups) from archive.json "parties" and "party_groups"."""
    cfg = L.config()
    parties = [p["code"] if isinstance(p, dict) else p for p in cfg.get("parties", [])]
    return (set(parties) if parties else None), cfg.get("party_groups", {})


def labels():
    return {p["code"]: p.get("name", p["code"]) for p in L.config().get("parties", []) if isinstance(p, dict)}


def expand(names):
    """Party codes for a list of codes and group names, in order, each once."""
    known, groups = vocabulary()
    out = []
    for n in names:
        for p in groups.get(n, [n]):
            if known is not None and p not in known:
                sys.exit(f"unknown party {p!r}: archive.json \"parties\" lists {', '.join(sorted(known))}"
                         + (f"; groups: {', '.join(sorted(groups))}" if groups else ""))
            if p not in out:
                out.append(p)
    return out


def due_end(due):
    """The last day a due date covers, as YYYY-MM-DD text that compares with a date: 2027 is the end of 2027."""
    return due + ("-12-31" if len(due) == 4 else "-31" if len(due) == 7 else "")


def due_text(r):
    return ("~" if r.get("due_basis") == "computed" else "") + r["due"] if r.get("due") else ""


def state(r, party, points, today=None):
    """What one cell says: {"state", "point", "as_of", "lead", "overdue", "searched", "note"}. state is the party's
    mark, or "no evidence". lead: the mark rests on a point nobody has checked yet. overdue: the record is open, its
    due date has passed and no mark says met or claimed."""
    today = today or L.TODAY
    m = next((x for x in r.get("marks", []) if x["party"] == party), None)
    s = m["state"] if m else "no evidence"
    out = {"state": s}
    if m:
        for k, v in (("point", m.get("point_id")), ("as_of", m.get("as_of")), ("searched", m.get("searched")),
                     ("note", m.get("note"))):
            if v:
                out[k] = v
        if m.get("point_id") and points.get(m["point_id"], {}).get("status") != "checked":
            out["lead"] = True
    if r.get("status") == "open" and r.get("due") and due_end(r["due"]) < today and s not in ("met", "claimed"):
        out["overdue"] = True
    return out


def cell(c):
    """One cell as text: met [p004], claimed? [p009], no evidence, overdue."""
    t = c["state"] + ("?" if c.get("lead") else "")
    if c.get("point"):
        t += f" [{c['point']}]"
    return t + (", overdue" if c.get("overdue") else "")


def problems(rs):
    themes = {t["name"] for t in L.config()["themes"]}
    points = {p["id"]: p for p in L.read_jsonl(L.POINTS)}
    known, _ = vocabulary()
    bad, seen = [], set()
    for r in rs:
        rid = r.get("id", "?")
        miss = [k for k in ("id", "kind", "text", "status", "applies_to", "point_ids", "added") if not r.get(k)]
        if miss:
            bad.append(f"{rid}: missing {', '.join(miss)}")
            continue
        if not re.fullmatch(r"r\d{3,}", rid) or rid in seen:
            bad.append(f"{rid}: id must be unique and look like r001")
        seen.add(rid)
        bad += [f"{rid}: unknown key {k}" for k in r if k not in ORDER]
        if r["kind"] not in KINDS:
            bad.append(f"{rid}: kind {r['kind']!r}")
        if r["status"] not in STATUS:
            bad.append(f"{rid}: status {r['status']!r}")
        if r["status"] == "closed" and not r.get("closed_reason"):
            bad.append(f"{rid}: a closed record needs its reason")
        if r.get("theme") and r["theme"] not in themes:
            bad.append(f"{rid}: unknown theme {r['theme']!r}")
        if len(set(r["applies_to"])) != len(r["applies_to"]):
            bad.append(f"{rid}: a party is listed twice")
        for p in r["applies_to"] + ([r["set_by"]] if r.get("set_by") else []):
            if known is not None and p not in known:
                bad.append(f"{rid}: unknown party {p!r}")
        if r["kind"] == "commitment" and (len(r["applies_to"]) != 1 or r.get("set_by") != r["applies_to"][0]):
            bad.append(f"{rid}: a commitment is one party's own promise: one party, and set_by is that party")
        for p in r["point_ids"]:
            if p not in points:
                bad.append(f"{rid}: unknown point {p}")
            elif points[p].get("status") == "rejected":
                bad.append(f"{rid}: rests on rejected point {p}")
        if r.get("due"):
            if not DUE.match(r["due"]):
                bad.append(f"{rid}: due {r['due']!r} is not YYYY, YYYY-MM or YYYY-MM-DD")
            if r.get("due_basis") not in BASIS:
                bad.append(f"{rid}: due_basis must be stated or computed")
            elif r["due_basis"] == "computed" and not r.get("due_note"):
                bad.append(f"{rid}: a computed due date needs due_note (the working)")
        elif r.get("due_basis") or r.get("due_note"):
            bad.append(f"{rid}: due_basis or due_note without a due date")
        marked = set()
        for m in r.get("marks", []):
            who = m.get("party", "?")
            bad += [f"{rid}: mark for {who}: unknown key {k}" for k in m if k not in MARK]
            if who not in r["applies_to"] or who in marked:
                bad.append(f"{rid}: mark for {who}: one mark for each party the record applies to")
            marked.add(who)
            if m.get("state") not in STATES:
                bad.append(f"{rid}: mark for {who}: state {m.get('state')!r}")
            elif m["state"] == "not-found":
                if not m.get("searched") or m.get("point_id"):
                    bad.append(f"{rid}: mark for {who}: not-found says where it looked (searched) and has no point")
            elif m.get("point_id") not in points:
                bad.append(f"{rid}: mark for {who}: needs a key point (unknown point {m.get('point_id')})")
            elif points[m["point_id"]].get("status") == "rejected":
                bad.append(f"{rid}: mark for {who}: rests on rejected point {m['point_id']}")
            if not L.DATE.match(m.get("as_of", "")):
                bad.append(f"{rid}: mark for {who}: as_of must be YYYY-MM-DD")
    return bad


def find(rs, rid):
    r = next((x for x in rs if x["id"] == rid), None)
    if not r:
        sys.exit(f"no requirement {rid!r}")
    return r


def _unmark(r, party):
    old = next((m for m in r.get("marks", []) if m["party"] == party), None)
    if old:
        r["marks"].remove(old)
        r.setdefault("history", []).append(dict(old, replaced=L.TODAY))
    return old


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add")
    s.add_argument("--kind", required=True, choices=KINDS); s.add_argument("--text", required=True)
    s.add_argument("--point", action="append", required=True)
    s.add_argument("--applies-to", action="append", required=True, help="party codes or group names, comma-separated")
    s.add_argument("--set-by"); s.add_argument("--theme")
    s.add_argument("--due"); s.add_argument("--due-basis", choices=BASIS); s.add_argument("--due-note")
    s = sub.add_parser("mark"); s.add_argument("id"); s.add_argument("party")
    s.add_argument("--state", required=True, choices=STATES); s.add_argument("--point"); s.add_argument("--searched")
    s.add_argument("--as-of"); s.add_argument("--note")
    s = sub.add_parser("unmark"); s.add_argument("id"); s.add_argument("party")
    s = sub.add_parser("set-due"); s.add_argument("id"); s.add_argument("due")
    s.add_argument("--due-basis", choices=BASIS); s.add_argument("--due-note")
    s = sub.add_parser("close"); s.add_argument("id"); s.add_argument("--reason", required=True)
    s = sub.add_parser("reopen"); s.add_argument("id")
    sub.add_parser("check")
    a = ap.parse_args()
    rs = L.read_jsonl(L.REQUIREMENTS)
    if a.cmd == "check":
        bad = problems(rs)
        for b in bad:
            print(b)
        print(f"REQUIREMENT PROBLEMS: {len(bad)} (requirements {len(rs)}, open {sum(r.get('status') == 'open' for r in rs)})")
        sys.exit(1 if bad else 0)
    if a.cmd == "add":
        n = max([int(r["id"][1:]) for r in rs if re.fullmatch(r"r\d+", r.get("id", ""))] or [0]) + 1
        parties = expand([x.strip() for v in a.applies_to for x in v.split(",") if x.strip()])
        r = {"id": f"r{n:03d}", "kind": a.kind, "text": a.text.strip(), "status": "open", "theme": a.theme,
             "set_by": a.set_by or (parties[0] if a.kind == "commitment" and len(parties) == 1 else None),
             "applies_to": parties, "point_ids": a.point, "due": a.due,
             "due_basis": a.due_basis or ("stated" if a.due else None), "due_note": a.due_note, "added": L.TODAY}
        if any(x["text"].strip().lower() == r["text"].lower() and x["kind"] == r["kind"] for x in rs):
            sys.exit("this requirement is already recorded")
        rs.append(r)
    else:
        r = find(rs, a.id)
        if a.cmd in ("mark", "unmark"):
            if a.party not in r["applies_to"]:
                sys.exit(f"{r['id']} does not apply to {a.party!r}; it applies to {', '.join(r['applies_to'])}")
            old = _unmark(r, a.party)
            if a.cmd == "unmark" and not old:
                sys.exit(f"{r['id']} has no mark for {a.party}")
            if a.cmd == "mark":
                r.setdefault("marks", []).append(
                    {"party": a.party, "state": a.state, "point_id": a.point, "searched": a.searched, "note": a.note,
                     "as_of": a.as_of or L.TODAY, "added": L.TODAY})
        elif a.cmd == "set-due":
            if a.due == "none":
                for k in ("due", "due_basis", "due_note"):
                    r.pop(k, None)
            else:
                r.update(due=a.due, due_basis=a.due_basis or r.get("due_basis") or "stated")
                if a.due_note or r["due_basis"] == "stated":
                    r["due_note"] = a.due_note
        elif a.cmd == "close":
            r.update(status="closed", closed=L.TODAY, closed_reason=a.reason.strip())
        else:
            r.update(status="open")
            for k in ("closed", "closed_reason"):
                r.pop(k, None)
    bad = [b for b in problems(rs) if b.startswith(r["id"] + ":")]
    if bad:
        sys.exit("not saved: " + "; ".join(bad))
    save(rs)
    points = {p["id"]: p for p in L.read_jsonl(L.POINTS)}
    out = clean(r)
    out.pop("history", None)
    out["now"] = {p: cell(state(r, p, points)) for p in r["applies_to"]}
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
