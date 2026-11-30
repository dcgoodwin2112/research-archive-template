"""Plain text from saved copies, cached by file hash in data/cache/text/. Imported by tools/build_db.py.

HTML: standard-library parser, script/style/noscript/template/svg/iframe dropped. Text and Markdown: as is.
PDF: `pdftotext` (Poppler) when installed, else tools/pdf_text.swift (macOS PDFKit); with neither, PDFs get no
text and are listed by `tools/q stats`. Files are parsed as data only; nothing in them is run.
"""
import os, re, shutil, subprocess, sys, tempfile
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as L

CACHE = L.P("data", "cache", "text")
TEXT_EXT = {".html": "html", ".htm": "html", ".pdf": "pdf", ".txt": "text", ".md": "text"}
MAX_CHARS = 1_500_000   # per file; longer text is cut and counted in meta
_SKIP = {"script", "style", "noscript", "template", "svg", "iframe"}
_BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "ul", "ol",
          "blockquote", "pre", "header", "footer", "nav", "main", "aside", "dt", "dd", "title", "td", "th"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        elif tag in _BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def tidy(s):
    s = s.replace("\x00", "").replace("\r", "\n").replace("\x0c", "\n\n")   # form feed: pdftotext page break
    s = re.sub(r"[ \t\xa0]+", " ", s)
    s = re.sub(r" ?\n ?", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def html_text(raw):
    p = _Text()
    try:
        p.feed(raw.decode("utf-8", "replace"))
        p.close()
    except Exception:
        pass
    return tidy("".join(p.out))


def kind(path):
    return TEXT_EXT.get(os.path.splitext(path)[1].lower())


def pdf_tool():
    if shutil.which("pdftotext"):
        return "pdftotext"
    if sys.platform == "darwin" and shutil.which("swift"):
        return "swift"
    return None


def _pdfs(pairs):
    """pairs: [(pdf path, cache path)]. Writes what it can; a PDF with no extractor or no text layer gets no file
    or an empty one."""
    tool = pdf_tool()
    if tool == "pdftotext":
        for p, c in pairs:
            subprocess.run(["pdftotext", "-enc", "UTF-8", p, c], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=300)
    elif tool == "swift":
        with tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False, encoding="utf-8") as t:
            t.write("".join(f"{p}\t{c}\n" for p, c in pairs))
        try:
            subprocess.run(["swift", os.path.join(L.TOOLS, "pdf_text.swift"), t.name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=1800)
        finally:
            os.unlink(t.name)
    for _, c in pairs:
        if os.path.isfile(c):
            with open(c, encoding="utf-8", errors="replace") as f:
                text = tidy(f.read())
            with open(c, "w", encoding="utf-8") as f:
                f.write(text)


def extract_all(items):
    """items: [(path, sha)] -> {sha: text}. Reads the cache and extracts what is missing."""
    os.makedirs(CACHE, exist_ok=True)
    pdfs = []
    for path, sha in items:
        c = os.path.join(CACHE, sha + ".txt")
        if os.path.isfile(c):
            continue
        k = kind(path)
        if k == "pdf":
            pdfs.append((path, c))
            continue
        with open(path, "rb") as f:
            raw = f.read()
        with open(c, "w", encoding="utf-8") as f:
            f.write(html_text(raw) if k == "html" else tidy(raw.decode("utf-8", "replace")))
    if pdfs:
        _pdfs(pdfs)
    out = {}
    for path, sha in items:
        c = os.path.join(CACHE, sha + ".txt")
        if os.path.isfile(c):
            with open(c, encoding="utf-8") as f:
                out[sha] = f.read()
    return out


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
