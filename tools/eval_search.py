#!/usr/bin/env python3
"""Measure search against known-answer questions, so a change to text extraction or indexing can be judged.

Usage: python3 -I tools/eval_search.py [--k 3] [--quiet]
Reads queries/eval.jsonl, one JSON object per line:
  {"q": "words a reader would type", "expect": ["source-id", "p004", "f002"], "kind": "source-copy"}
- expect: ids of which at least one should be returned (a source id, or a point or fact id). An empty list means
  the search should return nothing (for example words that occur only in a page's navigation menu).
- kind: optional, passed to `tools/q search --kind`.
Prints each miss, then "SEARCH EVAL: top1 a/n | topK b/n | questions n". Exit code is always 0: this is a
measurement, not a pass/fail check. Add a question whenever a search you expected to work does not.
"""
import json, os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L


def main():
    k = int(sys.argv[sys.argv.index("--k") + 1]) if "--k" in sys.argv else 3
    quiet = "--quiet" in sys.argv
    qs = L.read_jsonl(L.P("queries", "eval.jsonl"))
    top1 = topk = 0
    for e in qs:
        cmd = [sys.executable, os.path.join(L.TOOLS, "q"), "search", e["q"], "--limit", str(k), "--json"]
        if e.get("kind"):
            cmd += ["--kind", e["kind"]]
        p = subprocess.run(cmd, capture_output=True, text=True)
        try:
            hits = json.JSONDecoder().raw_decode(p.stdout[p.stdout.index("{"):])[0]["hits"]
        except ValueError:
            hits = []
        got = [{h.get("source_id"), h.get("heading"), h.get("path")} - {None} for h in hits]
        want = set(e["expect"])
        if not want:                         # nothing should match
            ok1 = okk = not hits
        else:
            ok1, okk = bool(got[:1] and got[0] & want), any(g & want for g in got)
        top1, topk = top1 + ok1, topk + okk
        if not okk and not quiet:
            first = [h.get("heading") if h.get("kind") in ("fact", "point", "question") else h.get("source_id") or h.get("path") for h in hits]
            print(f"MISS: {e['q']!r} expected {sorted(want) or 'no hits'}; got {first or 'nothing'}")
    print(f"SEARCH EVAL: top1 {top1}/{len(qs)} | top{k} {topk}/{len(qs)} | questions {len(qs)}")


if __name__ == "__main__":
    main()
