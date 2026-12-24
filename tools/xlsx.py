#!/usr/bin/env python3
"""Read a sheet of an .xlsx workbook as rows, with the standard library only. A library for tools/tables.py.

What comes back is what the file stores, not what Excel displays:
- A date or time is the serial number Excel keeps (days since 1899-12-30); a percentage is its fraction (0.125 for
  12.5%); a number is not rounded to its display format. Say so when you state such a figure.
- A formula cell gives its last saved result, or NULL when the file holds none.
- A merged range has its value in the top-left cell only; the rest are empty.
- Hidden rows, columns and sheets are read like any other.
The file is data: its XML is parsed, never run. A workbook part with a DTD or an entity declaration is refused
(none belongs in an .xlsx; they are how XML bombs are built), and so is a part larger than the size limit.
Not read: .xls (the old binary format), .xlsb, password-protected files, charts, comments, styles.
"""
import re, zipfile
import xml.etree.ElementTree as ET

REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
STRICT_REL = "{http://purl.oclc.org/ooxml/officeDocument/relationships}id"
INT, CELL = re.compile(r"-?\d+"), re.compile(r"([A-Z]+)(\d+)")
WIDEST = 1500        # columns


class Unreadable(ValueError):
    """The workbook cannot be read as a table; the message is written for the person at the keyboard."""


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _part(z, name, limit):
    try:
        info = z.getinfo(name)
    except KeyError:
        raise Unreadable(f"the workbook has no part {name}")
    if info.file_size > limit:
        raise Unreadable(f"the workbook part {name} is larger than {limit // (1024 * 1024)} MB unpacked")
    try:
        raw = z.read(name)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, ValueError) as x:
        raise Unreadable(f"the workbook part {name} cannot be read from the file ({type(x).__name__}: {x})")     # damaged, encrypted or oddly compressed
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in raw[:200]:
        raise Unreadable(f"the workbook part {name} is not UTF-8 text; not read")
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise Unreadable(f"the workbook part {name} declares a DTD or an entity, which no .xlsx needs; not read")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as x:
        raise Unreadable(f"the workbook part {name} is not well-formed XML ({x})")


def _open(path):
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as x:
        raise Unreadable(f"not an .xlsx workbook ({x}); the old .xls format and protected files are not read")


def _sheets(z, limit):
    """[(name, part path)] in workbook order."""
    book = _part(z, "xl/workbook.xml", limit)
    rels = {r.get("Id"): r.get("Target") for r in _part(z, "xl/_rels/workbook.xml.rels", limit)}
    out = []
    for s in book.iter():
        if _local(s.tag) == "sheet":
            target = rels.get(s.get(REL) or s.get(STRICT_REL), "")
            if target:
                out.append((s.get("name", ""), target.lstrip("/") if target.startswith("/") else "xl/" + target))
    if not out:
        raise Unreadable("the workbook lists no sheets")
    return out


def sheets(path, limit=50 * 1024 * 1024):
    """Names of the workbook's sheets, in order."""
    with _open(path) as z:
        return [name for name, _ in _sheets(z, limit)]


def _strings(z, limit):
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    return [_text(si) for si in _part(z, "xl/sharedStrings.xml", limit) if _local(si.tag) == "si"]


def _text(item):
    """Text of a string item: its own <t>, or the <t> of each rich-text run; phonetic guides (rPh) are left out."""
    out = []
    for child in item:
        tag = _local(child.tag)
        if tag == "t":
            out.append(child.text or "")
        elif tag == "r":
            out += [t.text or "" for t in child if _local(t.tag) == "t"]
    return "".join(out)


def _column(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _value(c, strings):
    kind = c.get("t", "n")
    v = next((x.text for x in c if _local(x.tag) == "v"), None)
    if kind == "inlineStr":
        return "".join(_text(i) for i in c if _local(i.tag) == "is") or None
    if v is None or v == "":
        return None
    if kind == "s":
        try:
            return strings[int(v)] or None
        except (ValueError, IndexError):
            raise Unreadable("a cell points at a shared string the workbook does not hold")
    if kind == "b":
        return 1 if v.strip() == "1" else 0
    if kind in ("str", "e", "d"):               # a formula's text result, an error such as #N/A, an ISO date
        return v
    if INT.fullmatch(v) and abs(int(v)) < 2 ** 63:
        return int(v)
    try:
        return float(v)
    except ValueError:
        return v


def read(path, sheet=None, header_row=1, limit=50 * 1024 * 1024, max_rows=1_000_000):
    """(header, rows, sheet name, all sheet names). sheet is a name (case aside) or a 1-based position; the first
    sheet when not given. header_row is the 1-based row that holds the column names; rows above it are skipped."""
    with _open(path) as z:
        all_sheets = _sheets(z, limit)
        names = [n for n, _ in all_sheets]
        if sheet in (None, ""):
            name, part = all_sheets[0]
        elif str(sheet).isdigit() and 1 <= int(sheet) <= len(all_sheets) and str(sheet) not in names:
            name, part = all_sheets[int(sheet) - 1]
        else:
            hit = [s for s in all_sheets if s[0].lower() == str(sheet).lower()]
            if not hit:
                raise Unreadable(f"no sheet {sheet!r}; the workbook has: {', '.join(names)}")
            name, part = hit[0]
        strings = _strings(z, limit)
        grid, width, last = {}, 0, 0
        for row in _part(z, part, limit).iter():
            if _local(row.tag) != "row":
                continue
            last += 1
            try:
                r = int(row.get("r") or last)
            except ValueError:
                raise Unreadable(f"a row is numbered {row.get('r')!r}, which is not a whole number")
            last = r
            cells, col = {}, -1
            for c in row:
                if _local(c.tag) != "c":
                    continue
                m = CELL.fullmatch(c.get("r") or "")
                col = _column(m.group(1)) if m else col + 1
                v = _value(c, strings)
                if v is not None:
                    if col >= WIDEST:           # refused here, before a far-off cell makes every row that wide
                        raise Unreadable(f"a cell is in column {col + 1:,}; more than {WIDEST:,} columns is not a table these tools load")
                    cells[col] = v
            if cells:
                grid[r] = cells
                width = max(width, max(cells) + 1)
                if len(grid) > max_rows + header_row:
                    raise Unreadable(f"the sheet has more than {max_rows:,} rows")
    if header_row not in grid:
        others = [n for n in names if n != name]
        raise Unreadable(f"row {header_row} of sheet {name!r} is empty: give the row that holds the column names with --header-row"
                         + (f", or another sheet with --at (the workbook also has: {', '.join(others)})" if others else ""))
    header = [str(grid[header_row].get(i, "")) for i in range(width)]
    rows = [[grid[r].get(i) for i in range(width)] for r in sorted(grid) if r > header_row]
    return header, rows, name, names
