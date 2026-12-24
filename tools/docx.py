#!/usr/bin/env python3
"""Read the text of a .docx document with the standard library only. A library for tools/extract_text.py.

What comes back is the main document's paragraphs and tables in order: a paragraph styled Title or Heading N becomes
a Markdown heading, a table row one line with its cells joined by " | " (a table nested in a cell is read into that
cell's line). Text and table rows marked as deleted, and the old place of moved text, are left out; inserted text is kept.
The file is data: its XML is parsed, never run. A part with a DTD or an entity declaration is refused (none belongs
in a .docx; they are how XML bombs are built), and so is a part larger than the size limit.
Not read: headers, footers, footnotes, comments, text boxes, embedded files, .doc (the old binary format),
password-protected files.
"""
import re, zipfile
import xml.etree.ElementTree as ET
from xml.parsers import expat

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
STRICT = "{http://purl.oclc.org/ooxml/wordprocessingml/main}"
PART = "word/document.xml"
HEADING = re.compile(r"heading\s*([1-6])$", re.I)


class Unreadable(ValueError):
    """The document cannot be read; the message is written for the person at the keyboard."""


def _local(tag):
    return tag.rsplit("}", 1)[-1] if tag.startswith((W, STRICT)) else ""


def _parse(raw):
    """Parse one XML part, refusing a DTD or an entity declaration in any encoding: the parser itself reports them."""
    class Declared(Exception):
        pass

    def refuse(*_):
        raise Declared()
    probe = expat.ParserCreate()
    probe.StartDoctypeDeclHandler = probe.EntityDeclHandler = probe.UnparsedEntityDeclHandler = refuse
    try:
        probe.Parse(raw, True)
        return ET.fromstring(raw)
    except Declared:
        raise Unreadable(f"the part {PART} declares a DTD or an entity, which no .docx needs; not read")
    except (expat.ExpatError, ET.ParseError) as x:
        raise Unreadable(f"the part {PART} is not well-formed XML ({x})")


def _root(path, limit):
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as x:
        raise Unreadable(f"not a .docx document ({x}); the old .doc format and protected files are not read")
    with z:
        try:
            info = z.getinfo(PART)
        except KeyError:
            raise Unreadable(f"the file has no part {PART}")
        if info.file_size > limit:
            raise Unreadable(f"the part {PART} is larger than {limit // (1024 * 1024)} MB unpacked")
        try:
            raw = z.read(PART)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, ValueError) as x:
            # a damaged, encrypted or oddly compressed member: one bad attachment must not stop a batch
            raise Unreadable(f"the part {PART} cannot be read from the file ({type(x).__name__}: {x})")
    if len(raw) > limit:
        raise Unreadable(f"the part {PART} is larger than {limit // (1024 * 1024)} MB unpacked")
    return _parse(raw)


GONE = {"del", "moveFrom"}        # tracked deletions and the old place of moved text: not part of the document as it reads


def _para(p):
    """(heading level or 0, text) of one paragraph, without text marked deleted or moved away."""
    level, out = 0, []

    def walk(node):
        nonlocal level
        for e in node:
            k = _local(e.tag)
            if k in GONE or k == "tbl":           # a table inside a paragraph's content is walked as a table, not here
                continue
            if k == "pStyle":
                v = e.get(W + "val") or e.get(STRICT + "val") or ""
                m = HEADING.match(v)
                level = int(m.group(1)) if m else 1 if v.lower() == "title" else level
            elif k == "t":
                out.append(e.text or "")
            elif k == "tab":
                out.append("\t")
            elif k in ("br", "cr"):
                out.append("\n")
            else:
                walk(e)
    walk(p)
    return level, "".join(out).strip()


def _row_deleted(tr):
    return any(_local(pr.tag) == "trPr" and any(_local(m.tag) == "del" for m in pr) for pr in tr)


def _cell(tc):
    """A cell's text on one line: its paragraphs, and the cells of any table nested in it."""
    out = []

    def walk(node):
        for e in node:
            k = _local(e.tag)
            if k in GONE:
                continue
            if k == "p":
                t = " ".join(_para(e)[1].split())
                if t:
                    out.append(t)
            elif k == "tr":
                if not _row_deleted(e):
                    walk(e)
            else:
                walk(e)
    walk(tc)
    return " ".join(out)


def _rows(tbl):
    """The table's own rows (through any wrapper such as a content control), not those of tables nested in its cells."""
    for e in tbl:
        k = _local(e.tag)
        if k == "tr":
            if not _row_deleted(e):
                yield e
        elif k not in GONE and k not in ("tblPr", "tblGrid"):
            yield from _rows(e)


def _cells(tr):
    for e in tr:
        k = _local(e.tag)
        if k == "tc":
            yield e
        elif k not in GONE and k != "trPr":
            yield from _cells(e)


def _walk(node, out):
    for e in node:
        k = _local(e.tag)
        if k in GONE:
            continue
        if k == "p":
            level, text = _para(e)
            if text:
                one = " ".join(text.split())
                out.append("#" * level + " " + one if level else ("\\" + text if text.startswith("#") else text))
        elif k == "tbl":
            rows = [" | ".join(_cell(tc) for tc in _cells(tr)) for tr in _rows(e)]
            rows = [r for r in rows if r.replace("|", "").strip()]
            if rows:
                out.append("\n".join(("\\" + r if r.startswith("#") else r) for r in rows))
        else:
            _walk(e, out)


def text(path, limit=50 * 1024 * 1024):
    """The document's text, paragraphs separated by blank lines."""
    out = []
    _walk(_root(path, limit), out)
    return "\n\n".join(out)
