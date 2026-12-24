#!/usr/bin/env python3
"""Check that the numbers and quotations in reports and topic pages come from the archive's facts.

Usage: python3 -I tools/check_reports.py [FILE...]
With no FILE: reports/*.md (except the generated facts sheet) and topics/*.md, minus archive.json "lint_skip" globs.
Prints one line per problem and "REPORT PROBLEMS: n (...)"; exits 1 when there are problems.

What is checked, paragraph by paragraph:
- Numbers: every figure with two or more digits, any percentage and any decimal (so 42, 2010, 5.7 and 3% are
  checked; a lone digit such as 4 is not). Commas and a trailing % or ordinal ending are ignored when comparing;
  a date written 2026-11-30 is compared whole; the parts of 111-274 are compared separately.
- Quotations: text in double quotation marks that is at least four words and 15 characters long. Shorter quoted words are treated
  as titles or terms. Marks are paired in order within a paragraph, across line breaks; a paragraph with an odd
  number of straight marks (an inch sign, say) is misread, so write such a sign another way. Inner marks may differ
  from the fact's ('x' for "x"), and a mark before the first word (a bullet, a status sign) is ignored.
Where it must be found:
- If the paragraph cites ids ([f003], [p012], ...), in the text of those items: a fact's statement, caveat and
  date, plus the quotations of the points it was promoted from; a point's statement and quotation; a question's
  text; a conflict's text and the points it links.
- If it cites nothing (reports only; topic pages must cite), in any fact.
Not checked: headings, code, link addresses, ids, document numbers written with letters (M-11-15), a number that
names a document or provision (after EO, Executive Order, Section, Sec., §, H.R., S., RIN, Bulletin, Public Law,
issue or #, and in forms such as NSF 26-512), a version number after an acronym (OZG 2.0, TLS 1.3), and any
paragraph that contains <!-- nolint --> (for example a dated note about the report itself).

The check is mechanical. It catches a figure or quotation that is in no fact, or not in the fact cited for it.
It does not catch a correct number used for the wrong thing; that is what review is for.
"""
import fnmatch, glob, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L
import tracker as TR
import points as PT

CITE = re.compile(r"\[((?:[fpqcr]\d{3,})(?:\s*,\s*[fpqcr]\d{3,})*)\](?!\()")
NUM = re.compile(r"(?<![\w.,/])(\d[\d,]*(?:\.\d+)?)(%|st|nd|rd|th)?(?![\w/]|[.,]\d)")
ISO = re.compile(r"(?<![\w-])\d{4}-\d\d-\d\d(?![\w-])")     # a date written 2026-11-30 is one figure, not three
QUOTE = re.compile(r'"([^"]*)"|“([^”]*)”')      # every pair in the paragraph, short ones too, so the marks stay paired
DOCNUM = re.compile(r"\b[A-Za-z]+(?:\.[A-Za-z]+)*\.?-\d[\w-]*|\b\d+[A-Za-z]\w*"      # M-11-15, 260a
                    r"|\b[A-Z][A-Za-z]*[A-Z]\w*[ \u00a0]\d+\.\d+\b")                   # a version in a name: OZG 2.0, TLS 1.3
# a number that names a document or a provision: EO 14409, Section 280, § 3501, H.R. 9643, S. 5051, RIN 0955-AA10,
# Bulletin 2026-54, Public Law 111-274, issue #4585, NSF 26-512
REF = re.compile(r"(?:§+\s*|\b(?:EO|E\.O\.|Executive Order|Section|Sec\.|H\.\s?R\.|(?<!U\.)S\.|RIN|Bulletin|Public Law|Public Act|Pub\. ?L\.|[Ii]ssue)\s+(?:No\.\s*)?#?)\d[\w.-]*"
                 r"|(?<![\w&])#\d+\b|\b[A-Z]{2,}\s\d+(?:-\d+)+\b")


def clean(text, docnum=True):
    """Paragraph text with everything that is not prose removed. Document numbers go too, except when the text
    is wanted for its quotations, which must be compared as written ("from 152K pages")."""
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"`([^`\n]*)`", " " if docnum else r"\1", text)   # inline code: not prose, but part of a quotation
    text = re.sub(r"\]\((<[^>]*>|[^)\s]*)\)", "]", text)      # link addresses
    text = re.sub(r"<https?://[^>]*>|https?://\S+", " ", text)
    text = CITE.sub(" ", text)
    return DOCNUM.sub(" ", REF.sub(" ", text)) if docnum else text


def numbers(text):
    out = set(ISO.findall(text))
    for m in NUM.finditer(ISO.sub(" ", text)):
        n = m.group(1).replace(",", "").rstrip(".")
        if m.group(2) == "%" or "." in n or len(n) >= 2:
            out.add(n)
    return out


def quotes(text):
    return [q for m in QUOTE.finditer(text) for q in [m.group(1) or m.group(2) or ""] if len(q) >= 15 and len(q.split()) >= 4]


def qnorm(s):
    """Text as compared for quotations: quotation marks of every kind and code marks are dropped (a quotation inside a
    quotation changes its marks), and so is anything but letters and digits at either end (a list or status mark)."""
    return re.sub(r"^\W+|\W+$", "", re.sub(r"[\"'`\u2018\u2019\u201c\u201d]", "", PT.norm(s).lower()))


def paragraphs(text):
    """Yield (first line number, text) for each block of prose; fenced code and headings are skipped."""
    buf, start, fence = [], 0, False
    for n, line in enumerate(text.split("\n"), 1):
        if line.strip().startswith("```"):
            fence = not fence
            line = ""
        if fence or not line.strip() or line.lstrip().startswith("#"):
            if buf:
                yield start, "\n".join(buf)
            buf = []
            continue
        if not buf:
            start = n
        buf.append(re.sub(r"^\s*(\d+[.)]|[-*+])\s+", "", line))     # list markers are not figures
    if buf:
        yield start, "\n".join(buf)


def corpora():
    """({id: text}, text of all facts): what a citation, or the facts sheet as a whole, can support."""
    points = {p["id"]: p for p in L.read_jsonl(L.POINTS)}
    by = {}
    for f in L.read_jsonl(L.FACTS):
        promoted = " ".join(points[p]["quote"] for p in f.get("point_ids", []) if p in points)
        by[f["id"]] = " ".join([f["fact"], f.get("caveat", ""), f.get("as_of", ""), f.get("recheck_by") or "", promoted])
    facts_text = " ".join(by.values())
    for p in points.values():
        if p.get("status") != "rejected":
            by[p["id"]] = p["point"] + " " + p["quote"]
    for q in L.read_jsonl(L.QUESTIONS):
        by[q["id"]] = " ".join([q["question"], q.get("why", ""), q.get("would_settle", ""), q.get("answer", "")])
    for c in L.read_jsonl(L.CONFLICTS):                     # citing a conflict covers the points it links
        by[c["id"]] = " ".join([c["about"], c.get("resolution", "")] + [by.get(p, "") for p in c.get("point_ids", [])])
    for r in TR.load():                  # citing a requirement covers the points behind it and its marks
        marks = [f"{m['party']} {m['state']} {m.get('as_of', '')} {m.get('searched', '')} {m.get('note', '')} "
                 + by.get(m.get("point_id"), "") for m in r.get("marks", [])]
        by[r["id"]] = " ".join([r["text"], r.get("due", ""), r.get("due_note", ""), " ".join(r["applies_to"])]
                               + [by.get(p, "") for p in r["point_ids"]] + marks)
    return by, facts_text


def check(path, by, facts_text):
    rel = os.path.relpath(path, L.ROOT)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    bad, n_num, n_quote = [], 0, 0
    all_nums, all_text = numbers(clean(facts_text)), qnorm(facts_text)
    for line, para in paragraphs(text):
        if "<!-- nolint -->" in para:
            continue
        ids = [i.strip() for m in CITE.finditer(para) for i in m.group(1).split(",")]
        prose = clean(para)
        if ids:
            scope = " ".join(by.get(i, "") for i in ids)
            nums, hay, where = numbers(clean(scope)), qnorm(scope), "in " + ", ".join(dict.fromkeys(ids))
        else:
            nums, hay, where = all_nums, all_text, "in any fact"
        for n in sorted(numbers(prose)):
            n_num += 1
            if n not in nums:
                hint = " (a fact has this figure: cite it if it is the same thing)" if ids and n in all_nums else ""
                bad.append(f"{rel}:{line}: number {n} is not {where}{hint}")
        for q in quotes(clean(para, docnum=False)):
            n_quote += 1
            if qnorm(q) not in hay:
                hint = " (it is in another fact: cite that one)" if ids and qnorm(q) in all_text else ""
                bad.append(f"{rel}:{line}: quotation \"{q[:60]}\" is not {where}{hint}")
    return bad, n_num, n_quote


def superseded(path):
    """Warnings: a paragraph that cites a fact a newer one has overtaken, without citing the newer one."""
    newer = {f["id"]: f["superseded_by"] for f in L.read_jsonl(L.FACTS) if f.get("superseded_by")}
    rel, out = os.path.relpath(path, L.ROOT), []
    with open(path, encoding="utf-8") as f:
        for line, para in paragraphs(f.read()):
            ids = [i.strip() for m in CITE.finditer(para) for i in m.group(1).split(",")]
            out += [f"warning: {rel}:{line}: {i} is superseded by {newer[i]}; give the newer state, or cite both"
                    for i in dict.fromkeys(ids) if i in newer and newer[i] not in ids]
    return out


def main():
    files = sys.argv[1:]
    if not files:
        skip = L.config().get("lint_skip", [])
        files = [p for p in sorted(glob.glob(L.P("reports", "*.md")) + glob.glob(L.P("topics", "*.md")))
                 if os.path.abspath(p) != os.path.abspath(L.SHEET) and os.path.basename(p) != "README.md"
                 and not any(fnmatch.fnmatch(os.path.relpath(p, L.ROOT), g) for g in skip)]
    by, facts_text = corpora()
    bad, nums, qs = [], 0, 0
    for p in files:
        b, n, q = check(p, by, facts_text)
        bad, nums, qs = bad + b, nums + n, qs + q
    reports = files if sys.argv[1:] else [p for p in sorted(glob.glob(L.P("reports", "*.md")))     # the ones lint_skip leaves out too
                                          if os.path.abspath(p) != os.path.abspath(L.SHEET) and os.path.basename(p) != "README.md"]
    warn = [w for p in reports if not os.path.relpath(p, L.ROOT).startswith("topics" + os.sep) for w in superseded(p)]   # topics.py covers topic pages
    for b in bad + warn:
        print(b)
    print(f"REPORT WARNINGS: {len(warn)}")
    print("checked: " + (", ".join(os.path.relpath(p, L.ROOT) for p in files) or "no files"))
    print(f"REPORT PROBLEMS: {len(bad)} (files {len(files)}, numbers checked {nums}, quotations checked {qs})")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
