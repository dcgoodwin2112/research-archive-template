"""Shared helpers: paths, config (archive.json), record files, hashing, fetching, the saved-copy view.

PROJECT_ROOT in the environment points every tool at another tree (used by tools/test.sh).
"""
import datetime, hashlib, json, os, re, shutil, subprocess, sys
from urllib.parse import urlparse

ROOT = os.environ.get("PROJECT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))
TODAY = datetime.date.today().isoformat()


def P(*parts):
    return os.path.join(ROOT, *parts)


CONFIG, RECORDS, FACTS, MANIFEST, DB = (P("archive.json"), P("data", "sources.jsonl"), P("data", "facts.jsonl"),
                                         P("data", "captures.jsonl"), P("data", "archive.db"))
POINTS, QUESTIONS, CONFLICTS = P("data", "points.jsonl"), P("data", "questions.jsonl"), P("data", "conflicts.jsonl")
REQUIREMENTS = P("data", "requirements.jsonl")
SHEET_TEMPLATE = P("templates", "facts-sheet.md")


def _sheet():
    """The generated facts sheet: reports/facts-sheet.md, or the path in archive.json "facts_sheet"."""
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return P(*(json.load(f).get("facts_sheet") or "reports/facts-sheet.md").split("/"))
    except (OSError, ValueError):
        return P("reports", "facts-sheet.md")


SHEET = _sheet()

VERIFICATION = ("verified", "secondary", "snippet", "unreviewed")
REQUIRED = ("id", "title", "url", "publisher", "date", "sort_date", "type", "verification", "themes", "added",
            "credibility_note", "summary")
OPTIONAL = ("other_urls", "flags", "local", "link_only_reason", "batch", "checked", "modified", "captures", "same_url")
ORDER = ("id", "title", "url", "other_urls", "publisher", "date", "sort_date", "modified", "type", "verification",
         "themes", "flags", "added", "batch", "checked", "same_url", "local", "link_only_reason", "captures", "credibility_note",
         "summary")
DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
ID = re.compile(r"^[a-z0-9][a-z0-9.-]*$")


def config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def read_jsonl(path):
    if not os.path.isfile(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except ValueError as x:     # one bad line stops every tool, so say exactly where it is
                    sys.exit(f"{os.path.relpath(path, ROOT)} line {n} is not valid JSON ({x}). Fix or remove that line; "
                             "`git diff` shows what changed.")
    return rows


def write_jsonl(path, rows):
    """Written whole, then moved into place: a tool reading the file at that moment sees the old or the new, never half."""
    path = os.path.realpath(path)           # a linked file keeps its link: the file it points at is the one replaced
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        f = open(tmp, "w", encoding="utf-8")
    except OSError:                         # the directory cannot take a new file: write the file itself
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return
    try:
        with f:
            f.write(text)
    except OSError:                         # a full disk: the file itself is untouched
        os.remove(tmp)
        raise
    if os.path.exists(path):
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


_LOCKS = {}


def lock(name):
    """One writer at a time on a data file (data/cache/<name>.lock): several agents may add or review side by side.
    A second writer waits; the lock is held until the process ends. Without fcntl (Windows) nothing is locked.
    A lock that cannot be taken where fcntl exists stops the tool: writing without it could lose another writer's records."""
    if name not in _LOCKS:
        try:
            import fcntl
        except ImportError:
            _LOCKS[name] = None
            return
        try:
            os.makedirs(P("data", "cache"), exist_ok=True)
            f = open(P("data", "cache", name + ".lock"), "w")
            fcntl.flock(f, fcntl.LOCK_EX)
            _LOCKS[name] = f
        except OSError as err:
            sys.exit(f"cannot lock data/cache/{name}.lock ({err}); nothing was written")


def ordered(rec):
    """A record with keys in the standard order (one-line diffs stay stable)."""
    return {k: rec[k] for k in ORDER if k in rec} | {k: v for k, v in rec.items() if k not in ORDER}


def norm_url(u):
    return re.sub(r"^https?://(www\.)?", "", u.strip().lower()).split("#")[0].rstrip("/")


def slug(s, n=48):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")[:n].strip("-")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def origin(rec, cfg):
    """own (the archive's own measurement), a name from archive.json "origins" matched on host, or third-party.
    An origin may list except_suffixes: hosts under its suffixes that publish other people's documents."""
    if "own-measurement" in rec.get("flags", []):
        return "own"
    host = (urlparse(rec["url"]).hostname or "").lower()
    for o in cfg.get("origins", []):
        if host.endswith(tuple(o["host_suffixes"])) and not host.endswith(tuple(o.get("except_suffixes", [])) or ("\x00",)):
            return o["name"]
    return "third-party"


def is_own(rec):
    """An own dataset: the archive's own measurement, kept in a folder under sources/ (by convention own--<name>) and
    addressed by that path."""
    return not rec["url"].startswith(("http://", "https://"))


def href(rec, up=""):
    """Link target for a record from a file `up` levels below the root: its web address, or its own-dataset folder."""
    return rec["url"] if not is_own(rec) else up + rec["url"] + "README.md"


def curl_version():
    return subprocess.run(["curl", "--version"], capture_output=True, text=True).stdout.split("\n")[0].split()[1]


EXT = {"text/html": ".html", "application/xhtml+xml": ".html", "application/pdf": ".pdf", "text/plain": ".txt",
       "application/json": ".json", "text/markdown": ".md", "application/xml": ".xml", "text/xml": ".xml",
       "text/csv": ".csv"}


BLOCK = re.compile(r"captcha|verify (that )?you are (a )?human|are you a robot|request access|access denied|unusual traffic|"
                   r"flagged as (potentially )?automated|checking your browser", re.I)


def block_page(path):
    """True for an HTML page with under 3,000 characters of text that asks for a CAPTCHA or access check: a block page
    served with HTTP 200. A long page that mentions a CAPTCHA is not one."""
    with open(path, "rb") as f:
        raw = f.read(400_000).decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>", " ", raw)
    text = re.sub(r"\s+", " ", text)
    return len(text) < 3000 and bool(BLOCK.search(text))


def sniff(path):
    """The extension a file's own bytes call for, when they say: .pdf, .docx, .xlsx, .pptx or .doc; else None.
    For a copy whose address and Content-Type name no format (a download link). Nothing in the file is run."""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
            if head.startswith(b"%PDF-"):
                return ".pdf"
            if head.startswith(b"PK\x03\x04"):
                import zipfile
                try:
                    with zipfile.ZipFile(path) as z:
                        names = set(z.namelist()[:5000])
                except (zipfile.BadZipFile, OSError):
                    return None
                return next((e for part, e in (("word/document.xml", ".docx"), ("xl/workbook.xml", ".xlsx"),
                                               ("ppt/presentation.xml", ".pptx")) if part in names), None)
            if head == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":      # the old Office container: a .doc names its main stream
                f.seek(0)
                return ".doc" if "WordDocument".encode("utf-16-le") in f.read(8 * 1024 * 1024) else None
    except OSError:
        pass
    return None


def fetch(url, dest_dir, stem="page", hosts=None):
    """One GET with curl's own User-Agent, up to 5 redirects. Returns (path or None, reason if not saved).

    hosts (a list, may be empty) keeps the job on the address's own host: a redirect is followed only to that host
    or to one named in the list; any other ends the job with nothing kept. Without it, curl follows redirects anywhere.

    Nothing else is tried: a non-200 answer, a failed request, an empty body, an HTML page under 2 KB or a short page asking for a CAPTCHA (a likely block page) is
    reported as the reason and no file is kept. Response headers are saved beside the body as <stem>.hdr.
    """
    os.makedirs(dest_dir, exist_ok=True)
    body, hdr = os.path.join(dest_dir, stem + ".body"), os.path.join(dest_dir, stem + ".hdr")
    reason, target = None, url
    if hosts is None:
        p = subprocess.run(["curl", "-sS", "-L", "--max-redirs", "5", "--max-time", "60", "--proto", "=http,https",
                            "-o", body, "-D", hdr, "-w", "%{http_code}\t%{content_type}", "--", url],
                           capture_output=True, text=True)
        status, _, ctype = p.stdout.partition("\t")
    else:                                    # each hop is looked at before it is followed
        allowed = {(urlparse(url).hostname or "").lower()} | {h.lower() for h in hosts}
        for hop in range(6):
            p = subprocess.run(["curl", "-sS", "--max-time", "60", "--proto", "=http,https", "-o", body, "-D", hdr,
                                "-w", "%{http_code}\t%{content_type}\t%{redirect_url}", "--", target],
                               capture_output=True, text=True)
            status, ctype, nxt = (p.stdout.split("\t") + ["", ""])[:3]
            if p.returncode != 0 or not status.startswith("3") or not nxt:
                break
            to = (urlparse(nxt).hostname or "").lower()
            if to not in allowed:
                reason = (f"HTTP {status} on {TODAY} to curl's own User-Agent: a redirect to another host ({to}), not followed; "
                          f"--allow-host {to} permits it")
                break
            if hop == 5:
                reason = f"more than 5 redirects on {TODAY}"
                break
            target = nxt
    ctype = ctype.split(";")[0].strip().lower()
    if reason:
        pass
    elif p.returncode != 0:
        reason = f"request failed on {TODAY} ({p.stderr.strip()[:120]})"
    elif status.startswith("3"):                         # -L follows any redirect that names its address
        reason = f"HTTP {status} on {TODAY} to curl's own User-Agent: a redirect with no address to follow (no Location header)"
    elif status != "200":
        reason = f"HTTP {status} on {TODAY} to curl's own User-Agent"
    elif os.path.getsize(body) == 0:
        reason = f"HTTP 200 with an empty body on {TODAY}"
    elif ctype in ("text/html", "application/xhtml+xml", "") and os.path.getsize(body) < 2048:
        reason = f"HTTP 200 with a page under 2 KB on {TODAY} (possible block page)"
    elif ctype in ("text/html", "application/xhtml+xml", "") and block_page(body):
        reason = f"HTTP 200 with a short page asking for a CAPTCHA or access check on {TODAY} (block page)"
    if reason:
        for f in (body, hdr):
            if os.path.exists(f):
                os.remove(f)
        if not os.listdir(dest_dir):
            os.rmdir(dest_dir)
        return None, reason
    ext = EXT.get(ctype)
    if not ext and re.fullmatch(r"application/[\w.-]+\+(json|xml)", ctype):     # application/hal+json, application/atom+xml
        ext = "." + ctype.rsplit("+", 1)[1]
    if not ext:
        e = os.path.splitext(urlparse(url).path)[1].lower()
        ext = e if re.fullmatch(r"\.[a-z0-9]{1,5}", e) else ".bin"
    if ext == ".bin":                        # a download link: neither the address nor the server names the format
        ext = sniff(body) or ".bin"
    final = os.path.join(dest_dir, stem + ext)
    os.replace(body, final)
    with open(hdr, "rb") as f:               # cookies identify a session, not the page: never keep them
        kept = [l for l in f if not l.lower().startswith((b"set-cookie:", b"cookie:"))]
    with open(hdr, "wb") as f:
        f.writelines(kept)
    return final, None


GENERIC = {"view", "index", "home", "default", "page", "pdf", "html", "document", "download", "detail", "details",
           "show", "item", "article", "content", "main"}


def make_id(url):
    """A readable id from a URL: host label plus the last path segment, widened when that segment says nothing
    (a number, a very short or generic word): the segment before it is added, or the first query value."""
    u = urlparse(url)
    host = (u.hostname or "").removeprefix("www.").split(".")[0]
    segs = [os.path.splitext(s)[0] for s in u.path.split("/") if s]
    tail = segs[-1:] or ["home"]
    if tail[0].isdigit() or len(tail[0]) < 4 or tail[0].lower() in GENERIC:
        if len(segs) > 1:
            tail = segs[-2:]
        if u.query:
            tail.append(u.query.split("&")[0].split("=")[-1].split(":")[-1][-32:])
    return slug(host + "-" + "-".join(tail), 48)


SCRIPTS = (".py", ".pyc", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".php", ".ps1", ".bat", ".cmd",
           ".exe", ".dll", ".so", ".dylib", ".jar", ".app", ".scpt", ".vbs", ".wasm")


HOW_HAND = "saved by hand; not fetched by this tool"
HOW_AGENT = "saved from a browser an agent drove; not fetched by this tool"


def how_saved(agent_browser):
    """The label on a copy no request of the tools fetched: a person's own save, or a browser an agent drove."""
    return HOW_AGENT if agent_browser else HOW_HAND


def copy_in(src, dest_dir, stem="page"):
    """Copy a file a person saved by hand into a source directory (bytes only; nothing in it is run)."""
    e = os.path.splitext(src)[1].lower()
    ext = e if re.fullmatch(r"\.[a-z0-9]{1,5}", e) else ".bin"
    if ext in SCRIPTS:
        sys.exit(f"{src} is a script or program ({ext}); those are kept out of sources/. Save the page or document itself.")
    if ext in (".hdr", ".body"):            # names the fetch uses for response headers and refused bodies
        ext = ".bin"
    made = not os.path.isdir(dest_dir)
    try:
        if os.path.getsize(src) == 0:
            sys.exit(f"{src} is empty")
        os.makedirs(dest_dir, exist_ok=True)
        final = os.path.join(dest_dir, stem + ext)
        with open(src, "rb") as a, open(final, "wb") as b:
            for chunk in iter(lambda: a.read(1 << 20), b""):
                b.write(chunk)
    except OSError as x:
        if made and os.path.isdir(dest_dir):
            shutil.rmtree(dest_dir, ignore_errors=True)
        sys.exit(f"could not copy {src}: {x.strerror or x}")
    return final


class Saved:
    """Saved copies under sources/: from disk when a source directory is present, from data/captures.jsonl when
    it is not (a fresh clone has only the directories kept in git), so checks and builds give the same result."""

    def __init__(self):
        self.man = {e["path"]: e for e in read_jsonl(MANIFEST)}

    @staticmethod
    def top(rel):
        parts = rel.split("/")
        return parts[1] if len(parts) > 1 and parts[0] == "sources" else None

    def downloaded(self, rel):
        return os.path.isdir(P("sources", self.top(rel) or ""))

    def isfile(self, rel):
        return os.path.isfile(P(rel)) if self.downloaded(rel) else rel in self.man

    def isdir(self, rel):
        if self.downloaded(rel):
            return os.path.isdir(P(rel))
        pre = rel.rstrip("/") + "/"
        return any(p.startswith(pre) for p in self.man)

    def exists(self, rel):
        return self.isdir(rel) if rel.endswith("/") else self.isfile(rel)

    def files(self, rel):
        """Files a record's local path covers: the file itself, or every file under a directory."""
        if not rel.endswith("/"):
            return [rel] if self.isfile(rel) else []
        if self.downloaded(rel):
            return sorted(os.path.relpath(os.path.join(d, f), ROOT) for d, _, ff in os.walk(P(rel)) for f in ff
                          if f != ".DS_Store")
        return sorted(p for p in self.man if p.startswith(rel))


def evidence(quote, computed_from=""):
    """A point's evidence as it reads in a list: the source's words in quotation marks, or, for a figure worked out
    from a data file (tools/points.py compute), the result and the file it came from."""
    return f"(computed from {computed_from}: {quote})" if computed_from else f'"{quote}"'


def data_names(p):
    """File names behind a computed point (a row of data/points.jsonl); "" for a quoted point."""
    return ", ".join(os.path.basename(i["path"]) for i in (p.get("compute") or {}).get("inputs", []))


def linked_files(recs, saved=None):
    """{relative path: stated fetch date or None} for every file in a source directory a record links to."""
    saved = saved or Saved()
    out = {}
    for r in recs:
        stated = {c["path"]: c.get("fetched") for c in r.get("captures", [])}
        paths = [i["path"] for i in r.get("local", [])] + list(stated)
        for d in sorted({"sources/" + saved.top(p) + "/" for p in paths if saved.top(p)}):
            for f in saved.files(d):
                out.setdefault(f, stated.get(f))
    return out
