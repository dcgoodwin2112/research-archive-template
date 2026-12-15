"""Plain text from saved copies, cached by file hash in data/cache/text/. Imported by tools/build_db.py.

HTML: standard-library parser. Scripts and styles are dropped; so is page furniture (nav, aside, buttons, header and
footer outside the main content, and ARIA navigation/banner/contentinfo/search regions). When the page
has a <main> (or role=main) with real content, only that is kept; without one, or when it holds little of the
text marked <article>, the <article> elements are kept alone if they hold most of the page (they also mark
comments and author cards), and otherwise everything but the furniture. As a check on these rules, when the
chosen text leaves out 3,000 or more characters of long paragraphs found elsewhere on the page, and more than
half its own length, the next wider version is used instead. A note, warning, example or
methodology box inside the content is kept, whether an <aside> or a section with role=complementary. An alert or
notice box outside the main content (role=alert or status, or a class such as usa-alert or notice: "This document
has been archived") is put before it when it holds 40 or more characters the text lacks. Headings become Markdown heading lines, so text
can be split and cited by section. If the result is nearly empty the furniture is kept after all. Two sections may
follow the text (page_data): "Page metadata", the dates in <meta> tags and JSON-LD and the JSON-LD author and publisher;
and, on a page with little text of its own, "Page data", the text values held in its inline scripts.
XML: read like HTML, with CDATA sections opened; in an RSS or Atom feed each item becomes a section under its title.
PDF: `pdftotext` (Poppler) when installed, else tools/pdf_text.swift (macOS PDFKit); each page starts with a
"# Page N" line (N counts pages of the file, not the number printed on the page). A short line that opens or closes
most pages (a running header, a page number) is dropped, and so are the line numbers printed down the margin of a
bill or draft (ten or more numbers rising by one down the page, on three or more pages and at least three pages
in ten, or on two pages of a short bill whose count starts again on each; a single table of ranks or page of
footnotes is left as it is), and the typesetter's margin lines in US Government Publishing Office PDFs. Words hyphenated across a line
stay as printed ("authen-" / "tication"); quote matching ignores that hyphen and break. With neither tool, PDFs get no text and are listed by `tools/q stats`.
Text, Markdown, reStructuredText, CSV, patch and configuration files (TOML, YAML, INI): as is. JSON: re-indented, one value per line. Files are parsed as data only; nothing in them is run.
Raise VERSION when extraction changes: cached text from an older version is ignored.
"""
import html as html_lib
import json
import os, re, shutil, subprocess, sys, tempfile, time
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

VERSION = 23
CACHE = L.P("data", "cache", "text")
TEXT_EXT = {".html": "html", ".htm": "html", ".xml": "html", ".pdf": "pdf", ".txt": "text", ".md": "text", ".rst": "text",
            ".json": "text", ".csv": "text", ".patch": "text", ".diff": "text",
            ".toml": "text", ".yaml": "text", ".yml": "text", ".ini": "text", ".tsv": "text", ".log": "text"}
MAX_CHARS = 4_000_000   # per file; longer text is cut and counted in meta
_HARD = {"script", "style", "noscript", "template", "svg", "iframe"}          # never text
_CHROME = {"nav", "aside", "button", "select"}                               # page furniture anywhere
_OUTER = {"header", "footer"}                                                # furniture unless inside the main content
_ROLES = {"navigation", "banner", "contentinfo", "search", "complementary"}
_MAIN = {"main", "article"}
_BLOCK = {"p", "div", "br", "li", "tr", "section", "article", "table", "ul", "ol", "blockquote", "pre", "header",
          "footer", "nav", "main", "aside", "dt", "dd"}
_CELL = {"td", "th"}                                                         # a table row stays on one line
# whole class or id names that mark furniture on sites that build it from plain <div>s
_FURNITURE = re.compile(r"usa-banner|usa-skipnav|skipnav|skip-link|skip-to-content|breadcrumbs?|cookie-(banner|consent|notice)|"
                        r"site-(header|footer)|sidebar|headerlink|noprint|navbox|share(-(buttons?|links?|bar|tools))?|social-share|(page-)?feedback|mw-(portlet|editsection|jump-link)|"
                        r"vector-(dropdown|menu|toc|header-container|column-end)", re.I)
_NOTE = re.compile(r"note|notice|warning|caution|tip|important|callout|admonition|key-point|special|info", re.I)   # an <aside> that is part of the text
_ALERT = re.compile(r"(usa-|site-|page-)?(alert|notice|announcement)s?(--[\w-]+)?", re.I)   # a status or notice box above the content
_NOTE_PART = {"note", "notes", "warning", "caution", "tip", "callout", "admonition", "example", "examples", "methodology", "methods", "definition"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}   # never closed
_META_DATES = {"article:published_time", "article:modified_time", "og:updated_time", "date", "dc.date", "dc.date.created",
               "dc.date.modified", "dcterms.date", "dcterms.created", "dcterms.modified", "dcterms.issued",
               "citation_publication_date", "citation_online_date", "datepublished", "datemodified"}
_LD_DATES = {"datePublished", "dateModified", "dateCreated", "uploadDate"}
_LD_NAMES = {"author", "publisher", "creator"}
_SCRIPT_TYPES = {"", "text/javascript", "application/javascript", "module", "application/json"}
_JS_TOKEN = re.compile(r'"(?:[^"\\\n]|\\.)*"|new Date\((\d{12,13})\)')
_JS_KEY = re.compile(r'(?:(?<![\w$.])([A-Za-z_$][\w$]{0,7})\.([A-Za-z_$][\w$]{0,39})\s*=|(?<![\w$])([A-Za-z_$][\w$]{0,39})\s*:|"([^"\\\n]{1,40})"\s*:)\s*(\[?)\s*$')
_JS_JUNK = re.compile(r"https?:|^[/.#]|\.(js|css|png|jpe?g|svg|gif|webp|woff2?|json|ico)$|^[a-z0-9_.:/-]+$|^[A-Fa-f0-9-]{16,}$|[{}<>;=\\]|^\W*$")
_H = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
PAGE = re.compile(r"(^|\n)# Page \d+(\n|$)")


def _names(mark):
    """A class name and its stem when a build tool has decorated it: breadcrumbs-module--breadcrumbs--2ba22, Nav_root__x1."""
    return {mark, mark.split("-module--")[0], mark.split("__")[0].split("_")[0]}


class _Text(HTMLParser):
    """Collects four versions of the text: legacy (everything but scripts), body (furniture dropped), main (only
    what sits inside <main>/<article>/role=main) and strong (inside <main> or role=main only: <article> also marks
    comments, author cards and teasers). html_text picks the narrowest one that holds the content."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.legacy, self.body, self.main, self.strong = [], [], [], []
        self.notices, self.note = [], []    # text of alert boxes outside the main content; the open ones: [tag, depth]
        self.skip = []          # open regions being dropped: [tag, nesting depth, hard?]
        self.mains = []         # open main-content regions: [tag, nesting depth, <main> or role=main?]
        self.title, self.in_title = "", False
        self.h, self.hbuf = 0, []
        self.cell = 0           # open table cells: a block inside one must not break the row's line
        self.row = False        # inside a <tr>: line breaks in the markup are not line breaks in the text
        self.pre = 0            # inside <pre>: a line starting with # is a code comment, not a heading
        self.meta = []          # "name: value" for the dates in <meta> tags
        self.scripts, self.script = [], None    # inline scripts as [is JSON-LD?, [text]]; the open one

    def meta_tag(self, a):
        name = (a.get("property") or a.get("name") or a.get("itemprop") or "").strip().lower()
        value = re.sub(r"\s+", " ", a.get("content") or "").strip()
        if name in _META_DATES and value and len(value) <= 80:
            self.meta.append(f"{name}: {value}")

    def put(self, s):
        hard = any(x[2] for x in self.skip)
        if hard:
            return
        self.legacy.append(s)
        if not self.skip:
            self.body.append(s)
            if self.note and not self.mains:
                self.notices.append(s)
            if self.mains:
                self.main.append(s)
                if any(x[2] for x in self.mains):
                    self.strong.append(s)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        role = (a.get("role") or "").lower()
        marks = (a.get("class") or "") + " " + (a.get("id") or "")
        nested = False
        if tag == "meta":
            self.meta_tag(a)
        elif tag == "script" and self.script is None and not a.get("src"):
            kind = (a.get("type") or "").strip().lower()
            if kind == "application/ld+json" or kind in _SCRIPT_TYPES:
                self.script = [kind == "application/ld+json", []]
        if self.note and self.note[-1][0] == tag:
            self.note[-1][1] += 1
        elif tag not in _VOID and not self.skip and not self.mains and (
                role in ("alert", "status") or any(_ALERT.fullmatch(n) for m in marks.split() for n in _names(m))):
            self.note.append([tag, 1])
            self.notices.append("\n\n")
        for stack in (self.skip, self.mains):
            if stack and stack[-1][0] == tag:
                stack[-1][1] += 1                       # same tag inside an open region: count it, open nothing new
                nested = True
        if tag == "title" and not self.title:
            self.in_title = True
        if nested or tag in _VOID:
            pass
        elif tag in _HARD:
            self.skip.append([tag, 1, True])
        elif (tag == "aside" or role == "complementary") and self.mains and (
                role == "note" or any(_NOTE.fullmatch(n) for m in marks.split() for n in _names(m))
                or _NOTE_PART & set(re.split(r"[-_\s]+", marks.lower()))):
            pass                                        # a note, example or methodology box inside the content is content
        elif tag in _CHROME or role in _ROLES or (tag in _OUTER and not self.mains) or (
                tag not in ("html", "body") and any(_FURNITURE.fullmatch(n) for m in marks.split() for n in _names(m))):
            self.skip.append([tag, 1, False])
        elif tag in _MAIN or role == "main":
            self.mains.append([tag, 1, tag == "main" or role == "main"])
        if tag == "pre":
            self.pre += 1
        if tag in _CELL:
            self.cell += 1
        elif tag == "tr":
            self.cell, self.row = 0, True
        if tag in _H:
            self.end_heading()                          # a heading that was never closed ends where the next one starts
            self.h, self.hbuf = _H[tag], []
        elif tag in _BLOCK:
            if self.h and "".join(self.hbuf).strip():   # a paragraph or block after the heading's words: the heading was not closed
                self.end_heading()
            self.put(" " if self.cell and tag != "tr" else "\n")

    def end_heading(self):
        """Write out the heading being collected, if any. Called at its end tag, and where a page that never closes it
        moves on: without that, everything after an unclosed <h1> would be held as heading text and lost."""
        if self.h:
            text = re.sub(r"\s+", " ", "".join(self.hbuf)).strip()
            level, self.h, self.hbuf = self.h, 0, []
            if text:
                self.put("\n\n" + "#" * level + " " + text + "\n\n" if len(text) <= 300 else "\n\n" + text + "\n\n")

    def close(self):
        self.end_heading()
        super().close()

    def handle_startendtag(self, tag, attrs):           # <svg ... /> and the like open nothing
        if tag == "meta":
            self.meta_tag(dict(attrs))
        if tag in _BLOCK:
            self.put("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "script" and self.script is not None:
            self.scripts.append((self.script[0], "".join(self.script[1])))
            self.script = None
        if tag == "pre":
            self.pre = max(0, self.pre - 1)
        if tag in _H and self.h:
            self.end_heading()
        elif tag in _CELL:
            self.cell = max(0, self.cell - 1)
            self.put(" | ")
        elif tag in _BLOCK:
            if tag in ("tr", "table"):
                self.cell, self.row = 0, False
            self.put(" " if self.cell else "\n")
        for stack in (self.note, self.skip, self.mains):
            if stack and stack[-1][0] == tag:
                stack[-1][1] -= 1
                if stack[-1][1] == 0:
                    stack.pop()

    def handle_data(self, data):
        if self.script is not None:
            self.script[1].append(data)
        elif self.in_title:
            self.title += data
        elif self.h and sum(map(len, self.hbuf)) <= 600:
            if not self.skip:
                self.hbuf.append(data)
        else:
            self.end_heading()                          # longer than any heading: it was never closed; the rest is text
            if self.row:
                data = re.sub(r"\s+", " ", data)
                if not self.cell and not data.strip():
                    return
            if self.pre:
                data = re.sub(r"(?m)^(?=#{1,6}\s)", r"\\", data)
            self.put(data)


def _ld_lines(node, out):
    """Dates and the names of author and publisher from JSON-LD (schema.org) data, as "key: value" lines."""
    if isinstance(node, list):
        for x in node:
            _ld_lines(x, out)
    elif isinstance(node, dict):
        for k, v in node.items():
            if k in _LD_DATES and isinstance(v, str):
                out.append(f"{k}: {v.strip()}")
            elif k in _LD_NAMES:
                for x in v if isinstance(v, list) else [v]:
                    name = x.get("name") if isinstance(x, dict) else x
                    if isinstance(name, str) and name.strip():
                        out.append(f"{k}: {name.strip()}")
            elif isinstance(v, (dict, list)):
                _ld_lines(v, out)


def script_data(js):
    """The words a page keeps in its script, in the order written: each `key: "value"` pair, and each `x.key="value"`
    assignment, whose value is a quoted string that reads as text (not an address, a file name, an identifier or
    code), a short code holding a digit ("20x") or a date written YYYY-MM-DD; a `new Date(milliseconds)` value as its
    UTC date; and a list of such strings on one line. Records are kept apart by a blank line: where the variable
    assigned to changes, or, in data written without assignments, where a key comes round again."""
    out, seen, owner, last_end, in_list = [], set(), None, -1, False
    for m in _JS_TOKEN.finditer(js):
        if m.group(1):
            val = time.strftime("%Y-%m-%d", time.gmtime(int(m.group(1)[:10])))
        else:
            if m.end() - m.start() < 4:
                in_list = False
                continue
            try:
                val = json.loads(m.group(0))
            except ValueError:
                val = m.group(0)[1:-1]
            val = re.sub(r"\s+", " ", val).strip()
            if not (re.fullmatch(r"\d{4}-\d\d-\d\d", val) or re.fullmatch(r"(?=[a-z]*\d)(?=\d*[a-z])[a-z0-9]{2,8}", val)) and (
                    _JS_JUNK.search(val) or not re.search(r"[A-Za-z]", val)):
                in_list = False                         # a date or short code is kept; other values need letters and must not read as code
                continue
        if in_list and out and not m.group(1) and js[last_end:m.start()].strip() == ",":
            out[-1] += ", " + val                       # the next string of a list
            last_end = m.end()
            continue
        k = _JS_KEY.search(js, max(0, m.start() - 60), m.start())
        in_list = False
        if not k:
            continue
        var, key = k.group(1), k.group(2) or k.group(3) or k.group(4)
        if var and var != owner:
            if out:
                out.append("")
            owner, seen = var, set()
        elif not owner and key in seen:
            out.append("")
            seen = set()
        seen.add(key)
        out.append(f"{key}: {val}")
        in_list, last_end = bool(k.group(5)), m.end()
    return out


def page_data(p, pick):
    """Two sections put after a page's text. "Page metadata": dates in <meta> tags and JSON-LD, and JSON-LD author and
    publisher names the text lacks (12 lines at most). "Page data": on a page with under 3,000 characters of text, the
    text values of its inline scripts of 20,000 characters or more, when 150 or more of them run to six words: a
    page that draws its table or article from data in the page instead of markup."""
    have, meta = _squash(pick), list(p.meta)
    for is_ld, body in p.scripts:
        if is_ld:
            try:
                _ld_lines(json.loads(body), meta)
            except (ValueError, RecursionError):
                pass
    lines = []
    for line in meta:
        line = re.sub(r"\s+", " ", line)
        dated = line.split(": ")[0] in _META_DATES | _LD_DATES
        same = [l for l in lines if l.lower() == line.lower()]      # one page writes datePublished and datepublished
        if not same and len(line) <= (200 if dated else 100) and (dated or _squash(line.split(": ", 1)[1]) not in have):
            lines.append(line)
    out = "\n\n# Page metadata\n\n" + "\n".join(lines[:12]) if lines else ""
    if len(pick) < 3000:
        data = [l for is_ld, body in p.scripts if not is_ld and len(body) >= 20000 for l in script_data(body)]
        data = [l for l in data if not l or len(l) < 40 or _squash(l.split(": ", 1)[1]) not in have]     # a short value is kept: "Infor" is inside "information"
        if sum(l.count(" ") >= 6 for l in data) >= 150:
            out += "\n\n# Page data\n\n" + re.sub(r"\n{3,}", "\n\n", "\n".join(data)).strip()
    return out


def decode(raw, path=""):
    """Text of a saved file. The charset comes from a byte-order mark, the saved response headers (<stem>.hdr), or a
    <meta> tag near the top; otherwise UTF-8, and Windows-1252 when the bytes are not valid UTF-8."""
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if raw.startswith(bom):
            return raw.decode(enc, "replace")
    named = []
    hdr = os.path.splitext(path)[0] + ".hdr" if path else ""
    if hdr and os.path.isfile(hdr):
        with open(hdr, "rb") as f:
            named += re.findall(rb"(?im)^content-type:[^\n]*charset=[\"']?([\w.:-]+)", f.read(20000))[-1:]   # the last response
    named += re.findall(rb"(?i)<meta[^>]+charset=[\"']?([\w.:-]+)", raw[:4096])[:1]
    for name in named:
        try:
            return raw.decode(name.decode("ascii"))
        except (LookupError, UnicodeDecodeError):
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as x:
        if "unexpected end" in x.reason:    # valid UTF-8 cut off mid-character
            return raw.decode("utf-8", "replace")
        return raw.decode("cp1252", "replace")


def tidy(s):
    s = s.replace("\x00", "").replace("\r", "\n").replace("\x0c", "\n\n")
    s = re.sub("[\u2060\u200b\u200c\u200d\u00ad\ufeff]", "", s)     # invisible joiners and soft hyphens: never part of a quote
    s = re.sub(r"[ \t\xa0]+", " ", s)
    s = re.sub(r"( \| )+(?=\n|$)", "", s)               # the separator after a row's last cell
    s = re.sub(r" ?\n ?", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def _squash(s):
    return re.sub(r"\W+", "", s).lower()


def left_out(pick, wide):
    """Characters of running text that `wide` holds and `pick` does not: paragraphs of 200 or more characters and 30 or
    more words, with at least two sentence ends and most words in lower case. A menu, even one with a line of
    description under each entry, a list of categories and a row of headlines are none of these."""
    have, lost = _squash(pick), 0
    for line in wide.split("\n"):
        words = line.split()
        if (len(line) >= 200 and len(words) >= 30 and sum(w[:1].islower() for w in words) >= len(words) / 2
                and len(re.findall(r"[.!?][\"'\u201d\u2019)]?(?:\s|$)", line)) >= 2):
            if _squash(line)[20:120] not in have:       # the middle of the paragraph: a copy with other marks around it still counts
                lost += len(line)
    return lost


def html_text(raw, path=""):
    return _html(raw, path)[0]


def html_left_out(raw, path=""):
    """Characters of long paragraphs on the page that are not in its extracted text (see left_out). Above about
    1,000 the page probably holds text the furniture rules dropped: read the file itself before relying on a search."""
    return left_out(*_html(raw, path))


def _feed(text):
    """An RSS or Atom feed as HTML: each item an <article> under its title, so a post can be read and cited by name."""
    m = re.search(r"<(item|entry)\b", text)
    if not m or not re.search(r"<(rss|feed|rdf:RDF)\b", text[:3000]):
        return text
    head, tail = text[:m.start()], text[m.start():]
    tail = re.sub(r"(?s)(<(description|summary|content|content:encoded)\b[^>]*>)([^<]*&lt;[^<]*)(</\2>)",       # markup written as entities
                  lambda x: x.group(1) + html_lib.unescape(x.group(3)) + x.group(4), tail)
    tail = re.sub(r"<(/?)(?:item|entry)\b[^>]*>", r"<\1article>", tail)
    tail = re.sub(r"(?s)<title\b[^>]*>(.*?)</title>", r"<h2>\1</h2>", tail)
    tail = re.sub(r"<(/?)(?:link|pubDate|guid|dc:creator|author|updated|published|description|summary|content|content:encoded|category)\b[^>]*?(/?)>",
                  r"<\1div\2>", tail)
    return head + tail


def _html(raw, path=""):
    """(extracted text, the page's whole text with only scripts dropped)."""
    text = decode(raw, path)
    if "<![CDATA[" in text:                             # the parser discards a CDATA section; a feed keeps each post's text in one
        text = re.sub(r"(?s)<!\[CDATA\[(.*?)\]\]>", r"\1", text)
    text = _feed(text)
    p = _Text()
    try:
        p.feed(text)
        p.close()
    except Exception:
        pass
    strong, main, body, legacy = (tidy("".join(x)) for x in (p.strong, p.main, p.body, p.legacy))
    if len(strong) >= 200 and len(strong) >= 0.3 * len(main):     # a <main> holding little of the article text is a
        pick = strong                                             # mislabelled wrapper: the article is elsewhere
    elif len(main) >= 200 and len(main) >= 0.7 * len(body):     # <article> alone: trusted only when it is most of the page,
        pick = main                                             # not a set of comments or cards beside the real text
    else:
        pick = body
    for wider in (body, legacy):                        # a furniture rule that misfires (a <header> around the whole post,
        if len(wider) > len(pick):                      # a layout class named like a sidebar) leaves out the text itself
            lost = left_out(pick, legacy)
            if lost >= 3000 and lost > len(pick) / 2:
                pick = wider
    if len(pick) < 200 and len(legacy) > len(pick):     # furniture-only or oddly marked-up page: keep everything
        pick = legacy
    if len(pick) < 200:                                 # broken markup (an element never closed): strip tags crudely
        crude = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", " ", text)
        crude = tidy(html_lib.unescape(re.sub(r"(?s)<[^>]*>", "\n", crude)))
        if len(crude) > len(pick) * 2:
            pick = crude
    have = _squash(pick)                                # a notice above the main content, unless the text has it already
    for note in tidy("".join(p.notices)).split("\n\n\n")[::-1] if pick is not legacy else []:
        new = "\n".join(l for l in note.split("\n") if not l.strip() or _squash(l) not in have).strip()
        if len(new) >= 40:
            pick = new + "\n\n" + pick
    pick = re.sub(r"(?im)^(skip|jump) to (the )?(main )?(content|navigation)\.?\n", "", pick + "\n")
    pick = re.sub(r" ?¶", "", pick)                     # permalink marks beside headings and paragraphs
    title = re.sub(r"\s+", " ", p.title).strip()
    pick = tidy(pick + page_data(p, pick))
    return (tidy(title + "\n\n" + pick) if title else pick), legacy


def plain_text(raw, path=""):
    """Text formats as they are, except JSON, which is laid out one value per line so it can be searched and quoted."""
    text = decode(raw, path)
    if path.lower().endswith(".txt") and len(re.findall(r"</?(p|a|div|span|br|li|td|h[1-6])\b", text[:20000], re.I)) > 20:
        return html_text(raw, path)                          # HTML saved under a .txt name
    if path.lower().endswith(".json"):
        try:
            import json
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=1)
        except ValueError:
            pass
    if not path.lower().endswith((".md", ".rst")):          # a "# comment" line in a text file is not a section heading
        text = re.sub(r"(?m)^(?=#{1,6}\s)", r"\\", text)
    return tidy(text)


def md_sections(text):
    """Yield (heading path, body) for text split at Markdown heading lines."""
    path, buf, fence = [], [], False
    for line in text.split("\n"):
        if line.lstrip().startswith(("```", "~~~")):     # a fenced code block: its # lines are comments
            fence = not fence
        m = None if fence else re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            if "".join(buf).strip():
                yield " > ".join(p for p in path if p), "\n".join(buf).strip()
            buf = []
            level = len(m.group(1))
            path = path[:level - 1] + [""] * (level - 1 - len(path)) + [m.group(2).strip()]
        else:
            buf.append(line)
    if "".join(buf).strip():
        yield " > ".join(p for p in path if p), "\n".join(buf).strip()


def kind(path):
    return TEXT_EXT.get(os.path.splitext(path)[1].lower())


def pdf_tool():
    if shutil.which("pdftotext"):
        return "pdftotext"
    if sys.platform == "darwin" and shutil.which("swift"):
        return "swift"
    return None


def strip_running(pages):
    """Drop running headers and footers: short lines among a page's first or last three that recur, digits aside,
    on at least two pages in five (left and right pages often alternate). The first page keeps its header: there it
    names the document (a bill number, a report title) and may be the only place that does."""
    full = [p for p in pages if p]
    if len(full) < 5:
        return pages
    key = lambda l: re.sub(r"\d+", "#", re.sub(r"\s+", "", l))      # spacing aside too: "-9-" and "- 10 -" are one footer
    short = lambda l: 0 < len(l.strip()) < 100
    seen = {}
    for p in full:
        lines = [l for l in p.split("\n") if l.strip()]
        for k in {key(l) for l in lines[:3] + lines[-3:] if short(l)}:
            seen[k] = seen.get(k, 0) + 1
    common = {k for k, n in seen.items() if n >= 0.4 * len(full)}
    out, first = [], pages.index(full[0])
    for i, p in enumerate(pages):
        lines = p.split("\n")
        for end in ((-1,) if i == first else (0, -1)):
            for _ in range(3):
                while lines and not lines[end].strip():
                    lines.pop(end)
                if lines and short(lines[end]) and key(lines[end]) in common:
                    lines.pop(end)
            while lines and not lines[end].strip():
                lines.pop(end)
        out.append("\n".join(lines) if lines else p)   # never empty a page: its lines may only look alike
    return out


def joined_words(text):
    """Words split by a line-end hyphen, joined: "An-\\ntriebsfaktor" gives "Antriebsfaktor". For the search index."""
    return " ".join(a + b for a, b in re.findall(r"(\w{2,})-\n(\w{2,})", text) if b[0].islower())


def line_number_runs(page, least=10):
    """Lines of a page that carry a margin line number: [(line index, bare?, number)]. A bill or a draft numbers its
    lines, and the extractor puts each number on a line of its own or at the start of the text line, so a sentence
    reads "interact with AI / 18 / agents". A run counts when `least` or more such numbers rise by one down the page."""
    lines, cand = page.split("\n"), []
    for i, l in enumerate(lines):
        m = re.match(r"\s*(\d{1,4})(?:\s*$| (?=\S))", l)
        if m:
            cand.append((i, not l[m.end():].strip(), int(m.group(1))))
    found, run = [], []
    for item in cand + [None]:
        if run and item and item[2] == run[-1][2] + 1:
            run.append(item)
            continue
        if len(run) >= least:
            found += run
        run = [item] if item else []
    return found


def strip_line_numbers(page, runs):
    """The page without the numbers found by line_number_runs; the blank lines a bare number sat between go too."""
    lines, bare = page.split("\n"), sorted(i for i, b, _ in runs if b)
    drop = set(bare)
    if bare:
        drop.update(j for j in range(min(i for i, _, _ in runs), max(i for i, _, _ in runs) + 1) if not lines[j].strip())
    for i, b, _ in runs:
        if not b:
            lines[i] = re.sub(r"^\s*\d{1,4} ", "", lines[i])
    return "\n".join(l for j, l in enumerate(lines) if j not in drop)


# lines a typesetting system prints in the margin of US Government Publishing Office PDFs (bills, the Federal Register)
_SLUG = re.compile(r"(?m)^(?:VerDate \w{3} \d{1,2} \d{4}|\d{2}:\d{2} \w{3} \d{1,2}, \d{4}|Jkt \d+|PO \d+|Frm \d+|Fmt \d+|Sfmt \d+|"
                   r"[A-Z]:\\[A-Z]+\\\S+|\w+ on DSK\w+ with \S+)[ \t]*(?:\n|$)")


def pages_text(raw):
    """PDF text with each page as a section. Both extractors end a page with a form feed."""
    pages = [tidy(pg) for pg in raw.split("\x0c")]
    pages = [re.sub(r"\n{3,}", "\n\n", _SLUG.sub("", pg)).strip("\n") for pg in pages]
    runs = [line_number_runs(pg) for pg in pages]
    numbered, full = sum(1 for r in runs if r), sum(1 for pg in pages if pg.strip())
    from_one = numbered and all(r[0][2] <= 2 for r in runs if r)        # a bill starts each page's count again
    if (numbered >= 3 and numbered >= 0.3 * full) or (numbered >= 2 and numbered >= 0.4 * full and from_one):
        # a line-numbered document numbers most of its pages; one table of ranks or page of notes does not. In a bill a
        # short first or last page is numbered too, from 1.
        short = [line_number_runs(pg, 3) if from_one else [] for pg in pages]
        runs = [r or (s if s and s[0][2] <= 2 else []) for r, s in zip(runs, short)]
        pages = [strip_line_numbers(pg, r) if r else pg for pg, r in zip(pages, runs)]
    pages = strip_running(pages)
    return "\n\n".join(f"# Page {n}\n\n{pg}" for n, pg in enumerate(pages, 1) if pg)


def _write(path, text):
    """Write a cache file whole or not at all: two builds running at once must never see, or reprocess, a half-made one."""
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _pdfs(pairs):
    """pairs: [(pdf path, cache path)]. Writes what it can; a PDF with no extractor or no text layer gets no file
    or an empty one. The extractor writes to a file of this process's own, which is then read, tidied and moved into
    place: tidying a cache file in place let a second build tidy it again."""
    final = [c for _, c in pairs]
    pairs = [(p, f"{c}.{os.getpid()}.raw") for p, c in pairs]
    tool = pdf_tool()
    if tool == "pdftotext":
        for p, c in pairs:                               # keep line-end hyphens: joining "800-" and "63B" loses a real one
            for extra in (["-remove-hyphens", "none"], []):  # older Poppler has no such option
                done = subprocess.run(["pdftotext", "-enc", "UTF-8"] + extra + [p, c], stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, timeout=300)
                if done.returncode == 0:
                    break
    elif tool == "swift":
        with tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False, encoding="utf-8") as t:
            t.write("".join(f"{p}\t{c}\n" for p, c in pairs))
        try:
            subprocess.run(["swift", os.path.join(L.TOOLS, "pdf_text.swift"), t.name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=1800)
        finally:
            os.unlink(t.name)
    for (_, raw), c in zip(pairs, final):
        if os.path.isfile(raw):
            with open(raw, encoding="utf-8", errors="replace") as f:
                text = pages_text(f.read())
            os.unlink(raw)
            _write(c, text)


def extract_all(items):
    """items: [(path, sha)] -> {sha: text}. Reads the cache and extracts what is missing."""
    os.makedirs(CACHE, exist_ok=True)
    pdfs = []
    for path, sha in items:
        c = os.path.join(CACHE, f"{sha}.v{VERSION}.txt")
        if os.path.isfile(c):
            continue
        k = kind(path)
        if k == "pdf":
            pdfs.append((path, c))
            continue
        with open(path, "rb") as f:
            raw = f.read()
        if k == "html":
            text, whole = _html(raw, path)
            _write(c[:-4] + ".left", str(left_out(text, whole)))          # beside the text: how much paragraph text it leaves out
        else:
            text = plain_text(raw, path)
        _write(c, text)
    if pdfs:
        _pdfs(pdfs)
    out = {}
    for path, sha in items:
        c = os.path.join(CACHE, f"{sha}.v{VERSION}.txt")
        if os.path.isfile(c):
            with open(c, encoding="utf-8") as f:
                out[sha] = f.read()
    return out


def left_out_cached(sha):
    """The left-out count stored when an HTML file's text was extracted; 0 for other formats."""
    try:
        with open(os.path.join(CACHE, f"{sha}.v{VERSION}.left"), encoding="utf-8") as f:
            return int(f.read() or 0)
    except (OSError, ValueError):
        return 0


def chunks(text, size=4000):
    """Split on blank lines into pieces of about `size` characters."""
    buf, n = [], 0
    for para in text.split("\n\n"):
        while len(para) > size * 2:           # a wall of text with no blank lines
            cut = para.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            if buf:
                yield "\n\n".join(buf)
                buf, n = [], 0
            yield para[:cut]
            para = para[cut:]
        if n + len(para) > size and buf:
            yield "\n\n".join(buf)
            buf, n = [], 0
        buf.append(para)
        n += len(para)
    if buf and "".join(buf).strip():
        yield "\n\n".join(buf)
