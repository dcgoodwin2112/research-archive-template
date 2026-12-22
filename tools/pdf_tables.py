"""Tables in PDF pages, read row by row. Imported by tools/extract_text.py; works on text and positions, runs nothing.

`pdftotext` gives a table's cells column by column or interleaved. `pdftotext -bbox-layout` gives the same characters in
the same order with each word's position; from the positions this module finds tables and writes each row on one line with
" | " between cells. extract_text.py puts them after the page, whose own text stays as it was: stored quotations rest on it.

A table is a run of printed lines that share one or more vertical gutters no word crosses, with three rows or more. Its
rows are told apart by the extra space between them: more than the space between the lines of one cell. With even
spacing, each printed line is a row, but only when the lines do not look wrapped (the next line's first word would have
fitted). A page gives no table when its rows cannot be told apart, and none for columns of prose (they wrap, and share no
rows), lists (a first column of bullets or numbers is not a column) and the scattered labels of a chart.
"""
import html
import re
from statistics import median

MIN_ROWS = 3                 # rows with two cells or more; two alone are often addresses or signatures side by side
MAX_CELL_LINES = 12          # a longer cell is more likely a column of prose
SLACK = 0.3                  # points: rounding in the positions of evenly spaced lines
_WORD = re.compile(r'<word xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="([-\d.]+)">(.*?)</word>', re.S)
_LETTERS = re.compile(r"[^\W\d_]{2}")
_BULLET_START = re.compile(r"[•·●○◦▪■□➢\uf0b7\uf0a7–—-]\s*\S|o ")
_BULLET = re.compile(r"[•·●○◦▪■□➢\uf0b7\uf0a7o]|[(\[]?(\d{1,3}|[A-Za-z]|[ivxIVX]{1,5})[.)\]]")


class Word:
    __slots__ = ("x0", "y0", "x1", "y1", "text", "glued", "n")


def _page_words(xml, raw):
    """The page's words with their text as `raw` prints it, or None when the two hold different characters."""
    at = [i for i, ch in enumerate(raw) if not ch.isspace()]
    words, pos = [], 0
    for m in _WORD.finditer(xml):
        chars = "".join(html.unescape(m[5]).split())
        if not chars:
            continue
        w = Word()
        w.x0, w.y0, w.x1, w.y1 = (float(m[i]) for i in range(1, 5))
        end = pos + len(chars)
        if end > len(at) or "".join(raw[i] for i in at[pos:end]) != chars:
            return None
        w.n, w.text = len(words), raw[at[pos]:at[end - 1] + 1]
        w.glued = pos > 0 and at[pos] == at[pos - 1] + 1        # no space before it in the text: "experts." + "4"
        words.append(w)
        pos = end
    return words if pos == len(at) else None


def _lines(words, h):
    """Printed lines, top to bottom, each a list of words from left to right."""
    big = [w for w in words if w.y1 - w.y0 >= 0.75 * h]
    small = [w for w in words if w.y1 - w.y0 < 0.75 * h]        # a footnote mark belongs to the line it touches
    lines, mids = [], []
    for w in sorted(big, key=lambda w: w.y0 + w.y1):
        mid = (w.y0 + w.y1) / 2
        if lines and mid - mids[-1] < 0.3 * h:
            lines[-1].append(w)
        else:
            lines.append([w])
            mids.append(mid)
    own = {}
    for w in small:
        mid = (w.y0 + w.y1) / 2
        near = min(range(len(mids)), key=lambda i: abs(mids[i] - mid), default=None)
        if near is not None and abs(mids[near] - mid) < 0.5 * h:
            lines[near].append(w)
        else:
            own.setdefault(round(mid / (0.3 * h)), []).append(w)
    lines += own.values()
    lines.sort(key=lambda l: median((w.y0 + w.y1) / 2 for w in l))
    return [sorted(l, key=lambda w: w.x0) for l in lines]


def _edges(line, h):
    """(top, bottom) of a line's full-size words."""
    tall = [w for w in line if w.y1 - w.y0 >= 0.75 * h] or line
    return min(w.y0 for w in tall), max(w.y1 for w in tall)


def _gaps(line):
    out, right = [], line[0].x1
    for w in line[1:]:
        if w.x0 > right:
            out.append((right, w.x0))
        right = max(right, w.x1)
    return out


def _cover(spans):
    """Overlapping spans joined, from left to right."""
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _gutters(cover, wide, h):
    """Vertical strips no word enters, with a wide gap over them on two lines or more."""
    free = [(a[1], b[0]) for a, b in zip(cover, cover[1:]) if b[0] - a[1] >= 0.4 * h]
    return [f for f in free if sum(1 for a, b in wide if a <= f[0] + 0.1 and b >= f[1] - 0.1) >= 2]


def _region(lines, tops, i, h):
    """The end of the longest run of lines from i that keeps its gutters, and those gutters."""
    gaps = _gaps(lines[i])
    if not any(b - a >= h for a, b in gaps):
        return i, []
    j, gutters = i + 1, []
    cover, wide, bottom = _cover((w.x0, w.x1) for w in lines[i]), [g for g in gaps if g[1] - g[0] >= 0.6 * h], tops[i][1]
    while j < len(lines):
        gaps = _gaps(lines[j])
        if tops[j][0] - bottom > (4 if any(b - a >= h for a, b in gaps) else 2) * h:
            break
        cover = _cover(cover + [(w.x0, w.x1) for w in lines[j]])
        wide = wide + [g for g in gaps if g[1] - g[0] >= 0.6 * h]
        now = _gutters(cover, wide, h)
        if len(cover) == 1 or (j - i >= 2 and (not now or len(now) < len(gutters))):
            break
        gutters, bottom = now, max(bottom, tops[j][1])
        j += 1
    return j, gutters


def _cells(line, cuts):
    row = [[] for _ in range(len(cuts) + 1)]
    for w in line:
        row[sum(1 for c in cuts if w.x0 >= c)].append(w)
    return row


def _text(words):
    out = ""
    for k, w in enumerate(words):
        joined = k and w.glued and words[k - 1].n == w.n - 1
        out += ("" if not k or joined else " ") + w.text
    return out


def _counts(texts):
    """Whether these are numbers rising by one down the page: a bill's margin numbers, a list's."""
    n = [int(t) for t in texts if re.fullmatch(r"\d{1,4}", t)]
    return len(n) == len(texts) > 1 and sum(1 for a, b in zip(n, n[1:]) if b == a + 1) >= 0.8 * (len(n) - 1)


def _figure(text):
    """A number, a date in digits, a dash or a tick: not words, so not a line of wrapped text."""
    return not _LETTERS.search(text.replace("N/A", "").replace("n/a", ""))


def _runs_on(a, b, limit):
    """Whether line b continues line a in a column that ends at `limit`: its first word would not have fitted after a."""
    if _figure(_text(a)) or _figure(_text(b)):
        return False
    return max(w.x1 for w in a) + 0.2 * (b[0].y1 - b[0].y0) + b[0].x1 - b[0].x0 > limit


def _wraps(rows, c, limit):
    """(pairs of lines that follow each other in column c, how many of them read as one wrapped text)."""
    cells = [r[c] for r in rows if r[c]]
    return max(len(cells) - 1, 0), sum(_runs_on(a, b, limit) for a, b in zip(cells, cells[1:]))


def _groups(tops, usual):
    """Line numbers in groups, split where the space between two lines is more than `usual`."""
    groups = [[0]]
    for i in range(1, len(tops)):
        above, below = max(t[1] for t in tops[:i]), min(t[0] for t in tops[i:i + 3])
        # a heading row in another font has another height, and the space after it is that much smaller
        taller = [t[1] - t[0] for t in (tops[i - 1], tops[i])]
        if below - above > usual + (SLACK if abs(taller[0] - taller[1]) < 0.2 else 0.1):
            groups.append([])
        groups[-1].append(i)
    return groups


def _table(lines, tops, gutters, h):
    """Rows of a run of lines, as (first line, last line, the words of each cell); None when it is not a table, or unsure."""
    cuts = [(a + b) / 2 for a, b in gutters]
    grid = [_cells(l, cuts) for l in lines]
    c = 0
    while c < len(cuts):                                         # a bullet or list number belongs to the text after it
        texts = [_text(r[c]) for r in grid if r[c]]
        after = [_text(r[c + 1]) for r in grid if r[c] and r[c + 1]]
        if (c == 0 and _counts(texts)) or (sum(bool(_BULLET.fullmatch(t)) for t in texts) >= 0.5 * len(texts)
                                           and sum(map(_figure, after)) < 0.5 * len(after)):
            grid = [r[:c] + [r[c] + r[c + 1]] + r[c + 2:] for r in grid]
            del cuts[c]
        else:
            c += 1
    if not cuts:
        return None
    if any(b.x0 < a.x1 - 0.2 * h for r in grid for cell in r for a, b in zip(cell, cell[1:])):
        return None                                              # words printed over each other: the lines are misread
    limit = [max((w.x1 for r in grid for w in r[c]), default=0) for c in range(len(cuts) + 1)]
    inner = []                                                   # space between lines that follow each other in one column
    wrapped = []                                                 # the same, where the second line reads on from the first
    for c in range(len(cuts) + 1):
        own = [(r[c], _edges(r[c], h)) for r in grid if r[c]]
        inner += [b[0] - a[1] for (_, a), (_, b) in zip(own, own[1:])]
        wrapped += [b[0] - a[1] for (v, a), (w, b) in zip(own, own[1:]) if w[0].text[0].islower() and _runs_on(v, w, limit[c])]
    inner.sort()
    if not inner:
        return None
    usual = next((a for a, b in zip(inner, inner[1:]) if b - a <= SLACK), inner[0])
    groups = _groups(tops, usual)
    if len(groups) == 1 and wrapped:                             # few cells of two lines: their spacing is the exception
        groups = _groups(tops, min(wrapped))
    rows = []                                                    # (first line, last line, cells)
    for g in groups:
        part = [grid[i] for i in g]
        fit = [_wraps(part, c, limit[c]) for c in range(len(cuts) + 1)]
        many = [(p, w) for p, w in fit if p]
        figures = max(sum(1 for r in part if r[c] and _figure(_text(r[c]))) for c in range(len(cuts) + 1))
        if figures >= 2 and sum(1 for r in part if sum(map(bool, r)) >= 2) < 0.6 * len(part):
            return None                                          # figures that would share a cell, and no telling whose they are
        if figures >= 2 or (len(many) >= 2 and all(w <= 0.4 * p for p, w in many)):
            rows += [(i, i, grid[i]) for i in g]
            continue
        if len(groups) == 1 or max(p for p, _ in fit) >= MAX_CELL_LINES:
            return None
        rows.append((g[0], g[-1], [[w for r in part for w in r[c]] for c in range(len(cuts) + 1)]))
    filled = lambda r: sum(1 for cell in r[2] if cell)
    if sum(1 for r in rows if filled(r) >= 2) < max(MIN_ROWS, 0.5 * len(rows)):
        return None
    if sum(filled(r) for r in rows) < 0.5 * len(rows) * (len(cuts) + 1):
        return None                                              # mostly empty: the labels of a chart
    broken = 0                                                   # cells cut in two: columns of prose, or rows misjudged
    for r, below in zip(rows, rows[1:]):
        for c in range(len(cuts) + 1):
            a, b = grid[r[1]][c], grid[below[0]][c]
            broken += bool(a and b and b[0].text[0].islower() and (_runs_on(a, b, limit[c]) or len(a) > 3 and a[-1].text[-1] not in ".;:"))
    if broken > 0.1 * len(rows):
        return None
    texts = [_text(cell) for r in rows for cell in r[2] if cell]
    if sum(1 for t in texts if _figure(t) or re.search(r"[^\W\d_]{3}", t)) < 0.8 * len(texts):
        return None                                              # pieces of words: labels set at an angle
    listed = [[bool(_BULLET_START.match(_text(r[2][c]))) for r in rows if r[2][c]] for c in range(len(cuts) + 1)]
    if all(sum(l) > 0.5 * len(l) for l in listed if l):          # lists printed side by side
        return None
    while filled(rows[0]) < 2:
        rows.pop(0)
    while filled(rows[-1]) < 2:
        rows.pop()
    return rows


def _margin(lines):
    """Whether numbers run down the left margin, as in a bill or draft: ten or more, rising by one, first on their lines."""
    first = [l[0].text for l in lines if re.fullmatch(r"\d{1,4}", l[0].text)]
    return len(first) >= 10 and _counts(first)


def page_tables(raw, xml):
    """(tables, whether the page's lines are numbered in the margin); a table is a list of rows, a row a list of cell texts."""
    words = _page_words(xml, raw)
    if not words or len(words) < 6:
        return [], False
    h = median(w.y1 - w.y0 for w in words)
    if h <= 0:
        return [], False
    lines = _lines([w for w in words if w.y1 - w.y0 < 3 * h or w.x1 - w.x0 > w.y1 - w.y0], h)      # not text set sideways
    tops = [_edges(l, h) for l in lines]
    found, i = [], 0
    while i < len(lines) - 1:
        j, gutters = _region(lines, tops, i, h)
        rows = _table(lines[i:j], tops[i:j], gutters, h) if j - i >= MIN_ROWS else None
        if rows:
            found.append([[_text(c) for c in r[2]] for r in rows])
            i += rows[-1][1] + 1
        else:
            i += 1
    return found, _margin(lines)


def tables(raw, xml):
    """{page number: its tables as text, one row a line}. In `raw` a form feed ends a page; in `xml` a page is a <page>."""
    pages, boxes = raw.split("\x0c"), xml.split("<page ")[1:]
    if len(boxes) not in (len(pages), len(pages) - 1):
        return {}
    got = [page_tables(p, b) for p, b in zip(pages, boxes)]
    if sum(1 for _, m in got if m) >= max(2, 0.3 * len(got)):       # a line-numbered bill or draft: numbers beside prose
        got = [([] if m else t, m) for t, m in got]
    return {n: "\n\n".join("\n".join(" | ".join(r) for r in t) for t in ts) for n, (ts, _) in enumerate(got, 1) if ts}
