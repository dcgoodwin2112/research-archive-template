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
has been archived") is put before it when it holds 40 or more characters the text lacks. A first pass (_Plan) also
drops blocks that two structural signals mark as furniture, wherever they sit: a list of links whose class names it a
menu, share row or related/featured list (short links for a menu, headline-length ones for a list), set beside running
text; a list of links beside the one <article> that holds most of <main>; a sign-up box (newsletter class with a form
control, or a form with an e-mail field); a paywall box that is hidden; a footer-classed block of links at the end of a
page with no main region; and a short heading just before a dropped block. A block that holds the <h1>, <main> or a
table with header cells, half or more of its region's text, a heading that shares no word with its class ("Previous
versions" in a related-links box), tags, topics or authors, or a sign-in form is kept. Headings become Markdown heading lines, so text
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
stay as printed ("authen-" / "tication"); quote matching ignores that hyphen and break. When `pdftotext` can give
word positions (-bbox-layout), a page with a table is followed by a section "# Page N tables, row by row"
(pdf_tables.py): the same cells, one table row a line. The page's own text is not changed. With neither tool, PDFs get no text and are listed by `tools/q stats`.
Text, Markdown, reStructuredText, CSV, TSV, log, patch and configuration files (TOML, YAML, INI): as is. Word documents
(.docx, tools/docx.py): paragraphs, headings and table rows. The old binary .doc: text from the system converter where
there is one (macOS textutil); elsewhere it has no text. Workbooks (.xlsx, tools/xlsx.py): a heading per sheet, a line per row. JSON: re-indented, one value per line. Files are parsed as data only; nothing in them is run.
Raise VERSION when extraction changes: cached text from an older version is ignored.
"""
import html as html_lib
import json
import os, re, shutil, subprocess, sys, tempfile, time
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docx
import lib as L
import pdf_tables
import xlsx

VERSION = 26
CACHE = L.P("data", "cache", "text")
TEXT_EXT = {".html": "html", ".htm": "html", ".xml": "html", ".pdf": "pdf", ".txt": "text", ".md": "text", ".rst": "text",
            ".json": "text", ".csv": "text", ".patch": "text", ".diff": "text", ".docx": "docx", ".xlsx": "xlsx",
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
TABLES = re.compile(r"\n\n# Page \d+ tables, row by row\n\n(.*?)(?=\n\n# Page \d+|\Z)", re.S)      # a section pages_text adds after a page


def _names(mark):
    """A class name and its stem when a build tool has decorated it: breadcrumbs-module--breadcrumbs--2ba22, Nav_root__x1."""
    return {mark, mark.split("-module--")[0], mark.split("__")[0].split("_")[0]}


# Blocks dropped by a first pass over the page (_Plan). Each rule needs two signals; a word in a class, id or
# aria-label is weak evidence and is never enough alone.
RULES = {"links", "beside-article", "signup", "footer"}
_REGION = {"div", "section", "ul", "ol", "dl", "table", "p", "header", "footer", "form", "span"}
_NAVS = {"nav", "navbar", "navigation", "menu", "menus", "submenu", "breadcrumb", "breadcrumbs", "toolbar", "pagination",
         "pager", "quicklinks", "footer", "share", "sharing", "social", "follow"}
_LINKLIST = {"widget", "widgets", "related", "recent", "featured", "popular", "trending", "latest", "promo", "promos",
             "promotion", "sponsor", "sponsored", "ad", "ads", "advert", "advertisement", "masthead", "more",
             "newsletter", "cta", "recommended", "recommendations", "explore"}
_TEASERS = {"related", "recommended", "recommendations", "popular", "trending"}   # titles linked, summaries not
_FOOTER = {"footer", "colophon"}
_SIGNUP = {"newsletter", "newsletters", "subscribe", "subscription", "subscriptions", "signup"}
_PAYWALL = {"paywall", "regwall"}       # dropped only when hidden: a visible one says the copy is cut short
_HIDDEN_CLASS = {"d-none", "hidden", "is-hidden", "hide"}
_TAGS = {"tag", "tags", "topic", "topics", "category", "categories", "keyword", "keywords", "taxonomy", "byline", "author", "authors"}
_TAG_HREF = re.compile(r"[/?&](tags?|topics?|categor(y|ies)|keywords?|subjects?|authors?|people)[/=]", re.I)
_URLISH = re.compile(r"\s*(https?://|www\.)\S+\s*$")


def _words(a, whole=False):
    """Words of an element's class, id and aria-label, camelCase split: "WidgetRelatedStories" gives widget, related,
    stories. Of a class name written block__element--modifier only the block counts unless whole:
    "card-carousel__wrap--dark-nav" is a carousel, not a nav."""
    s = " ".join([c if whole else re.split(r"__|--", c)[0] for c in (a.get("class") or "").split()]
                 + [a.get("id") or "", a.get("aria-label") or ""])
    return set(re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", s).lower())) - {""}


def _titled(r):
    """False when a block has a heading of its own that shares no word with its class and id: "Previous versions"
    in a block classed related-links is content; "Featured News" in one classed featured-news is a list of links."""
    if not r["title"]:
        return True
    said = {w[:4] for w in re.findall(r"\w+", r["title"].lower()) if len(w) >= 3}
    return bool(said & {w[:4] for w in r["all"] if len(w) >= 3})


class _Plan(HTMLParser):
    """First pass: measures each block (text, text inside links, links, what it holds) and picks blocks to drop, by
    the ordinal of their start tag; _Text skips those like furniture. A block's extent is counted as _Text counts it
    (its own tag's nesting), and a block never closed is never dropped."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.n, self.e, self.regions, self.open, self.link, self.hard, self.total, self.linked = 0, 0, [], [], 0, 0, 0, 0
        self.inh, self.hcur = 0, None   # open h2 to h6 elements; [text, blocks waiting for their first heading]

    def handle_startendtag(self, tag, attrs):           # as in _Text: <x/> opens nothing and is not counted
        self.controls(tag, dict(attrs))

    def controls(self, tag, a):
        """Mark the open blocks as holding a form control, and an e-mail field."""
        if tag == "input" and (a.get("type") or "").lower() == "password":
            for i in self.open:
                self.regions[i]["login"] = True         # a sign-in form says the copy may be cut short: kept
        if tag in ("input", "button", "select", "textarea") and (a.get("type") or "").lower() != "hidden":
            email = tag == "input" and ((a.get("type") or "").lower() == "email" or "email" in (a.get("name") or "").lower())
            for i in self.open:
                self.regions[i]["controls"] = True
                self.regions[i]["email"] = self.regions[i]["email"] or email

    def handle_starttag(self, tag, attrs):
        self.n += 1
        a = dict(attrs)
        self.controls(tag, a)
        for i in self.open:
            if self.regions[i]["tag"] == tag:
                self.regions[i]["depth"] += 1
        if tag in _HARD:
            self.hard += 1
        if tag in _H and tag != "h1":
            self.inh += 1
            if self.inh == 1:
                self.hcur = [[], [i for i in self.open if self.regions[i]["title"] is None], False]
        if tag == "a" and not (a.get("href") or "#").startswith("#"):
            self.link += 1
            waiting = self.hcur[1] if self.hcur else ()
            tax = bool(_TAG_HREF.search(a.get("href") or ""))
            for i in self.open:
                self.regions[i]["links"] += 1
                self.regions[i]["tax"] += tax
                if self.regions[i]["title"] is None and i not in waiting:
                    self.regions[i]["title"] = False    # a link before any heading: the block has no title of its own
        role = (a.get("role") or "").lower()
        content = tag in _MAIN or role == "main"
        if tag in ("main", "h1", "th") or role == "main":   # a block holding these (a data table) is content, not beside it
            for i in self.open:
                self.regions[i]["h1"] = True
        if tag in _VOID:
            return
        style = re.sub(r"\s+", "", (a.get("style") or "").lower())
        self.regions.append({"tag": tag, "depth": 1, "n": self.n, "up": self.open[-1] if self.open else None,
                             "content": content, "article": tag == "article", "words": _words(a), "all": _words(a, True), "chars": 0, "linked": 0,
                             "links": 0, "tax": 0, "login": False, "h1": False, "email": False, "controls": False, "closed": 0,
                             "start": self.total, "end": -1, "heading": 0, "title": None,
                             "block": tag in _REGION,
                             "hidden": "hidden" in a or (a.get("aria-hidden") or "").lower() == "true"
                             or "display:none" in style or "visibility:hidden" in style
                             or bool(_HIDDEN_CLASS & set((a.get("class") or "").lower().split()))})
        self.open.append(len(self.regions) - 1)

    def handle_endtag(self, tag):
        self.e += 1
        if tag in _HARD:
            self.hard = max(0, self.hard - 1)
        if tag in _H and tag != "h1":
            self.inh = max(0, self.inh - 1)
            if not self.inh and self.hcur:
                for i in self.hcur[1]:                  # a linked heading is an item's headline, not the block's title
                    self.regions[i]["title"] = False if self.hcur[2] else "".join(self.hcur[0])
                self.hcur = None
        if tag == "a":
            self.link = max(0, self.link - 1)
        for k, i in enumerate(self.open):               # each open element counts its own tag's nesting, as _Text does
            r = self.regions[i]
            if r["tag"] == tag:
                r["depth"] -= 1
                if r["depth"] == 0:
                    r["closed"], r["end"] = self.e, self.total     # the ordinal of the end tag that closes it
                    for j in self.open[k + 1:]:
                        self.regions[j]["closed"] = -1  # opened inside it and still open: its extent is unknown
                    del self.open[k:]
                    break

    def handle_data(self, data):
        if self.hard:
            return
        n = len("".join(data.split()))
        if not n:
            return
        self.total += n
        if self.inh and self.hcur:
            self.hcur[0].append(data)
            self.hcur[2] = self.hcur[2] or bool(self.link)
        linked = n if self.link and not _URLISH.match(data) else 0    # an address written out is content, not a menu
        self.linked += linked
        for i in self.open:
            self.regions[i]["chars"] += n
            self.regions[i]["linked"] += linked
            self.regions[i]["heading"] += n if self.inh else 0

    def drops(self, rules=None):
        """{start-tag ordinal: (rule, end-tag ordinal)} for the blocks to drop."""
        rules, R, out = RULES if rules is None else rules, self.regions, {}

        def ups(r):
            while r["up"] is not None:
                r = R[r["up"]]
                yield r
        held = {}                                       # a content region with an <article> that holds half its text or more
        for r in R:
            if r["article"]:
                box = next((u for u in ups(r) if u["content"]), None)
                if box is not None and not box["article"]:
                    held.setdefault(id(box), []).append(r["chars"])
        for m in R:
            arts = held.get(id(m), [])
            m["core"] = m["content"] and max(arts, default=0) >= 0.5 * m["chars"] > 0
        for r in R:
            if r["closed"] <= 0 or not r["block"] or r["content"] or r["h1"] or not r["chars"]:
                continue
            anc = list(ups(r))
            box = next((u for u in anc if u["content"]), None)
            size = box["chars"] if box else self.total
            if r["chars"] >= 0.5 * size or size - r["chars"] < 500:
                continue                                # the block is the page's content, or the page is mostly this block
            tags = r["words"] & _TAGS or r["tax"] >= 0.5 * r["links"] > 0   # tags, topics, authors: the publisher's
            dense = r["linked"] / r["chars"]                                 # description of the page, kept
            free = (box["chars"] - box["linked"]) if box else self.total - self.linked
            prose = free - (r["chars"] - r["linked"]) >= max(1000, r["chars"])    # unlinked text beside it: an article
            why = None
            if "signup" in rules and r["chars"] < 800 and not r["login"] and (
                    (r["all"] & _SIGNUP and (r["controls"] or r["hidden"] or dense >= 0.3))
                    or (r["all"] & _PAYWALL and r["hidden"])
                    or (r["tag"] == "form" and r["email"])):
                why = "signup"
            elif "links" in rules and r["links"] >= 3 and prose and not tags and _titled(r) and (
                    (r["linked"] >= 25 * r["links"] and ((dense >= 0.6 and r["words"] & _LINKLIST)       # headlines are long,
                                                         or (dense >= 0.3 and r["words"] & _TEASERS)))   # tags short
                    or (dense >= 0.6 and r["words"] & _NAVS and r["linked"] <= 40 * r["links"])):   # a menu's links are short
                why = "links"
            elif ("footer" in rules and r["words"] & _FOOTER and r["links"] >= 3 and r["start"] >= 0.5 * self.total
                  and self.total - r["end"] < 300 and self.total - r["chars"] >= 2000 and not box):
                why = "footer"                          # at the end of a page with no main region, nothing much after it
            elif ("beside-article" in rules and r["links"] >= 3 and dense >= 0.75 and r["chars"] >= 150 and box
                  and box["core"] and not any(u["article"] for u in anc)):
                why = "beside-article"
            if why:
                out[r["n"]] = (why, r["closed"])
        at = {r["n"]: r for r in R}
        out = {n: w for n, w in out.items() if not any(u["n"] in out for u in ups(at[n]))}
        kids = {}
        for r in R:
            kids.setdefault(r["up"], []).append(r)
        for n in list(out):                             # a heading just before a dropped block, with nothing between, is
            r = at[n]                                   # that block's title: "Related", "Recent posts"
            for _ in range(3):
                before = [s for s in kids.get(r["up"], []) if s["n"] < r["n"] and s["chars"] and s["end"] == r["start"]]
                h = before[-1] if before else None
                if h and h["closed"] > 0 and h["heading"] == h["chars"] <= 80 and not h["h1"]:
                    out[h["n"]] = ("heading", h["closed"])
                    break
                up = R[r["up"]] if r["up"] is not None else None
                if before or up is None or up["start"] != r["start"] or up["content"]:
                    break
                r = up                                  # the block opens its parent: look before the parent
        return out


class _Text(HTMLParser):
    """Collects four versions of the text: legacy (everything but scripts), body (furniture dropped), main (only
    what sits inside <main>/<article>/role=main) and strong (inside <main> or role=main only: <article> also marks
    comments, author cards and teasers). html_text picks the narrowest one that holds the content."""

    def __init__(self, drop=None):
        super().__init__(convert_charrefs=True)
        self.drop, self.n, self.e = drop or {}, 0, 0    # blocks _Plan chose to drop, by start-tag ordinal; end tags seen
        self.legacy, self.wide, self.body, self.main, self.strong = [], [], [], [], []
        self.full = [[], [], []]    # body, main and strong with the blocks _Plan dropped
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
        if not any(len(x) > 3 for x in self.skip):
            self.wide.append(s)                         # everything but scripts and the blocks _Plan dropped
        if all(len(x) > 3 for x in self.skip):         # the versions as they would be without _Plan's drops: the choice
            self.full[0].append(s)                      # among them is made on these, as before
            if self.mains:
                self.full[1].append(s)
                if any(x[2] for x in self.mains):
                    self.full[2].append(s)
        if not self.skip:
            self.body.append(s)
            if self.note and not self.mains:
                self.notices.append(s)
            if self.mains:
                self.main.append(s)
                if any(x[2] for x in self.mains):
                    self.strong.append(s)

    def handle_starttag(self, tag, attrs):
        self.n += 1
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
        elif self.n in self.drop:                       # a block _Plan dropped; closed by its own end tag (handle_endtag)
            self.skip.append([tag, 1, False, *self.drop[self.n]])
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
        self.e += 1
        planned = next((i for i, x in enumerate(self.skip) if len(x) > 3 and x[4] == self.e), None)
        if planned is not None:                         # a block _Plan dropped ends at the end tag it counted, with
            del self.skip[planned:]                     # whatever opened inside it
            return
        for stack in (self.note, self.skip, self.mains):
            if stack is self.skip and stack and len(stack[-1]) > 3:
                continue                                # closed only by its own end tag, above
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
            if all(len(x) > 3 for x in self.skip):     # put() routes a heading inside a block _Plan dropped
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
    if max(len(pick), getattr(p, "size", 0)) < 3000:   # blocks _Plan dropped still count as the page's own text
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
    """Characters of long paragraphs on the page that are not in its extracted text (see left_out), blocks _Plan
    dropped aside. Above about 1,000 the page probably holds text the furniture rules dropped: read the file itself
    before relying on a search."""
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


def _html(raw, path="", rules=None):
    """(extracted text, the page's whole text but scripts and the blocks _Plan dropped). rules: the _Plan rules to apply (all)."""
    text = decode(raw, path)
    if "<![CDATA[" in text:                             # the parser discards a CDATA section; a feed keeps each post's text in one
        text = re.sub(r"(?s)<!\[CDATA\[(.*?)\]\]>", r"\1", text)
    text = _feed(text)
    plan = _Plan()
    try:
        plan.feed(text)
        plan.close()
        drop = plan.drops(rules)
    except Exception:
        drop = {}
    p = _Text(drop)
    try:
        p.feed(text)
        p.close()
    except Exception:
        pass
    strong, main, body, legacy, wide = (tidy("".join(x)) for x in (p.strong, p.main, p.body, p.legacy, p.wide))
    nb, nm, ns = (len(tidy("".join(x))) for x in p.full)
    if ns >= 200 and ns >= 0.3 * nm:                    # a <main> holding little of the article text is a
        pick, p.size = strong, ns                       # mislabelled wrapper: the article is elsewhere
    elif nm >= 200 and nm >= 0.7 * nb:                  # <article> alone: trusted only when it is most of the page,
        pick, p.size = main, nm                         # not a set of comments or cards beside the real text
    else:
        pick, p.size = body, nb
    for wider in (body, legacy):                        # a furniture rule that misfires (a <header> around the whole post,
        if len(wider) > len(pick):                      # a layout class named like a sidebar) leaves out the text itself
            lost = left_out(pick, wide)                 # a block _Plan dropped as furniture is not text left out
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
    return (tidy(title + "\n\n" + pick) if title else pick), wide


def plain_text(raw, path=""):
    """Text formats as they are, except JSON, which is laid out one value per line so it can be searched and quoted."""
    text = decode(raw, path)
    if path.lower().endswith(".txt") and len(re.findall(r"</?(p|a|div|span|br|li|td|h[1-6])\b", text[:20000], re.I)) > 20:
        return html_text(raw, path)                          # HTML saved under a .txt name
    if path.lower().endswith(".json") or served_as_json(path):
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


def served_as_json(path):
    """A copy kept as .bin whose saved response headers call it JSON (application/hal+json and the like)."""
    if not path.lower().endswith(".bin"):
        return False
    hdr = os.path.splitext(path if os.path.isabs(path) else L.P(path))[0] + ".hdr"
    try:
        with open(hdr, "rb") as f:
            types = re.findall(rb"(?im)^content-type:\s*([^;\r\n]+)", f.read(20000))
    except OSError:
        return False
    return bool(types) and re.fullmatch(rb"application/([\w.-]+\+)?json", types[-1].strip().lower()) is not None


def doc_tool():
    """The converter for the old binary Word format, where the machine has one (macOS textutil); else None."""
    return shutil.which("textutil")


def kind(path):
    """How a copy's text is read: by its extension; a .bin by what its headers or its own bytes say it is. An old-format
    .doc has text only on a machine with a converter (doc_tool)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".doc":
        return "doc" if doc_tool() else None
    k = TEXT_EXT.get(ext)
    if k or not path.lower().endswith(".bin"):
        return k
    if served_as_json(path):
        return "text"
    found = L.sniff(path if os.path.isabs(path) else L.P(path))
    if found == ".doc":
        return "doc" if doc_tool() else None
    return {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx"}.get(found)


def doc_text(path):
    """An old-format Word file as text, through the system converter: it reads the file and writes text; the file is
    not opened in an application and nothing in it is run. '' when the converter fails."""
    try:
        done = subprocess.run([doc_tool(), "-convert", "txt", "-format", "doc", "-stdout", path], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired, TypeError):
        return ""
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else ""


def xlsx_text(path, most=2_000_000):
    """A workbook as text, so that a cell's words can be searched and quoted: a heading per sheet, a line per row,
    cells joined by " | ". What the file stores, as tools/xlsx.py reads it (a date is its serial number). Figures
    are worked out with tools/q data, not read from here. Cut after `most` characters, and says so."""
    out, n = [], 0
    for name in xlsx.sheets(path):
        out.append(f"# Sheet: {' '.join(str(name).split())}")
        try:
            header, rows, _, _ = xlsx.read(path, name, 1)
        except xlsx.Unreadable as x:                     # an empty first row, a sheet too wide: the other sheets still count
            out.append(f"[sheet not read as text: {x}]")
            continue
        block = []
        for row in [header] + rows:
            line = " | ".join("" if v is None else " ".join(str(v).split()) for v in row).strip(" |")
            if line:
                block.append("\\" + line if line.startswith("#") else line)
                n += len(line)
            if n > most:
                block.append("[the workbook's text is cut here; read the rest with tools/q data]")
                break
        out.append("\n".join(block))
        if n > most:
            break
    return "\n\n".join(out)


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
    split = re.findall(r"(\w{2,})-\n(\w{2,})", text)
    for line in text.split("\n"):
        if " | " in line:                                         # a table row: its cells' lines are joined by spaces
            split += re.findall(r"(\w{2,})- (\w{2,})", line)
    return " ".join(a + b for a, b in split if b[0].islower())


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


def pages_text(raw, tables=None):
    """PDF text with each page as a section. Both extractors end a page with a form feed. `tables` ({page number: rows},
    from pdf_tables) go in a section of their own after the page, so that the page's words keep the order quotes rely on."""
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
    rows = {n: re.sub(r"(?m)^(?=#{1,6}\s)", r"\\", tidy(t)) for n, t in (tables or {}).items()}     # a "#" column is not a heading
    return "\n\n".join(f"# Page {n}\n\n{pg}" + (f"\n\n# Page {n} tables, row by row\n\n{rows[n]}" if rows.get(n) else "")
                       for n, pg in enumerate(pages, 1) if pg)


def _pdf_tables(path, raw):
    """The tables of a PDF whose text is `raw`; none when pdftotext is too old to give word positions, or fails."""
    try:
        done = subprocess.run(["pdftotext", "-enc", "UTF-8", "-bbox-layout", path, "-"], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return pdf_tables.tables(raw, done.stdout.decode("utf-8", "replace")) if done.returncode == 0 else {}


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
    for (p, raw), c in zip(pairs, final):
        if os.path.isfile(raw):
            with open(raw, encoding="utf-8", errors="replace") as f:
                text = f.read()
            text = pages_text(text, _pdf_tables(p, text) if tool == "pdftotext" and text.strip() else None)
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
        if k == "docx":
            try:
                _write(c, tidy(docx.text(path)))
            except docx.Unreadable:
                pass                                         # no cache file: the copy has no readable text
            continue
        if k == "doc":
            text = tidy(doc_text(path))
            if text:
                _write(c, text)
            continue
        if k == "xlsx":
            try:
                _write(c, tidy(xlsx_text(path)))
            except xlsx.Unreadable:
                pass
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
