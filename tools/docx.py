#!/usr/bin/env python3
"""Read the text of a .docx document with the standard library only. A library for tools/extract_text.py.

What comes back is the main document's paragraphs and tables in order: a paragraph styled Title or Heading N becomes
a Markdown heading, a table row one line with its cells joined by " | ". Text marked as deleted (tracked changes)
is left out; inserted text is kept.
The file is data: its XML is parsed, never run. A part with a DTD or an entity declaration is refused (none belongs
in a .docx; they are how XML bombs are built), and so is a part larger than the size limit.
Not read: headers, footers, footnotes, comments, text boxes, embedded files, .doc (the old binary format),
password-protected files.
"""
import re, zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
STRICT = "{http://purl.oclc.org/ooxml/wordprocessingml/main}"
PART = "word/document.xml"
HEADING = re.compile(r"heading\s*([1-6])$", re.I)


class Unreadable(ValueError):
    """The document cannot be read; the message is written for the person at the keyboard."""


def _local(tag):
    return tag.rsplit("}", 1)[-1] if tag.startswith((W, STRICT)) else ""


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
        raw = z.read(PART)
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise Unreadable(f"the part {PART} declares a DTD or an entity, which no .docx needs; not read")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as x:
        raise Unreadable(f"the part {PART} is not well-formed XML ({x})")


def _para(p):
    """(heading level or 0, text) of one paragraph."""
    level, out = 0, []
    for e in p.iter():
        k = _local(e.tag)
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
    return level, "".join(out).strip()


def _walk(node, out):
    for e in node:
        k = _local(e.tag)
        if k == "p":
            level, text = _para(e)
            if text:
                one = " ".join(text.split())
                out.append("#" * level + " " + one if level else ("\\" + text if text.startswith("#") else text))
        elif k == "tbl":
            rows = []
            for tr in e.iter():
                if _local(tr.tag) != "tr":
                    continue
                cells = [" ".join(" ".join(_para(p)[1].split()) for p in tc.iter() if _local(p.tag) == "p").strip()
                         for tc in tr if _local(tc.tag) == "tc"]
                if any(cells):
                    rows.append(" | ".join(cells))
            if rows:
                out.append("\n".join(("\\" + r if r.startswith("#") else r) for r in rows))
        else:
            _walk(e, out)


def text(path, limit=50 * 1024 * 1024):
    """The document's text, paragraphs separated by blank lines."""
    out = []
    _walk(_root(path, limit), out)
    return "\n\n".join(out)
