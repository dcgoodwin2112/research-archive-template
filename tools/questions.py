#!/usr/bin/env python3
"""Open questions: what the archive does not know yet, and what would settle it. Stored in data/questions.jsonl.
They steer the next research round and tell a reader where the evidence stops.

Usage: python3 -I tools/questions.py add --question "..." --would-settle "the evidence that would answer it"
                                         [--why "why it matters"] [--theme NAME] [--source ID ...]
       python3 -I tools/questions.py answer <id> --answer "..." [--fact f001 ...] [--point p004 ...]
       python3 -I tools/questions.py drop <id> --reason "..."
       python3 -I tools/questions.py reopen <id>
       python3 -I tools/questions.py check

Rules (the commands refuse, check reports):
- An open question says what would settle it. --source names records that are leads, not answers.
- An answered question has an answer resting on at least one fact or one checked key point; an answer with no
  such support is still an open question.
- A dropped question keeps its reason, so it is not asked again.
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

STATUS = ("open", "answered", "dropped")
ORDER = ("id", "question", "status", "theme", "why", "would_settle", "source_ids", "answer", "fact_ids", "point_ids",
         "added", "closed")


def save(qs):
    L.write_jsonl(L.QUESTIONS, [{k: q[k] for k in ORDER if k in q and q[k] not in (None, "", [])} for q in qs])


def problems(qs):
    themes = {t["name"] for t in L.config()["themes"]}
    recs = {r["id"] for r in L.read_jsonl(L.RECORDS)}
    facts = {f["id"] for f in L.read_jsonl(L.FACTS)}
    points = {p["id"]: p for p in L.read_jsonl(L.POINTS)}
    bad, seen = [], set()
    for q in qs:
        qid = q.get("id", "?")
        miss = [k for k in ("id", "question", "status", "added") if not q.get(k)]
        if miss:
            bad.append(f"{qid}: missing {', '.join(miss)}")
            continue
        if not re.fullmatch(r"q\d{3,}", qid) or qid in seen:
            bad.append(f"{qid}: id must be unique and look like q001")
        seen.add(qid)
        for k in q:
            if k not in ORDER:
                bad.append(f"{qid}: unknown key {k}")
        if q["status"] not in STATUS:
            bad.append(f"{qid}: status {q['status']!r}")
        if q.get("theme") and q["theme"] not in themes:
            bad.append(f"{qid}: unknown theme {q['theme']!r}")
        for s in q.get("source_ids", []):
            if s not in recs:
                bad.append(f"{qid}: unknown source {s}")
        for f in q.get("fact_ids", []):
            if f not in facts:
                bad.append(f"{qid}: unknown fact {f}")
        for p in q.get("point_ids", []):
            if p not in points:
                bad.append(f"{qid}: unknown point {p}")
        if q["status"] == "open" and not q.get("would_settle"):
            bad.append(f"{qid}: an open question needs would_settle")
        if q["status"] == "answered":
            checked = [p for p in q.get("point_ids", []) if points.get(p, {}).get("status") == "checked"]
            if not q.get("answer") or not (q.get("fact_ids") or checked):
                bad.append(f"{qid}: an answered question needs an answer resting on a fact or a checked point")
        if q["status"] == "dropped" and not q.get("answer"):
            bad.append(f"{qid}: a dropped question needs its reason (in answer)")
    return bad


def find(qs, qid):
    q = next((x for x in qs if x["id"] == qid), None)
    if not q:
        sys.exit(f"no question {qid!r}")
    return q


def main():
    L.lock("questions")                                 # the whole file is rewritten: one writer at a time
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add")
    s.add_argument("--question", required=True); s.add_argument("--would-settle", required=True)
    s.add_argument("--why"); s.add_argument("--theme"); s.add_argument("--source", action="append", default=[])
    s = sub.add_parser("answer"); s.add_argument("id"); s.add_argument("--answer", required=True)
    s.add_argument("--fact", action="append", default=[]); s.add_argument("--point", action="append", default=[])
    s = sub.add_parser("drop"); s.add_argument("id"); s.add_argument("--reason", required=True)
    s = sub.add_parser("reopen"); s.add_argument("id")
    sub.add_parser("check")
    a = ap.parse_args()
    qs = L.read_jsonl(L.QUESTIONS)
    if a.cmd == "check":
        bad = problems(qs)
        for b in bad:
            print(b)
        print(f"QUESTION PROBLEMS: {len(bad)} (questions {len(qs)}, open {sum(q.get('status') == 'open' for q in qs)})")
        sys.exit(1 if bad else 0)
    if a.cmd == "add":
        n = max([int(q["id"][1:]) for q in qs if re.fullmatch(r"q\d+", q.get("id", ""))] or [0]) + 1
        q = {"id": f"q{n:03d}", "question": a.question.strip(), "status": "open", "theme": a.theme, "why": a.why,
             "would_settle": a.would_settle.strip(), "source_ids": a.source, "added": L.TODAY}
        if any(x["question"].strip().lower() == q["question"].lower() for x in qs):
            sys.exit("this question is already recorded")
        qs.append(q)
    else:
        q = find(qs, a.id)
        if a.cmd == "answer":
            q.update(status="answered", answer=a.answer.strip(), fact_ids=a.fact, point_ids=a.point, closed=L.TODAY)
        elif a.cmd == "drop":
            q.update(status="dropped", answer=a.reason.strip(), closed=L.TODAY)
        else:
            q.update(status="open")
            for k in ("answer", "fact_ids", "point_ids", "closed"):
                q.pop(k, None)
    bad = [b for b in problems(qs) if b.startswith(q["id"] + ":")]
    if bad:
        sys.exit("not saved: " + "; ".join(bad))
    save(qs)
    print(json.dumps({k: q[k] for k in ORDER if k in q and q[k] not in (None, "", [])}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
