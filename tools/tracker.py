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
       python3 -I tools/tracker.py revise <id> [--text "..."] [--add-point p012] [--drop-point p004]
                                          [--add-party A,group] [--drop-party B] [--theme NAME]
       python3 -I tools/tracker.py close <id> --reason "..."      |  reopen <id>  |  check

Rules (the commands refuse, check reports):
- The record cites the key point(s) that state the duty; a commitment needs the party's own words promising it.
- A mark says what the evidence shows, never what the date implies: met (the thing itself is held or measured),
  claimed (the party says so), not-met (evidence that it has not), not-found (looked on a date; says where).
  met, claimed and not-met rest on a key point; while that point is unchecked the mark is a lead.
- "Overdue" and "no evidence" are worked out when read (the due date has passed and no mark says met or claimed;
  there is no mark), and are never stored.
- revise corrects a record: the old text is kept in "was", and a dropped party's mark moves to "history". A duty
  that changed (a new deadline in a new memo) is a new record; close the old one with the reason.
- Party names (--applies-to, --set-by, mark) are codes from archive.json "parties" and "party_groups" once it lists
  any; before that, any name without a comma.
- A due date worked out from the text ("within 90 days") is recorded as computed, with the working in --due-note.
"""
import argparse, calendar, copy, datetime, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

KINDS = ("requirement", "commitment")
STATUS = ("open", "closed")
STATES = ("met", "claimed", "not-met", "not-found")
BASIS = ("stated", "computed")
DUE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$")
ORDER = ("id", "kind", "text", "status", "theme", "set_by", "applies_to", "point_ids", "due", "due_basis", "due_note",
         "marks", "history", "was", "added", "closed", "closed_reason")
MARK = ("party", "state", "point_id", "searched", "note", "as_of", "added", "replaced")


def _trim(d, order):
    return {k: d[k] for k in order if k in d and d[k] not in (None, "", [])}


def clean(r):
    out = _trim(r, ORDER)
    if "was" in out:
        out["was"] = [_trim(w, ("text", "replaced")) for w in out["was"]]
    for k in ("marks", "history"):
        if k in out:
            out[k] = [_trim(m, MARK) for m in out[k]]
    return out


def save(rs):
    L.write_jsonl(L.REQUIREMENTS, [clean(r) for r in rs])


STR = ("id", "kind", "text", "status", "theme", "set_by", "due", "due_basis", "due_note", "added", "closed", "closed_reason")
RESERVED = ("id", "due", "requirement")     # column names of tools/q grid


def shape(r):
    """Why a line cannot be read as a requirement at all ("" when it can). The other tools skip such a line; check reports it."""
    if not isinstance(r, dict):
        return "not a JSON object"
    for k in STR:
        if k in r and not isinstance(r[k], str):
            return f"{k} must be text"
    for k in ("id", "kind", "text", "status", "added"):
        if not r.get(k):
            return f"missing {k}"
    for k in ("applies_to", "point_ids"):
        if not isinstance(r.get(k), list) or not r[k] or not all(isinstance(x, str) and x for x in r[k]):
            return f"{k} must be a list of names"
    for k in ("marks", "history"):
        if k in r and not (isinstance(r[k], list) and all(
                isinstance(m, dict) and all(isinstance(v, str) for v in m.values()) and m.get("party") and m.get("state") for m in r[k])):
            return f"{k} must be a list of marks, each with a party and a state, all text"
    if "was" in r and not (isinstance(r["was"], list) and all(
            isinstance(w, dict) and all(isinstance(v, str) for v in w.values()) for w in r["was"])):
        return "was must be a list of earlier texts"
    return ""


def load():
    """The requirements the other tools can use: lines that read as one, each id once. tracker.py check reports the rest."""
    out, seen = [], set()
    for r in L.read_jsonl(L.REQUIREMENTS):
        if not shape(r) and r["id"] not in seen:
            seen.add(r["id"])
            out.append(r)
    return out


def real(date):
    try:
        return bool(datetime.date.fromisoformat(date))
    except (TypeError, ValueError):
        return False


def vocabulary():
    """(party codes or None when the archive lists none, groups) from archive.json "parties" and "party_groups"."""
    cfg = L.config()
    parties = [p["code"] if isinstance(p, dict) else p for p in cfg.get("parties", [])]
    groups = cfg.get("party_groups", {})
    clash = sorted(set(parties) & set(groups))
    if clash:
        sys.exit(f"archive.json: {', '.join(clash)} is both a party and a group in party_groups; rename one")
    return (set(parties) if parties else None), groups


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
    if len(due) == 7:
        return f"{due}-{calendar.monthrange(int(due[:4]), int(due[5:]))[1]:02d}"
    return due + ("-12-31" if len(due) == 4 else "")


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
    for n, r in enumerate(rs, 1):
        rid = r.get("id", "?") if isinstance(r, dict) and isinstance(r.get("id", "?"), str) else "?"
        if shape(r):
            bad.append(f"{rid}: line {n}: {shape(r)}")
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
        for p in r["applies_to"]:
            if "," in p or p in RESERVED:
                bad.append(f"{rid}: party {p!r}: a party name has no comma and is not one of {', '.join(RESERVED)}")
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
            if not DUE.match(r["due"]) or (len(r["due"]) == 10 and not real(r["due"])):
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
            elif not m.get("point_id"):
                bad.append(f"{rid}: mark for {who}: {m['state']} needs --point, the key point that shows it")
            elif m["point_id"] not in points:
                bad.append(f"{rid}: mark for {who}: unknown point {m['point_id']}")
            elif points[m["point_id"]].get("status") == "rejected":
                bad.append(f"{rid}: mark for {who}: rests on rejected point {m['point_id']}")
            if not real(m.get("as_of", "")):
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
    L.lock("requirements")                              # the whole file is rewritten: one writer at a time
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add")
    s.add_argument("--kind", required=True, choices=KINDS); s.add_argument("--text", required=True)
    s.add_argument("--point", action="append", required=True)
    s.add_argument("--applies-to", action="append", required=True, help="party codes or group names, comma-separated")
    s.add_argument("--set-by", help="the party that set the duty; a party code once archive.json lists parties")
    s.add_argument("--theme")
    s.add_argument("--due"); s.add_argument("--due-basis", choices=BASIS); s.add_argument("--due-note")
    s = sub.add_parser("mark"); s.add_argument("id"); s.add_argument("party")
    s.add_argument("--state", required=True, choices=STATES); s.add_argument("--point"); s.add_argument("--searched")
    s.add_argument("--as-of"); s.add_argument("--note")
    s = sub.add_parser("unmark"); s.add_argument("id"); s.add_argument("party")
    s = sub.add_parser("set-due"); s.add_argument("id"); s.add_argument("due")
    s.add_argument("--due-basis", choices=BASIS); s.add_argument("--due-note")
    s = sub.add_parser("revise"); s.add_argument("id"); s.add_argument("--text"); s.add_argument("--theme")
    for o in ("--add-point", "--drop-point", "--add-party", "--drop-party"):
        s.add_argument(o, action="append", default=[])
    s = sub.add_parser("close"); s.add_argument("id"); s.add_argument("--reason", required=True)
    s = sub.add_parser("reopen"); s.add_argument("id")
    sub.add_parser("check")
    a = ap.parse_args()
    rs = L.read_jsonl(L.REQUIREMENTS)
    before = set(problems(copy.deepcopy(rs)))
    if a.cmd == "check":
        bad = problems(rs)
        for b in bad:
            print(b)
        print(f"REQUIREMENT PROBLEMS: {len(bad)} (requirements {len(rs)}, open {sum(isinstance(r, dict) and r.get('status') == 'open' for r in rs)})")
        sys.exit(1 if bad else 0)
    if a.cmd == "add":
        n = max([int(r["id"][1:]) for r in rs if isinstance(r, dict) and re.fullmatch(r"r\d+", str(r.get("id", "")))] or [0]) + 1
        parties = expand([x.strip() for v in a.applies_to for x in v.split(",") if x.strip()])
        r = {"id": f"r{n:03d}", "kind": a.kind, "text": a.text.strip(), "status": "open", "theme": a.theme,
             "set_by": a.set_by or (parties[0] if a.kind == "commitment" and len(parties) == 1 else None),
             "applies_to": parties, "point_ids": a.point, "due": a.due,
             "due_basis": a.due_basis or ("stated" if a.due else None), "due_note": a.due_note, "added": L.TODAY}
        same = [x["id"] for x in load() if x["text"].strip().lower() == r["text"].lower() and x["kind"] == r["kind"] and x["status"] == "open"]
        if same:
            sys.exit(f"this {a.kind} is already recorded as {same[0]}")
        rs.append(r)
    else:
        r = find([x for x in rs if isinstance(x, dict)], a.id)
        if shape(r):
            sys.exit(f"{a.id} cannot be read ({shape(r)}): correct the line in data/requirements.jsonl first")
        if r["status"] == "closed" and a.cmd in ("mark", "close", "revise"):
            sys.exit(f"{r['id']} is closed ({r.get('closed_reason', '')}); reopen it first: tools/tracker.py reopen {r['id']}")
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
                if r["due_basis"] == "computed" and not a.due_note:
                    sys.exit("a computed due date needs --due-note with the working for the new date")
                r["due_note"] = a.due_note
        elif a.cmd == "revise":
            if not (a.text or a.theme or a.add_point or a.drop_point or a.add_party or a.drop_party):
                sys.exit("nothing to revise: give --text, --theme, --add-point, --drop-point, --add-party or --drop-party")
            same = [x["id"] for x in load() if a.text and x["id"] != r["id"] and x["text"].strip().lower() == a.text.strip().lower()
                    and x["kind"] == r["kind"] and x["status"] == "open"]
            if same:
                sys.exit(f"this {r['kind']} is already recorded as {same[0]}")
            for p in a.drop_point:
                if p not in r["point_ids"]:
                    sys.exit(f"{r['id']} does not rest on {p}; it rests on {', '.join(r['point_ids'])}")
            if a.text and a.text.strip() != r["text"]:
                r.setdefault("was", []).append({"text": r["text"], "replaced": L.TODAY})
                r["text"] = a.text.strip()
            if a.theme:
                r["theme"] = a.theme
            r["point_ids"] = [p for p in r["point_ids"] if p not in a.drop_point] + [p for p in a.add_point if p not in r["point_ids"]]
            for p in [x.strip() for v in a.drop_party for x in v.split(",") if x.strip()]:
                if p not in r["applies_to"]:
                    sys.exit(f"{r['id']} does not apply to {p!r}; it applies to {', '.join(r['applies_to'])}")
                _unmark(r, p)               # what was marked for a party that leaves is kept in history
                r["applies_to"].remove(p)
            r["applies_to"] += [p for p in expand([x.strip() for v in a.add_party for x in v.split(",") if x.strip()])
                                if p not in r["applies_to"]]
            if not r["point_ids"] or not r["applies_to"]:
                sys.exit("not saved: a record keeps at least one key point and one party")
        elif a.cmd == "close":
            r.update(status="closed", closed=L.TODAY, closed_reason=a.reason.strip())
        else:
            r.update(status="open")
            for k in ("closed", "closed_reason"):
                r.pop(k, None)
    tidy = clean(r)                         # options left out are absent, not empty
    r.clear()
    r.update(tidy)
    bad = [b for b in problems(rs) if b.startswith(r["id"] + ":") and b not in before]     # only what this command brought in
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
