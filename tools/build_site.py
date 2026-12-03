#!/usr/bin/env python3
"""Build a static website of the archive in dist/site/ (git-ignored): plain HTML, one embedded stylesheet,
no JavaScript, no external files. Open dist/site/index.html, or publish the folder with any static host.

Usage: python3 -I tools/build_site.py [--out DIR]

Pages: the index and its theme, open-question, requirement and timeline pages; reports (with the facts sheet); topic pages;
notes; GOAL.md; plus generated pages: facts.html and points.html (one anchor per fact and key point) and one
page per source (its record, key points with quotations, and the facts and topic pages that use it).
Citations such as [f003] or [p012, q001] become links, and a source id in code style links to its page.

What is left out, so the folder is safe to publish: the saved copies under sources/. A source page links to the
original address and shows only the record and the short quotations held in key points. Links into sources/ are
shown as plain text. To leave out more, list globs in archive.json "site_skip" (for example ["notes/*"] when the
notes are working papers); links to a skipped page are shown as plain text. Markdown is converted by the small converter below (headings, paragraphs, lists, tables,
code, links, bold, emphasis, block quotes); raw HTML in a Markdown file is shown as text, not run.
"""
import fnmatch, glob, html, os, re, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

CITE = re.compile(r"\[((?:[fpqcr]\d{3,})(?:\s*,\s*[fpqcr]\d{3,})*)\](?!\()")
CSS = """
:root{--bg:#fff;--fg:#1b1b1b;--muted:#5c5c5c;--line:#d9d9d9;--link:#0b4f9c;--soft:#f3f4f6}
@media (prefers-color-scheme:dark){:root{--bg:#15171a;--fg:#e6e6e6;--muted:#a3a3a3;--line:#3a3d42;--link:#8ab8f0;--soft:#1f2226}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
header,main,footer{max-width:60rem;margin:0 auto;padding:0 1rem}header{padding-top:1rem;border-bottom:1px solid var(--line)}
header .name{font-weight:700;font-size:1.1rem}nav a{display:inline-block;margin:.4rem 1rem .6rem 0}
main{padding-top:1rem;padding-bottom:3rem}main>p,main>ul,main>ol,main>blockquote,main>h1,main>h2,main>h3{max-width:44rem}
a{color:var(--link)}h1{font-size:1.8rem;line-height:1.25}h2{font-size:1.3rem;margin-top:2rem}h3{font-size:1.1rem}
.table{overflow-x:auto}table{border-collapse:collapse;font-size:.92rem;margin:1rem 0}th,td{border:1px solid var(--line);padding:.4rem .6rem;text-align:left;vertical-align:top}
th{background:var(--soft)}code,pre{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.9em;background:var(--soft)}
code{padding:.1em .3em;border-radius:3px}pre{padding:.8rem;overflow-x:auto}pre code{padding:0}
blockquote{margin:1rem 0;padding:.1rem 1rem;border-left:4px solid var(--line);color:var(--muted)}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.3rem 1rem;max-width:44rem}dt{color:var(--muted)}dd{margin:0}
.item{border-top:1px solid var(--line);padding:.6rem 0;max-width:44rem}.tag{font-size:.8rem;color:var(--muted);border:1px solid var(--line);border-radius:3px;padding:0 .3rem}
footer{border-top:1px solid var(--line);color:var(--muted);font-size:.85rem;padding-top:1rem;padding-bottom:2rem}
"""


class Site:
    """What the converter needs to turn ids and relative links into site links."""

    def __init__(self):
        self.sources = {r["id"] for r in L.read_jsonl(L.RECORDS)}
        self.skip = L.config().get("site_skip", [])   # globs of Markdown files the site leaves out, e.g. "notes/*"

    def skipped(self, rel):
        return any(fnmatch.fnmatch(rel, g) for g in self.skip)

    def cite(self, i, up):
        page = {"f": "facts.html#" + i, "p": "points.html#" + i, "r": "index/requirements.html"}.get(i[0], "index/open.html")
        return f'<a href="{up}{page}">{i}</a>'

    def link(self, target, src_dir, up):
        """Site href for a Markdown link target, or None when it must not be a link."""
        t = target.strip("<>")
        if re.match(r"^(https?:|mailto:)", t, re.I):
            return t
        if re.match(r"^[a-z][a-z0-9+.-]*:", t, re.I):
            return None                                   # javascript:, data:, file: and the like
        if t.startswith("#"):
            return t
        path, _, frag = t.partition("#")
        rel = os.path.normpath(os.path.join(src_dir, path)).replace(os.sep, "/")
        if rel.startswith(("sources/", "..")) or rel == "sources":
            return None                                   # saved copies are not published
        if self.skipped(rel):
            return None                                   # left out by archive.json "site_skip"
        if rel == "INDEX.md":
            rel = "index.html"
        elif rel == "GOAL.md" and os.path.isfile(L.P("GOAL.md")):
            rel = "goal.html"
        elif rel.endswith(".md") and rel.startswith(("index/", "reports/", "topics/", "notes/")):
            rel = rel[:-3] + ".html"
        else:
            return None                                   # a file the site does not publish (tool guides, data)
        return up + rel + ("#" + frag if frag else "")


def inline(s, site, src_dir, up, keep=None):
    """Inline Markdown to HTML. Everything is escaped first; only the constructs below produce tags.
    keep is passed by the call that converts a link's text, so both levels share one list of held-back HTML."""
    outer = keep is None
    keep = [] if outer else keep
    s = s.replace("\x00", "") if outer else s

    def stash(h):
        keep.append(h)
        return f"\x00{len(keep) - 1}\x00"

    def code(m):
        t = m.group(1)
        if t in site.sources:
            return stash(f'<a href="{up}sources/{t}.html"><code>{html.escape(t)}</code></a>')
        return stash(f"<code>{html.escape(t)}</code>")

    def link(m):
        href = site.link(m.group(2), src_dir, up)
        text = inline(m.group(1), site, src_dir, up, keep)
        return stash(f'<a href="{html.escape(href, quote=True)}">{text}</a>' if href else text)

    s = re.sub(r"`([^`\n]+)`", code, s)
    s = re.sub(r"\[([^\]\n]+)\]\((<[^>\n]*>|[^)\s]+)\)", link, s)
    s = re.sub(r"<(https?://[^>\s]+)>", lambda m: stash(f'<a href="{html.escape(m.group(1), quote=True)}">{html.escape(m.group(1))}</a>'), s)
    s = CITE.sub(lambda m: stash("[" + ", ".join(site.cite(i.strip(), up) for i in m.group(1).split(",")) + "]"), s)
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", s)
    if not outer:
        return s
    while "\x00" in s:                      # held-back HTML can itself hold a marker (code inside a link's text)
        s = re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], s)
    return s


def cells(line):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def md_html(text, site, src_dir="", up=""):
    """A Markdown subset to HTML. Returns (html, title)."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    lines, out, title, i = text.split("\n"), [], None, 0
    il = lambda s: inline(s, site, src_dir, up)
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
        elif s.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                j += 1
            out.append("<pre><code>" + html.escape("\n".join(lines[i + 1:j])) + "</code></pre>")
            i = j + 1
        elif re.match(r"^#{1,6}\s", s):
            n = len(s) - len(s.lstrip("#"))
            body = s[n:].strip()
            title = title or re.sub(r"[`*]", "", body)
            out.append(f"<h{n}>{il(body)}</h{n}>")
            i += 1
        elif s.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|?$", lines[i + 1].strip()):
            head, rows, i = cells(s), [], i + 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(cells(lines[i]))
                i += 1
            out.append('<div class="table"><table><thead><tr>' + "".join(f"<th>{il(c)}</th>" for c in head) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{il(c)}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")
        elif re.match(r"^([-*+]|\d+[.)])\s+", s):
            ordered = s[0].isdigit()
            items = []
            while i < len(lines) and lines[i].strip() and (re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[i]) or lines[i].startswith(" ")):
                m = re.match(r"^\s*([-*+]|\d+[.)])\s+(.*)", lines[i])
                if m:
                    items.append(m.group(2))
                elif items:
                    items[-1] += " " + lines[i].strip()
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{il(x)}</li>" for x in items) + f"</{tag}>")
        elif s.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f"<blockquote><p>{il(' '.join(buf))}</p></blockquote>")
        elif re.match(r"^(-{3,}|\*{3,})$", s):
            out.append("<hr>")
            i += 1
        else:
            buf = []
            while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,6}\s|```|\||>|([-*+]|\d+[.)])\s)", lines[i].strip()):
                buf.append(lines[i].strip())
                i += 1
            if not buf:                                   # a line that only looked like a block start
                buf, i = [s], i + 1
            out.append(f"<p>{il(' '.join(buf))}</p>")
    return "\n".join(out), title


def page(body, title, name, up):
    nav = [("index.html", "Home"), ("facts.html", "Facts"), ("points.html", "Key points"), ("index/open.html", "Open questions"),
           ("index/requirements.html", "Requirements"), ("index/timeline.html", "Timeline")] + ([("goal.html", "Goal")] if os.path.isfile(L.P("GOAL.md")) else [])
    e = html.escape
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{e(title or name)} | {e(name)}</title><style>{CSS}</style></head><body>"
            f'<header><div class="name">{e(name)}</div><nav>' + "".join(f'<a href="{up}{h}">{t}</a>' for h, t in nav)
            + f"</nav></header>\n<main>\n{body}\n</main>\n<footer>Built from the archive's records by tools/build_site.py. "
            "Saved copies of sources are held locally and are not part of this site.</footer></body></html>\n")


def build(out_dir):
    cfg, site = L.config(), Site()
    name = cfg["name"]
    recs = {r["id"]: r for r in L.read_jsonl(L.RECORDS)}
    facts, points = L.read_jsonl(L.FACTS), [p for p in L.read_jsonl(L.POINTS) if p.get("status") != "rejected"]
    e = html.escape
    il = lambda s, up="": inline(s, site, "", up)
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    written = []

    def write(rel, body, title):
        up = "../" * rel.count("/")
        full = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(page(body, title, name, up))
        written.append(rel)

    # ---- Markdown pages
    md = [(L.P("INDEX.md"), "index.html"), (L.P("GOAL.md"), "goal.html")]
    for top in ("index", "reports", "topics", "notes"):
        md += [(p, os.path.relpath(p, L.ROOT)[:-3] + ".html") for p in sorted(glob.glob(L.P(top, "**", "*.md"), recursive=True))
               if not site.skipped(os.path.relpath(p, L.ROOT).replace(os.sep, "/"))]
    topic_cites = {}
    for src, rel in md:
        if not os.path.isfile(src):
            continue
        with open(src, encoding="utf-8") as f:
            text = f.read()
        src_rel = os.path.relpath(src, L.ROOT).replace(os.sep, "/")
        real_dir = os.path.dirname(os.path.relpath(os.path.realpath(src), os.path.realpath(L.ROOT))).replace(os.sep, "/")   # links are relative to where the file really is
        if src_rel.startswith("topics/"):
            for m in CITE.finditer(re.sub(r"<!--.*?-->", "", text, flags=re.S)):
                for i in m.group(1).split(","):
                    topic_cites.setdefault(i.strip(), set()).add(rel)
        body, title = md_html(text, site, real_dir, "../" * rel.count("/"))
        write(rel, body, title)
    titles = {}
    for src, rel in md:
        if rel.startswith("topics/") and os.path.isfile(src):
            with open(src, encoding="utf-8") as f:
                m = re.search(r"^#\s+(.*)", f.read(), re.M)
            titles[rel] = m.group(1) if m else rel

    # ---- facts and key points, one anchor each
    src_link = lambda s, up: f'<a href="{up}sources/{s}.html">{e(recs[s]["title"])}</a>' if s in recs else e(s)
    body = ["<h1>Facts</h1>", "<p>Checked against a saved copy by a reader who did not write the claim. Quote with the caveat.</p>"]
    for f in facts:
        body.append(f'<div class="item" id="{f["id"]}"><p><span class="tag">{f["id"]}</span> {il(f["fact"])}</p><dl>'
                    f'<dt>As of</dt><dd>{il(f["as_of"])}</dd>' + (f'<dt>Caveat</dt><dd>{il(f["caveat"])}</dd>' if f.get("caveat") else "")
                    + "<dt>Sources</dt><dd>" + "; ".join(src_link(s, "") for s in f["source_ids"]) + "</dd>"
                    + ("<dt>Key points</dt><dd>" + ", ".join(site.cite(p, "") for p in f["point_ids"]) + "</dd>" if f.get("point_ids") else "")
                    + (f'<dt>Recheck by</dt><dd>{e(f["recheck_by"])}</dd>' if f.get("recheck_by") else "")
                    + f'<dt>Check</dt><dd>{il(f["check"])}</dd></dl></div>')
    write("facts.html", "\n".join(body), "Facts")

    def point_html(p, up, with_source=True):
        flags = p["status"] + (", stale" if p.get("gone_from") and not p.get("historical") else "") + (", historical" if p.get("historical") else "")
        return (f'<div class="item" id="{p["id"]}"><p><span class="tag">{p["id"]}</span> <span class="tag">{e(flags)}</span> {il(p["point"], up)}</p>'
                + (f'<blockquote><p>Computed from {e(L.data_names(p))}: {e(p["quote"])}</p>'
                   + (f'<p><code>{e(p["compute"]["sql"])}</code></p>' if p["status"] == "checked" else "") + "</blockquote><p>"
                   if p.get("compute") else f'<blockquote><p>{e(p["quote"])}</p></blockquote><p>')
                + (f'{src_link(p["source_id"], up)}' if with_source else "")
                + (f' ({e(p["where"])})' if p.get("where") else "") + (f' · {e(p["date"])}' if p.get("date") else "") + "</p></div>")

    body = ["<h1>Key points</h1>", "<p>One statement per point, each with the exact words from the saved copy or, for a figure worked out from a data file, the result of its query. "
            "Points marked extracted have not been independently checked.</p>"] + [point_html(p, "") for p in points]
    write("points.html", "\n".join(body), "Key points")

    # ---- one page per source
    for sid, r in recs.items():
        up = "../"
        mine = [p for p in points if p["source_id"] == sid]
        used = [f for f in facts if sid in f["source_ids"]]
        pages = sorted({t for i in [p["id"] for p in mine] + [f["id"] for f in used] for t in topic_cites.get(i, ())})
        url = r["url"] if re.match(r"^https?://", r["url"]) else ""
        body = [f"<h1>{e(r['title'])}</h1>", "<dl>",
                f'<dt>Address</dt><dd><a href="{e(url, quote=True)}">{e(url)}</a></dd>' if url else "",
                f"<dt>Publisher</dt><dd>{e(r['publisher'])}</dd><dt>Date</dt><dd>{e(r['date'])}</dd>",
                f"<dt>Type</dt><dd>{e(r['type'])}</dd><dt>Verification</dt><dd>{e(r['verification'])}</dd>",
                f"<dt>Themes</dt><dd>{e('; '.join(r['themes']))}</dd>",
                "<dt>Saved copy</dt><dd>" + ("Own dataset, held in the archive." if L.is_own(r) else "Held in the archive; not published here."
                                             if r.get("local") else "None: " + e(r.get("link_only_reason", ""))) + "</dd>",
                f'<dt>Id</dt><dd><code>{e(sid)}</code></dd></dl>',
                f"<h2>Summary</h2><p>{il(r['summary'], up)}</p><h2>Credibility</h2><p>{il(r['credibility_note'], up)}</p>"]
        if mine:
            body += ["<h2>Key points</h2>"] + [point_html(p, up, with_source=False) for p in mine]
        if used:
            body += ["<h2>Facts that rest on this source</h2><ul>"] + [f"<li>{site.cite(f['id'], up)}: {il(f['fact'], up)}</li>" for f in used] + ["</ul>"]
        if pages:
            body += ["<h2>Topic pages that use it</h2><ul>"] + [f'<li><a href="{up}{t}">{e(titles.get(t, t))}</a></li>' for t in pages] + ["</ul>"]
        write(f"sources/{sid}.html", "\n".join(x for x in body if x), r["title"])
    return written


def main():
    out_dir = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else L.P("dist", "site")
    written = build(out_dir)
    print(f"site written: {len(written)} pages in {os.path.relpath(out_dir, L.ROOT)}; open {os.path.relpath(os.path.join(out_dir, 'index.html'), L.ROOT)}")


if __name__ == "__main__":
    main()
