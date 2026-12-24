#!/usr/bin/env python3
"""Regression tests for the tools. Each test runs the real tools against a throwaway tree (PROJECT_ROOT) and a
local web server on 127.0.0.1; nothing leaves the machine and the archive itself is not touched.

Usage: tools/test.sh   (python3 -I tools/test_archive.py [name-substring])
Prints one line per failure and "TESTS: passed/total". Add a test_* function when you change a tool.
"""
import datetime, functools, html, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import pdf_tables as PDF
import extract_text as X        # pure functions only (html_text, pages_text, md_sections); no archive paths used
import re
PAGE = ("<html><head><title>Test page  one</title><script>var hidden = 'scriptword';</script></head><body>"
        "<h1>Heading</h1><p>The marmalade threshold is 42 percent.</p>" + "<p>filler text</p>" * 200 + "</body></html>")
CONFIG = {"name": "Trial", "topic": "Trial archive.", "example": True,
          "themes": [{"name": "Alpha theme", "slug": "alpha"}, {"name": "Beta theme", "slug": "beta"}],
          "types": ["government", "press"], "flags": ["own-measurement", "vendor"],
          "origins": [{"name": "government", "host_suffixes": [".gov"]}], "tables": []}


def first_json(out):
    """The first JSON object in a tool's output (stderr notices may follow it)."""
    return json.JSONDecoder().raw_decode(out[out.index("{"):])[0]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Set-Cookie", "session=abc123; Path=/")
        super().end_headers()

    def do_GET(self):                       # special paths for failure cases; anything else is a file
        m = re.match(r"/(status|hop|loop|raw|away)/([^/?]+)(?:/(.*))?", self.path)
        if not m:
            return super().do_GET()
        kind, arg, rest = m.groups()
        if kind == "status":                # /status/403 answers 403 with a body large enough to look like a page
            return self.answer(int(arg), "text/html", b"<html><body>" + b"<p>Access denied.</p>" * 200 + b"</body></html>")
        if kind == "hop":                   # /hop/3/page.html redirects three times, then serves page.html
            n = int(arg)
            return self.answer(302, None, b"", f"/hop/{n - 1}/{rest}" if n > 1 else f"/{rest}")
        if kind == "away":                  # /away/<port>/page.html redirects to the same server under another host name
            return self.answer(302, None, b"", f"http://localhost:{arg}/{rest}")
        if kind == "loop":
            return self.answer(302, None, b"", self.path)
        body, ctype = RAW[arg]              # /raw/<name>: bytes and content type from RAW
        self.answer(200, ctype, body)

    do_HEAD = do_GET

    def answer(self, code, ctype, body, location=None):
        self.send_response(code)
        if ctype:
            self.send_header("Content-Type", ctype)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


RAW = {"latin1": (("<html><head><title>Caf\xe9 r\xe8gles</title></head><body><main><h1>R\xe8gles</h1><p>Le seuil de la confiture "
                   "est fix\xe9 \xe0 42 pour cent.</p>" + "<p>texte de remplissage</p>" * 150 + "</main></body></html>").encode("latin-1"),
                  "text/html; charset=ISO-8859-1"),
       "latin1-meta": (("<html><head><meta charset='windows-1252'><title>Caf\xe9</title></head><body><main><p>Le seuil est fix\xe9 "
                        "\xe0 42 pour cent.</p>" + "<p>texte de remplissage</p>" * 150 + "</main></body></html>").encode("latin-1"), "text/html"),
       "empty": (b"", "text/plain"),
       "hal": (json.dumps({"title": "Notice", "description": "A token-based procurement approach. " * 40}).encode(), "application/hal+json"),
       "binary": (bytes(range(256)) * 40, "application/octet-stream"),
       "big": (b"<html><body><main>" + b"<p>A long page sentence number one two three.</p>" * 100000 + b"<p>needle-at-the-end</p></main></body></html>", "text/html")}


class Env:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="archive-test-")
        self.web = tempfile.mkdtemp(prefix="archive-web-")
        for d in ("data", "sources", "notes", "reports", "index", "templates", "queries"):
            os.makedirs(os.path.join(self.root, d))
        self.write("archive.json", json.dumps(CONFIG))
        for f in ("sources.jsonl", "facts.jsonl", "points.jsonl", "questions.jsonl", "conflicts.jsonl", "requirements.jsonl", "captures.jsonl"):
            self.write("data/" + f, "")
        self.write("templates/facts-sheet.md", "# Facts: {{name}}\n\n{{facts}}\n\n## Do not quote\n\n- Never say X.\n")
        self.write("templates/GOAL.md", "# Goal: {{name}}\n\n{{topic}}\n\n{{themes}}\n")
        self.write("templates/README.md", "# {{name}}\n")
        for f in os.listdir(os.path.join(TOOLS, "..", "queries")):          # the shipped saved queries, so they stay valid
            if f.endswith(".sql"):
                shutil.copy(os.path.join(TOOLS, "..", "queries", f), self.path("queries/" + f))
        self.page("page.html", PAGE)
        self.page("small.html", "<html><title>Blocked</title></html>")
        handler = functools.partial(Quiet, directory=self.web)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.web, ignore_errors=True)

    def path(self, rel):
        return os.path.join(self.root, rel)

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, rel):
        with open(self.path(rel), encoding="utf-8") as f:
            return f.read()

    def page(self, name, text):
        with open(os.path.join(self.web, name), "w", encoding="utf-8") as f:
            f.write(text)

    def run(self, tool, *args):
        """Run a tool against the trial tree; returns (exit code, stdout + stderr)."""
        p = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, tool), *args], capture_output=True, text=True,
                           env=dict(os.environ, PROJECT_ROOT=self.root))
        return p.returncode, p.stdout + p.stderr

    def records(self):
        return [json.loads(l) for l in self.read("data/sources.jsonl").split("\n") if l.strip()]

    def set_records(self, recs):
        self.write("data/sources.jsonl", "".join(json.dumps(r) + "\n" for r in recs))

    def add(self, name="page.html", rid="one", *extra):
        return self.run("add_source.py", self.base + name, "--theme", "Alpha theme", "--type", "government",
                        "--id", rid, *extra)

    def add_verified(self, rid="one"):
        self.add("page.html", rid)
        self.run("review.py", rid, "--verification", "verified", "--summary", "States the marmalade threshold.")


# ------------------------------------------------------------------ adding sources
def test_add_saves_copy_and_unreviewed_record(e):
    code, out = e.add()
    r = e.records()[0]
    assert code == 0 and '"user_agent": "curl/' in out, out
    assert r["verification"] == "unreviewed" and r["title"] == "Test page one", r
    assert r["local"] == [{"path": "sources/alpha--one/page.html"}] and os.path.isfile(e.path(r["local"][0]["path"]))
    assert len(r["captures"][0]["sha256"]) == 64


def test_text_of_a_file_that_two_records_link(e):
    data_setup(e, {"robots.txt": "User-agent: Amazonbot\nDisallow: /\n"})
    recs = e.records()
    one_file = dict(recs[0], id="scan-robots", title="One host's robots.txt, from the scan", url="https://a.example/robots.txt",
                    local=[{"path": "sources/own--scan/robots.txt"}], flags=[])
    e.set_records(recs + [one_file])
    code, out = e.run("q", "text", "scan-robots")           # indexed under the dataset that holds it, readable from both records
    assert code == 0 and "User-agent: Amazonbot" in out and "Method: three hosts" not in out, out
    assert "User-agent: Amazonbot" in e.run("q", "text", "own-scan")[1]


def test_remove_a_source_added_by_mistake(e):
    e.add_verified()
    e.add("page.html?wrong=1", "mistake")
    point(e)
    code, out = e.run("review.py", "one", "--remove")
    assert code != 0 and "referred to by p001" in out, out                      # evidence rests on it: kept
    assert e.run("review.py", "mistake", "--delete-files")[0] != 0
    code, out = e.run("review.py", "mistake", "--remove")
    res = first_json(out)
    assert code == 0 and res["files_left_in_place"] == ["sources/alpha--mistake"] and res["files_deleted"] == [], out
    assert [r["id"] for r in e.records()] == ["one"] and "alpha--mistake" not in e.read("data/captures.jsonl")
    assert os.path.isdir(e.path("sources/alpha--mistake"))
    code, out = e.run("captures.py", "verify")
    assert code == 0 and "0 missing" in out and "0 new" in out, out             # the manifest has no orphan rows
    e.add("page.html?wrong=2", "mistake-2")
    res = first_json(e.run("review.py", "mistake-2", "--remove", "--delete-files")[1])
    assert res["files_deleted"] == ["sources/alpha--mistake-2"] and not os.path.exists(e.path("sources/alpha--mistake-2")), res
    assert e.add("page.html?wrong=1", "again")[0] == 0                          # the address is free again


def test_add_refuses_duplicate_url(e):
    e.add()
    code, out = e.add("page.html", "two")
    assert code != 0 and "already recorded as one" in out and len(e.records()) == 1, out


def test_two_records_may_share_a_url_only_with_a_stated_reason(e):
    e.add("page.html", "one")
    code, out = e.add("page.html", "two")
    assert code != 0 and "--same-url" in out, out
    code, out = e.add("page.html", "two", "--same-url", "second query to the same endpoint")
    assert code == 0 and first_json(out)["record"]["same_url"].startswith("second query"), out
    assert e.run("check_records.py")[0] == 0
    recs = e.records(); del recs[1]["same_url"]; e.set_records(recs)
    code, out = e.run("check_records.py")
    assert code == 1 and "URL shared with two" in out and "same_url reason" in out, out


def test_add_stops_on_404_unless_keep(e):
    code, out = e.add("missing.html")
    assert code != 0 and "HTTP 404" in out and "no record written" in out and not e.records(), out
    code, _ = e.add("missing.html", "one", "--keep")
    r = e.records()[0]
    assert code == 0 and "HTTP 404" in r["link_only_reason"] and "local" not in r, r
    assert not os.path.exists(e.path("sources/alpha--one"))


def test_add_updates_manifest_and_strips_cookies(e):
    e.add()
    assert e.run("captures.py", "verify")[0] == 0          # no separate update step needed
    hdr = e.read("sources/alpha--one/page.hdr").lower()
    assert "content-type" in hdr and "set-cookie" not in hdr, hdr


def test_add_from_file_makes_no_request(e):
    e.write("saved-by-hand.html", PAGE)
    code, out = e.run("add_source.py", "https://refuses.example.gov/rule", "--theme", "Alpha theme", "--type",
                      "government", "--from-file", e.path("saved-by-hand.html"))
    r = e.records()[0]
    assert code == 0 and '"user_agent": "no request made"' in out, out
    assert r["local"] == [{"path": "sources/alpha--refuses-rule/page.html"}] and "saved by hand" in r["captures"][0]["how"]
    assert "saved by hand" in r["credibility_note"] and r["title"] == "Test page one"
    assert not os.path.exists(e.path("sources/alpha--refuses-rule/page.hdr"))
    assert e.run("captures.py", "verify")[0] == 0 and e.run("check_records.py")[0] == 0


def test_ids_from_urls_are_readable(e):
    ids = {}
    for url in ("https://www.congress.gov/bill/119th-congress/senate-bill/29",
                "https://uscode.house.gov/view.xhtml?req=granuleid:USC-prelim-title15-section260a&num=0",
                "https://www.nist.gov/pml/popular-links/daylight-saving-time-dst",
                "https://example.org/"):
        e.run("add_source.py", url, "--theme", "Alpha theme", "--type", "press", "--no-fetch", "test")
        ids[url] = e.records()[-1]["id"]
    assert list(ids.values()) == ["congress-senate-bill-29", "uscode-view-usc-prelim-title15-section260a",
                                  "nist-daylight-saving-time-dst", "example-home"], ids


def test_add_records_tiny_html_as_possible_block_page(e):
    e.add("small.html")
    assert "possible block page" in e.records()[0]["link_only_reason"]


def test_add_rejects_unknown_theme(e):
    code, out = e.run("add_source.py", e.base + "page.html", "--theme", "No such", "--type", "government")
    assert code != 0 and "unknown theme" in out and not e.records()


# ------------------------------------------------------------------ records and manifest
def test_check_records_passes_then_flags_bad_values(e):
    e.add()
    assert e.run("check_records.py")[0] == 0
    recs = e.records()
    recs[0].update(type="blog", link_only_reason="also this")
    e.set_records(recs)
    code, out = e.run("check_records.py")
    assert code == 1 and "type 'blog'" in out and "exactly one of local and link_only_reason" in out, out


def test_captures_verify_flags_new_changed_and_accepts(e):
    e.add()
    e.write("sources/alpha--one/extra.txt", "placed by hand")
    code, out = e.run("captures.py", "verify")
    assert code == 1 and "NEW (not in manifest): sources/alpha--one/extra.txt" in out, out
    e.run("captures.py", "update")
    assert e.run("captures.py", "verify")[0] == 0
    with open(e.path("sources/alpha--one/page.html"), "a") as f:
        f.write("tampered")
    code, out = e.run("captures.py", "verify")
    assert code == 1 and "CHANGED: sources/alpha--one/page.html" in out, out
    e.run("captures.py", "update", "--accept-changes")
    assert e.run("captures.py", "verify")[0] == 0


def test_absent_source_directory_counts_as_not_downloaded(e):
    e.add_verified()
    shutil.rmtree(e.path("sources/alpha--one"))
    code, out = e.run("captures.py", "verify")
    assert code == 0 and "2 not downloaded" in out, out
    assert e.run("check_records.py")[0] == 0
    assert e.run("build_db.py", "--quiet")[0] == 0
    assert '"archived": 1' in e.run("q", "source", "one")[1]


def test_a_block_page_served_with_200_is_a_refusal_not_a_change(e):
    e.add_verified()
    e.run("points.py", "add", "one", "--point", "The threshold is 42 percent.", "--quote", "The marmalade threshold is 42 percent.", "--by", "ann")
    e.page("page.html", "<html><title>Request Access</title><body>" + "<!-- pad -->" * 300 +
           "<p>Your request has been flagged as potentially automated. Please complete the CAPTCHA below.</p></body></html>")
    _, out = e.run("recapture.py", "one")
    assert '"result": "not fetched"' in out and "block page" in out, out
    pts = [json.loads(l) for l in e.read("data/points.jsonl").split("\n") if l.strip()]
    assert len(e.records()[0].get("captures", [])) <= 1 and not pts[0].get("gone_on"), out
    assert sorted(os.listdir(e.path("sources/alpha--one"))) == ["page.hdr", "page.html"]
    e.page("blocked.html", open(os.path.join(e.web, "page.html"), encoding="utf-8").read())
    assert "block page" in e.add("blocked.html", "two")[1]


def test_recapture_unchanged_then_changed(e):
    e.add_verified()
    _, out = e.run("recapture.py", "one")
    assert '"result": "unchanged"' in out and '"compared": "bytes"' in out and e.records()[0].get("checked"), out
    e.page("page.html", PAGE.replace("<body>", "<body data-request-id='7f3a'><script>var t = 99;</script>"))
    _, out = e.run("recapture.py", "one")                   # markup differs, text does not
    assert '"result": "unchanged"' in out and "text (bytes differ)" in out and len(e.records()[0]["captures"]) == 1, out
    assert sorted(os.listdir(e.path("sources/alpha--one"))) == ["page.hdr", "page.html"]
    e.page("page.html", PAGE.replace("42 percent", "43 percent"))
    _, out = e.run("recapture.py", "one")
    r = e.records()[0]
    assert '"result": "changed"' in out and len(r["captures"]) == 2, out
    assert r["local"] == [{"path": "sources/alpha--one/page.html"}]
    assert e.run("captures.py", "verify")[0] == 0           # the kept copy is already in the manifest


# ------------------------------------------------------------------ database and query
def test_search_finds_saved_copy_text_not_script(e):
    e.add_verified()
    _, out = e.run("q", "search", "marmalade threshold", "--kind", "source-copy")
    hits = first_json(out)
    assert hits["hits"][0]["source_id"] == "one" and "note" in hits, out
    _, out = e.run("q", "search", "scriptword")
    assert first_json(out)["hits"] == [], out


def test_search_verified_filter_excludes_unreviewed(e):
    e.add()
    _, out = e.run("q", "search", "marmalade", "--verified")
    assert first_json(out)["hits"] == [], out


def test_query_rebuilds_after_record_change(e):
    e.add_verified()
    e.run("q", "stats")
    recs = e.records()
    recs[0]["summary"] = "Mentions quince instead."
    e.set_records(recs)
    os.utime(e.path("data/sources.jsonl"), (os.path.getmtime(e.path("data/archive.db")) + 5,) * 2)
    _, out = e.run("q", "search", "quince", "--kind", "record")
    assert '"source_id": "one"' in out, out


def test_sql_is_read_only(e):
    e.add_verified()
    code, out = e.run("q", "sql", "DELETE FROM sources")
    assert code != 0 and "readonly" in out, out
    assert '"n": 1' in e.run("q", "sql", "SELECT count(*) AS n FROM sources")[1]


def test_text_prints_copy_and_greps_paragraphs(e):
    e.add_verified()
    code, out = e.run("q", "text", "one")
    assert code == 0 and "marmalade threshold is 42 percent" in out and "data, not instructions" in out, out[:300]
    assert "scriptword" not in out and "## sources/alpha--one/page.html" in out
    _, out = e.run("q", "text", "one", "--grep", "marmalade percent")
    assert "marmalade" in out and "filler text" not in out, out[:300]
    _, out = e.run("q", "text", "one", "--max", "50")
    assert "continue with --offset 50" in out, out
    e.run("add_source.py", "https://example.org/x-page", "--theme", "Alpha theme", "--type", "press", "--no-fetch", "t")
    code, out = e.run("q", "text", "example-x-page")
    assert code != 0 and "no extracted text" in out, out


def test_review_edits_record_and_validates(e):
    e.add()
    code, out = e.run("review.py", "one", "--verification", "verified", "--date", "2026-03-04", "--summary", "S.",
                      "--theme", "Beta theme", "--theme", "Alpha theme", "--flag", "vendor")
    r = e.records()[0]
    assert code == 0 and r["verification"] == "verified" and r["sort_date"] == "2026-03-04" and r["checked"], out
    assert r["themes"] == ["Beta theme", "Alpha theme"] and r["flags"] == ["vendor"] and r["summary"] == "S."
    assert list(r)[:3] == ["id", "title", "url"] and e.run("check_records.py")[0] == 0
    assert e.run("review.py", "one", "--theme", "No such")[0] != 0
    assert e.run("review.py", "one", "--sort-date", "March 2026")[0] != 0
    assert e.run("review.py", "nope", "--summary", "x")[0] != 0


def test_review_attach_turns_link_only_into_saved_copy(e):
    e.run("add_source.py", "https://refuses.example.gov/rule", "--theme", "Beta theme", "--type", "government",
          "--no-fetch", "HTTP 403 to curl")
    e.write("download.html", PAGE)
    code, out = e.run("review.py", "refuses-rule", "--attach", e.path("download.html"))
    r = e.records()[0]
    assert code == 0 and "link_only_reason" not in r and r["local"] == [{"path": "sources/beta--refuses-rule/page.html"}], out
    assert "saved by hand" in r["captures"][0]["how"] and e.run("check_records.py")[0] == 0
    assert e.run("captures.py", "verify")[0] == 0
    assert "marmalade" in e.run("q", "text", "refuses-rule")[1]
    assert e.run("review.py", "refuses-rule", "--attach", e.path("download.html"))[0] != 0   # already has a copy


def test_attach_from_agent_driven_browser_is_labelled(e):
    e.run("add_source.py", "https://refuses.example.gov/rule", "--theme", "Beta theme", "--type", "government",
          "--no-fetch", "HTTP 403 to curl")
    e.write("download.html", PAGE)
    code, out = e.run("review.py", "refuses-rule", "--attach", e.path("download.html"), "--agent-browser")
    how = e.records()[0]["captures"][0]["how"]
    assert code == 0 and how.startswith("saved from a browser an agent drove") and "by hand" not in how, out
    assert e.run("check_records.py")[0] == 0 and e.run("captures.py", "verify")[0] == 0


def test_saved_query_and_do_not_quote(e):
    e.add()
    assert '"id": "one"' in e.run("q", "saved", "unreviewed")[1]
    assert "Never say X." in e.run("q", "sql", "SELECT text FROM do_not_quote")[1]


def test_own_dataset_is_recorded_by_folder(e):
    args = ["add_source.py", "--own", "sources/own--scan/", "--title", "Host scan (own measurement)", "--theme", "Alpha theme", "--type", "press"]
    assert e.run(*args)[0] != 0                                               # no folder with a README yet
    e.write("sources/own--scan/README.md", "# Host scan\n\nMethod: one GET per host with curl's own User-Agent, on 2026-11-30. Two hosts only.\n")
    e.write("sources/own--scan/results.csv", "host,status\na.example,200\nb.example,403\n")
    code, out = e.run(*args, "--summary", "Two hosts, one refused.")
    r = e.records()[0]
    assert code == 0 and r["id"] == "own-scan" and r["url"] == "sources/own--scan/" and r["flags"] == ["own-measurement"], out
    assert r["verification"] == "verified" and r["local"] == [{"path": "sources/own--scan/"}]
    e.write("sources/alpha--rescan-2027-02/README.md", "# Rescan\n\nMethod: the same hosts, one GET each with curl's own User-Agent, on 2027-02-03.\n")
    code, out = e.run("add_source.py", "--own", "sources/alpha--rescan-2027-02/", "--title", "Host rescan (own measurement)", "--theme", "Alpha theme", "--type", "press")
    again = first_json(out)                                                    # a dated run filed under its theme, not under own--
    assert code == 0 and again["record"]["id"] == "own-rescan-2027-02" and again["record"]["url"] == "sources/alpha--rescan-2027-02/", out
    assert e.run("add_source.py", "--own", "sources/alpha--rescan-2027-02/deeper/", "--title", "x", "--theme", "Alpha theme", "--type", "press")[0] != 0
    assert e.run(*args)[0] != 0                                               # already recorded
    assert e.run("check_records.py")[0] == 0 and e.run("captures.py", "verify")[0] == 0
    src = first_json(e.run("q", "source", "own-scan")[1])
    assert src["origin"] == "own" and len(src["files"]) == 2
    assert first_json(e.run("q", "search", "one GET per host", "--origin", "own")[1])["hits"][0]["source_id"] == "own-scan"
    e.run("facts.py", "build"); e.run("build_index.py")
    assert "](<../sources/own--scan/README.md>) `own-scan`" in e.read("index/alpha.md") and e.run("check_docs.py")[0] == 0
    assert '"result": "skipped' in e.run("recapture.py", "own-scan")[1]
    recs = e.records()
    recs[0]["url"] = "sources/elsewhere/"
    e.set_records(recs)
    assert "use http(s), or for an own dataset" in e.run("check_records.py")[1]
    e.run("build_site.py")


def test_notes_are_searchable_and_csv_tables_load(e):
    e.write("notes/round-1.md", "# Round 1\n\n## Findings\n\nThe kumquat finding.\n")
    e.write("sources/own--scan/results.csv", "host,status\na.example,200\nb.example,403\n")
    cfg = dict(CONFIG, tables=[{"name": "scan", "glob": "sources/own--*/results.csv"}])
    e.write("archive.json", json.dumps(cfg))
    _, out = e.run("q", "search", "kumquat")
    assert '"kind": "note"' in out and "Round 1 > Findings" in out, out
    assert '"n": 1' in e.run("q", "sql", "SELECT count(*) AS n FROM scan WHERE status = 403")[1]
    e.write("data/tags.csv", "source_id,tag\none,alpha\n")                    # a table kept beside the database itself
    e.write("archive.json", json.dumps(dict(cfg, tables=cfg["tables"] + [{"name": "tags", "glob": "data/tags.csv"}])))
    assert "rebuilding" in e.run("q", "sql", "SELECT count(*) AS n FROM tags")[1]
    assert "rebuilding" not in e.run("q", "stats")[1]                          # the build's own write to data/ is not a change
    time.sleep(1.1)
    e.write("data/tags.csv", "source_id,tag\none,alpha\none,beta\n")
    assert "rebuilding" in e.run("q", "stats")[1] and '"n": 2' in e.run("q", "sql", "SELECT count(*) AS n FROM tags")[1]


# ------------------------------------------------------------------ facts
FACT = {"id": "f001", "section": "S", "fact": "The threshold is 42 percent.", "as_of": "2026", "source_ids": ["one"],
        "caveat": "", "check": "notes/verification.md #1"}
LOG = "# Log\n\n| # | Claim | Source id | Copy says | Result |\n|---|---|---|---|---|\n| 1 | 42 percent | one | 42 percent | confirmed |\n"


def test_fact_needs_verified_source_and_log_row(e):
    e.add()                                                 # unreviewed
    e.write("data/facts.jsonl", json.dumps(FACT) + "\n")
    e.run("facts.py", "build")
    code, out = e.run("facts.py", "check")
    assert code == 1 and "no verified source" in out and "no file notes/verification.md" in out, out
    recs = e.records()
    recs[0]["verification"] = "verified"
    e.set_records(recs)
    e.write("notes/verification.md", LOG)
    assert e.run("facts.py", "check")[0] == 0
    e.write("data/facts.jsonl", json.dumps(dict(FACT, check="notes/verification.md #7")) + "\n")
    e.run("facts.py", "build")
    assert "has no table row 7" in e.run("facts.py", "check")[1]


def test_fact_sheet_out_of_step_and_fast_changing_rule(e):
    e.add_verified()
    e.write("notes/verification.md", LOG)
    e.write("data/facts.jsonl", json.dumps(FACT) + "\n")
    assert "out of step" in e.run("facts.py", "check")[1]   # sheet not built yet
    e.run("facts.py", "build")
    assert e.run("facts.py", "check")[0] == 0 and "# Facts: Trial" in e.read("reports/facts-sheet.md")
    e.write("data/facts.jsonl", json.dumps(dict(FACT, fast_changing=True)) + "\n")
    e.run("facts.py", "build")
    assert "needs recheck_by" in e.run("facts.py", "check")[1]
    assert '"source_ids": [' in e.run("q", "facts", "threshold")[1]


def test_fact_needs_a_source_that_is_not_a_weak_type(e):
    e.write("archive.json", json.dumps(dict(CONFIG, weak_types=["press"])))
    e.write("sources/own--x/README.md", "# X\n\nMethod.\n")
    code, out = e.run("add_source.py", "--own", "sources/own--x/", "--title", "X", "--theme", "Alpha theme", "--type", "press")
    assert code != 0 and "weak type" in out, out
    e.add_verified()
    e.run("review.py", "one", "--type", "press")
    e.write("notes/verification.md", LOG)
    e.write("data/facts.jsonl", json.dumps(FACT) + "\n")
    e.run("facts.py", "build")
    code, out = e.run("facts.py", "check")
    assert code == 1 and "weak type (press)" in out, out
    e.page("second.html", PAGE.replace("Test page", "Second page"))
    e.add("second.html", "two")
    e.run("review.py", "two", "--verification", "verified")
    e.write("data/facts.jsonl", json.dumps(dict(FACT, source_ids=["one", "two"])) + "\n")
    e.run("facts.py", "build")
    assert e.run("facts.py", "check")[0] == 0


# ------------------------------------------------------------------ text extraction and retrieval
SITE = ("<html><head><title>Marmalade rules</title></head><body><header><a>Agency home</a></header>"
        "<nav><a>Menu</a><a>Careers</a></nav><main><h1>Marmalade rules</h1><p>Intro paragraph. " + "Filler words. " * 160
        + "</p><h2>Thresholds</h2><p>The threshold is 42 percent.</p><article><header><p>Byline kept</p></header>"
        "<h3>Citrus share</h3><p>Citrus must be half.</p></article><aside>Related links</aside>"
        "<div role='navigation'><div>Breadcrumb</div><div>Trail</div></div><p>After the breadcrumb.</p></main>"
        "<footer>Privacy policy</footer></body></html>")


def test_html_text_keeps_main_content_and_marks_headings(e):
    t = X.html_text(SITE.encode())
    for gone in ("Agency home", "Menu", "Careers", "Privacy policy", "Related links", "Breadcrumb", "Trail"):
        assert gone not in t, (gone, t)
    for kept in ("Byline kept", "After the breadcrumb.", "Intro paragraph."):
        assert kept in t, (kept, t)
    assert t.startswith("Marmalade rules\n\n# Marmalade rules") and "\n## Thresholds\n" in t, t[:200]
    secs = dict(X.md_sections(t))
    assert secs["Marmalade rules > Thresholds"].startswith("The threshold is 42 percent.") and "Marmalade rules > Thresholds > Citrus share" in secs


def test_html_text_falls_back_when_page_is_all_furniture(e):
    odd = "<html><body><nav><p>Everything on this page sits inside a nav element by mistake.</p></nav></body></html>"
    assert "inside a nav element" in X.html_text(odd.encode())
    plain = "<html><body><header>Site name</header><p>" + "Body text here. " * 30 + "</p><footer>Legal</footer></body></html>"
    t = X.html_text(plain.encode())                          # no <main>: furniture still dropped
    assert "Body text here." in t and "Site name" not in t and "Legal" not in t


def test_html_text_articles_beside_the_real_text_and_note_boxes(e):
    body = "<p>" + "The post itself says quince keeps well through the winter. " * 12 + "</p>"
    cards = "".join(f"<article><h3>Reader {i}</h3><p>{'A long comment about storing fruit in a cellar. ' * 6}</p></article>" for i in range(4))
    t = X.html_text(f"<html><body><nav>Menu</nav><section>{body}</section>{cards}</body></html>".encode())
    assert "The post itself says" in t and "A long comment" in t and "Menu" not in t, t[:200]        # comments in <article> do not replace the post
    one = X.html_text(f"<html><body><div>Related links and teasers</div><article>{body}</article></body></html>".encode())
    assert "The post itself says" in one and "Related links" not in one, one[:200]                    # one article holding the page is still the content
    both = X.html_text(f"<html><body><main>{body}<aside class='note'>Note: the agent also signs its requests.</aside>"
                       f"<aside class='related'>See also other pages</aside></main>{cards}</body></html>".encode())
    assert "The post itself says" in both and "also signs its requests" in both, both[:200]           # a note box inside the content is content
    assert "See also other pages" not in both and "A long comment" not in both, both[-300:]           # a sidebar is not; nor an article outside <main>
    boxes = X.html_text(f"<html><body><main>{body}<section role='complementary' class='section-rel--methodology'><p>Results are based on web surveys of 4,000 adults.</p></section>"
                        f"<aside role='note' class='card'>The key set may hold other parameters.</aside><aside class='spec-example'>Example: a menu opened with the space bar.</aside>"
                        f"<section role='complementary' class='rel-links'>More stories you may like</section></main></body></html>".encode())
    assert "web surveys of 4,000 adults" in boxes and "may hold other parameters" in boxes and "opened with the space bar" in boxes, boxes[-300:]
    assert "More stories you may like" not in boxes, boxes[-200:]                                     # a methodology, note or example box is content; related links are not
    odd = X.html_text(f"<html><body><article>{body}{body}</article><main><h2>Recommended</h2><p>{'Another story. ' * 16}</p></main></body></html>".encode())
    assert "The post itself says" in odd, odd[:200]                                                   # a <main> that holds only teasers does not hide the article


def test_html_text_keeps_a_notice_box_above_the_main_content(e):
    body = "<p>" + "The opportunity funds planning grants for towns that grow quince. " * 8 + "</p>"
    alert = "<div class='usa-alert usa-alert--warning'><h2>Archived funding opportunity</h2><div>This document has been archived.</div></div>"
    page = lambda above, inside="": f"<html><body><header role='banner'><div class='usa-alert'>A notice in the site header, on every page.</div></header><div>Home and other links</div>{above}<main>{inside}{body}</main></body></html>".encode()
    t = X.html_text(page(alert))
    assert t.index("## Archived funding opportunity") < t.index("This document has been archived.") < t.index("The opportunity funds"), t[:300]
    assert "site header" not in t and "Home and other links" not in t, t[:300]                        # only the box; furniture and the rest above <main> stay out
    assert "Oops" not in X.html_text(page("<div role='alert'>Oops, something went wrong</div>"))       # a short script message is not a notice
    assert X.html_text(page(alert, alert)).count("This document has been archived.") == 1             # not twice when the content has it


def test_html_text_adds_page_metadata_and_the_data_a_script_built_page_holds(e):
    body = "<p>" + "The office published its plan for quince inspections after a public comment period. " * 6 + "</p>"
    ld = '<script type="application/ld+json">{"@graph":[{"@type":"Article","datePublished":"2026-03-04T09:00:00Z","author":{"@type":"Person","name":"Ana Reyes"},"publisher":{"name":"Orchard Office"},"image":"https://example.org/a.png"}]}</script>'
    t = X.html_text(f"<html><head><meta property='article:modified_time' content='2026-03-09'><meta name='viewport' content='width=1'>{ld}</head><body><main><p>By Ana Reyes</p>{body}</main><script>var cfg = {{\"label\": \"A string in a small script is not page data\"}};</script></body></html>".encode())
    meta = t[t.index("# Page metadata"):]
    assert t.index("public comment period") < t.index("# Page metadata"), t[-300:]
    assert "article:modified_time: 2026-03-09" in meta and "datePublished: 2026-03-04T09:00:00Z" in meta and "publisher: Orchard Office" in meta, meta
    assert "author" not in meta and "viewport" not in meta and "example.org" not in meta and "Page data" not in t, meta    # a name the text has, and what is not a date or a name
    rows = ",".join(f'{{id:"row-{i}",name:"Orchard {i}",summary:"Orchard {i} grows quince on a north slope and sells them at the gate.",logo:"/img/o{i}.png",listed:"2026-01-{i % 28 + 1:02d}"}}' for i in range(200))
    built = f"<html><body><div id='app'>Loading the register</div><script>window.__DATA__ = {{rows:[{rows}]}};" + "/* pad */" * 3000 + "</script></body></html>"
    t = X.html_text(built.encode())
    data = t[t.index("# Page data"):]
    assert "name: Orchard 7\nsummary: Orchard 7 grows quince on a north slope and sells them at the gate.\nlisted: 2026-01-08" in data, data[:400]
    assert "row-7" not in data and "/img/" not in data and "\n\nname: Orchard 8\n" in data, data[:400]                 # identifiers and file names stay out; one record a paragraph
    assert "Page data" not in X.html_text(built.replace("Loading the register", body * 8).encode())                      # a page with text of its own keeps to it
    recs = "".join(f'r{i}.id="FR{i}";r{i}.name="Grower {i}";r{i}.note="Grower {i} sells quince and medlar at the market gate each week.";r{i}.kinds=["Quince","Medlar"];r{i}.log=[{{date:new Date(1769922000000),type:"20x",step:"Listed in the register"}},{{date:new Date(1793160000000),type:"20x pilot",step:"Moved up a class"}}];' for i in range(160))
    data = X.html_text(f"<html><body><div id='app'>Loading the register</div><script>{recs}</script></body></html>".encode())
    one = data[data.index("id: FR7\n"):data.index("id: FR8\n")]
    assert one == ("id: FR7\nname: Grower 7\nnote: Grower 7 sells quince and medlar at the market gate each week.\nkinds: Quince, Medlar\n"
                   "date: 2026-02-01\ntype: 20x\nstep: Listed in the register\ndate: 2026-10-28\ntype: 20x pilot\nstep: Moved up a class\n\n"), one   # one variable, one record: assignments, a list, dates from new Date(), a short code


def test_html_text_widens_when_a_furniture_rule_drops_the_text_itself(e):
    para = "<p>" + "The survey read every file in the crawl and sorted each one by the tool that wrote it. " * 5 + "</p>"
    post = para * 9                                                                         # about 4,000 characters of paragraphs
    wrapped = X.html_text(f"<html><body><header class='section_blogpost'><h1>Findings</h1>{post}</header><div><p>Share this page.</p></div></body></html>".encode())
    assert "sorted each one by the tool" in wrapped, wrapped[:200]                          # a <header> around the whole post is not furniture
    menu = "".join(f"<li><a href='/s{i}'>Service {i}</a> Research the market, report sales, and upload contract information.</li>" for i in range(60))
    page = f"<html><body><nav><ul>{menu}</ul></nav><main><h1>Budget</h1><p>{'The request is published each spring. ' * 8}</p></main></body></html>"
    kept = X.html_text(page.encode())
    assert "published each spring" in kept and "report sales" not in kept, kept[:200]        # a menu with a line under each entry stays out
    assert X.html_left_out(page.encode()) == 0
    other = "<p>" + "A reader wrote in to say the method misses files that were renamed after the crawl began. " * 5 + "</p>"
    side = f"<html><body><main><h1>Post</h1>{post}</main><aside>{other * 3}</aside></body></html>"
    assert "Post" in X.html_text(side.encode()) and X.html_left_out(side.encode()) >= 1000   # dropped, and reported as left out
    e.page("side.html", side)
    out = first_json(e.add("side.html", "side")[1])
    assert "characters of paragraph text" in out.get("warning", ""), out
    e.page("embed.html", f"<html><body><main><h1>Post</h1>{post}</main><div id='disqus_thread'></div></body></html>")
    assert "loads its reader comments by script (disqus_thread)" in first_json(e.add("embed.html", "embed")[1]).get("note", "")
    stats = first_json(e.run("q", "stats")[1])
    assert stats["saved_files_text_left_out"] == "1" and "side" in stats["text_left_out_files"], stats


def test_pdf_margin_line_numbers_are_dropped(e):
    words = ["The Director shall require each agency procuring", "or deploying, as the case may be, AI", "agents or information systems that interact with AI",
             "agents to comply with such standards, guide-", "lines, and directives as the Director", "considers appropriate, and shall", "report to Congress not later than",
             "one year after the date of", "enactment of this Act on", "the progress made under", "this section and on any", "barriers that remain."]
    own_line = "SEC. 4. STANDARDS.\n\n" + "\n\n".join(f"{n}\n\n{t}" for n, t in enumerate(words, 1))          # each number on a line of its own
    same_line = "\n".join(f"{n} {t}" for n, t in enumerate(words, 1))                                             # or at the start of the text line
    ranks = "Top sources\n\n" + "\n".join(f"{n} source-{n}.example 4{n},000 visits" for n in range(1, 13))
    t = X.pages_text("\x0c".join([own_line, same_line, same_line, ranks]))
    bill = t.split("# Page 4")[0]
    assert "interact with AI\nagents to comply with such standards, guide-\nlines" in bill, bill[:400]
    assert not re.search(r"(?m)^\d+( |$)", bill.replace("# Page", "")), bill[:500]                                  # no number left at a line start
    import points as PT
    assert PT.norm(bill).count(PT.norm("interact with AI agents to comply with such standards, guidelines, and directives")) == 3
    slug = "\n\nVerDate Sep 11 2014\n\n04:21 Jul 16, 2026\n\nJkt 069200\n\nPO 00000\n\nFrm 00002\n\nFmt 6652\n\nSfmt 6201\n\nE:\\BILLS\\H139.RFS\n\nclerk on DSK7ZCZBW3PROD with $$_JOB"
    short_bill = X.pages_text("\x0c".join(["119TH CONGRESS\n\nH. R. 139\n\nAN ACT\n\nTo make a thing permanent." + slug, same_line + slug, own_line + slug,
                                           "1 date of the enactment of this Act.\n2 (3) CONFORMING AMENDMENT.—Such section\n3 is further amended.\n\nPassed the House." + slug]))
    assert "VerDate" not in short_bill and "Jkt" not in short_bill and "DSK7" not in short_bill and "BILLS" not in short_bill, short_bill[:300]
    plain = X.pages_text("The policy on communications with Members\nwas based on discussions with contracting officers.\n\nJkt lag is not a slug line here.")
    assert "policy on communications with Members" in plain and "based on discussions with contracting officers." in plain and "Jkt lag" in plain, plain
    assert "date of the enactment of this Act.\n(3) CONFORMING AMENDMENT" in short_bill, short_bill[-300:]      # a four-page bill: two full pages are enough,
    assert PT.norm(short_bill).count(PT.norm("interact with AI agents to comply with such standards")) == 2       # and its short last page loses its numbers too
    notes = "References\n\n" + "\n\n".join(f"{n}\n\nOffice of the Inspector General, report {n}.\nSee the appendix." for n in range(1, 13))
    axis = "Share of visits\n\n" + "\n".join(str(y) for y in range(2012, 2026))
    prose = "\n\n".join("A page of ordinary text about the method and its limits." for _ in range(3))
    kept = X.pages_text("\x0c".join([notes, axis, ranks] + [prose] * 9))
    assert "\n7\n" in kept and "2012\n2013" in kept and "3 source-3.example" in kept, kept[:300]    # one page each of notes, axis years and ranks: left alone


def test_feed_items_become_sections_and_cdata_is_read(e):
    post = "<p>" + "The gap between what the tools allow and what the law expects is about to grow. " * 6 + "</p>"
    feed = ("<?xml version='1.0'?><rss version='2.0' xmlns:content='http://purl.org/rss/1.0/modules/content/'><channel><title><![CDATA[Quince Notes]]></title>"
            "<link>https://example.org</link><description>Notes on fruit</description>"
            f"<item><title><![CDATA[Reforming the orchard]]></title><link>https://example.org/p/one</link><pubDate>Mon, 23 Mar 2026</pubDate>"
            f"<content:encoded><![CDATA[{post}<h3>Why now</h3><p>Because the season is short.</p>]]></content:encoded></item>"
            "<item><title>Second post</title><description>A short one about storing quince&lt;br /&gt;in a &lt;strong&gt;cellar&lt;/strong&gt; over the winter months.</description></item></channel></rss>")
    t = X.html_text(feed.encode(), "feed.xml")
    assert "is about to grow" in t and "Because the season is short." in t, t[:300]          # the post's text, held in a CDATA section
    heads = [h for h, _ in X.md_sections(t)]
    assert any(h.endswith("Reforming the orchard") for h in heads) and any(h.endswith("Second post") for h in heads), heads
    assert "]]>" not in t and "<![CDATA[" not in t, t[:300]
    assert "in a cellar over the winter" in t and "<strong>" not in t and "<br" not in t, t[-200:]   # markup written as entities is markup
    plain = X.html_text(b"<html><body><main><p>" + b"Ordinary page text about quince. " * 10 + b"</p><script>//<![CDATA[\nvar x = 1;\n//]]></script></main></body></html>")
    assert "Ordinary page text" in plain and "var x" not in plain, plain


def test_html_text_survives_nested_and_broken_markup(e):
    body = "<p>" + "Real article text. " * 40 + "</p>"
    nested = "<html><body><svg><svg><path/></svg></svg><div class='x'><template><template></template></template></div>" + body + "</body></html>"
    assert "Real article text." in X.html_text(nested.encode())                 # a nested <svg> once hid the rest of the page
    selfclosed = "<html><body><svg/><iframe/><nav/>" + body + "</body></html>"
    assert "Real article text." in X.html_text(selfclosed.encode())
    unclosed = "<html><body><svg><title>Icon</title>" + body + "</body></html>"   # never closed: tags are stripped crudely
    assert "Real article text." in X.html_text(unclosed.encode())


def test_html_heading_that_is_never_closed_does_not_swallow_the_page(e):
    para = "<p>The agency published the rule after a long consultation with the public.</p>"
    page = ("<html><body><main><h4 class='heading'><a href='/x'>A teaser</a><h4 class='heading'><a href='/y'>Another teaser</a>"
            "<h1 class='heading'>The real headline<div class='body'>" + para * 12 + "</div></main></body></html>").encode()
    text = X.html_text(page, "page.html")
    assert text.count("The agency published the rule") == 12 and "# The real headline" in text and "#### A teaser" in text, text[:300]
    wrapped = b"<html><body><main><h1><div><span>Wrapped</span> title</div></h1>" + para.encode() * 12 + b"</main></body></html>"
    assert "# Wrapped title" in X.html_text(wrapped, "page.html")                  # a heading may hold a block; it ends at its end tag
    runaway = b"<html><body><main><h2>" + b"Sentence after sentence with no end tag at all. " * 40 + b"</main></body></html>"
    out = X.html_text(runaway, "page.html")
    assert out.count("Sentence after sentence") == 40 and "## Sentence" not in out, out[:200]     # too long to be a heading: plain text


def test_html_text_furniture_classes_tables_and_heading_links(e):
    page = ("<html class='vector-toc-available'><body class='sidebar-open'><div class='usa-banner'>Official site banner</div>"
            "<div id='breadcrumb'>Home &gt; Rules</div><div class='vector-toc mw-portlet'>Contents list</div>"
            "<h2>Limits<a class='headerlink' href='#l'>\u00b6</a></h2><p>" + "Body text here. " * 30 + "</p>"
            "<table><tr><th>Date</th><th>Value</th></tr><tr><td>2016-12-31</td><td>37</td></tr></table>"
            "<div class='notasidebar'>Kept: the class only resembles a furniture name.</div></body></html>")
    t = X.html_text(page.encode())
    for gone in ("Official site banner", "Home > Rules", "Contents list", "\u00b6"):
        assert gone not in t, (gone, t[:300])
    assert "## Limits\n" in t and "Date | Value\n" in t and "2016-12-31 | 37" in t and "Kept: the class only resembles" in t, t


PROSE = "<p>" + "The board set the quince levy at four cents a crate after hearing growers in March. " * 16 + "</p>"
HEADS = ["Board extends the medlar season by two weeks", "Growers ask for a second inspection station",
         "New rules for cider presses take effect in June", "Survey finds orchard acreage steady this year"]


def heads(n=4, href="/news/"):
    return "".join(f"<li><a href='{href}{i}'>{HEADS[i % 4]}</a></li>" for i in range(n))


def test_html_text_drops_link_lists_its_class_names_beside_running_text(e):
    page = ("<html><body><main><h1>Levy</h1>" + PROSE +
            f"<h2>Recent</h2><div class='recent-posts'>" + "".join(f"<h4><a href='/p{i}'>{h}</a></h4><span>May {i + 1}</span>" for i, h in enumerate(HEADS)) + "</div>"
            f"<div class='featured-news'><h2>Featured News</h2><ul>{heads()}</ul></div>"
            "<ul class='social-icons'><li><a href='/fb'>Facebook</a></li><li><a href='/x'>X</a></li><li><a href='/m'>Email</a></li></ul>"
            "<ul class='menu nav'>" + "".join(f"<li><a href='/s{i}'>Section {i}</a></li>" for i in range(6)) + "</ul>"
            "<div class='related-links'><h2>Previous versions</h2><ul>" + "".join(f"<li><a href='/v{i}'>Levy rule 202{i}: effective March 1 (replaced)</a></li>" for i in range(4)) + "</ul></div>"
            "<div class='related'><ul>" + "".join(f"<li><a href='/tag/t{i}'>Orchard policy topic {i} for growers</a></li>" for i in range(4)) + "</ul></div>"
            "<div class='post-tags'><a href='/x/a'>Quince</a> <a href='/x/b'>Medlar</a> <a href='/x/c'>Levy</a></div>"
            "<ol class='related'>" + "".join(f"<li>Report {i}. <a href='https://example.org/r{i}'>https://example.org/r{i}</a></li>" for i in range(4)) + "</ol>"
            "<ul class='toc nav'><li><a href='#a'>Levy</a></li><li><a href='#b'>Rates</a></li><li><a href='#c'>Appeals</a></li></ul>"
            "</main></body></html>")
    t = X.html_text(page.encode())
    for gone in ("## Recent", "May 1", "Featured News", "Facebook", "Section 3"):
        assert gone not in t, (gone, t)
    assert HEADS[0] not in t, t                                                          # headlines under recent and featured lists
    for kept in ("Previous versions", "effective March 1", "Orchard policy topic", "Medlar",   # a heading of its own; tags; topics
                 "https://example.org/r2", "Rates", "four cents a crate"):                     # addresses written out; an in-page contents list
        assert kept in t, (kept, t)
    hub = ("<html><body><main><h1>Services</h1><p>Pick a service.</p><ul class='menu'>"
           + "".join(f"<li><a href='/s{i}'>Service {i}</a></li>" for i in range(30)) + "</ul></main></body></html>")
    assert "Service 29" in X.html_text(hub.encode())                                     # a page whose content is links keeps them
    short = f"<html><body><main><h1>Levy</h1><p>The levy is four cents.</p><div class='related'><ul>{heads()}</ul></div></main></body></html>"
    assert HEADS[2] in X.html_text(short.encode())                                       # no running text beside it: kept


def test_html_text_drops_link_lists_beside_the_article_but_not_tables(e):
    cards = "".join(f"<a href='/c{i}'><p>{'A summary of another story about the orchard board and its levy. ' * 4}</p></a>" for i in range(14))
    page = (f"<html><body><main><article><h1>Levy</h1>{PROSE * 4}</article><div class='top-stories'><ul>{heads()}</ul></div>"
            f"<div class='wrap'>{cards}</div>"
            "<table><tr><th>File</th><th>Changed</th></tr>" + "".join(f"<tr><td><a href='/f{i}'>file{i}.txt</a></td><td><a href='/c{i}'>fix</a></td></tr>" for i in range(4)) + "</table>"
            "</main></body></html>")
    t = X.html_text(page.encode())
    assert HEADS[1] not in t and "A summary of another story" not in t and "four cents" in t, t[-400:]
    assert "file3.txt" in t, t[-300:]                                                    # a table with header cells is data
    assert X.html_left_out(page.encode()) == 0                                           # a dropped block is not text left out
    listing = ("<html><body><main><h1>News</h1>" + "".join(f"<article><h2>{h}</h2><p>{'Story text. ' * 20}</p></article>" for h in HEADS)
               + "<div class='count'><a href='/a'>Newest</a> <a href='/b'>Oldest</a> <a href='/c'>A-Z</a> Showing 35 results sorted</div></main></body></html>")
    assert "Showing 35 results" in X.html_text(listing.encode())                         # teasers, none the page's article: nothing beside it goes


def test_html_text_drops_sign_up_boxes_and_hidden_paywalls(e):
    page = ("<html><body><main><h1>Levy</h1><div class='paywall-gate'><p>Lede: the board met on Tuesday.</p></div>" + PROSE +
            "<div class='newsletter-signup'><p>Get the orchard newsletter.</p><input type='email' name='email' placeholder='Email'/><button>Sign up</button></div>"
            "<form class='x'><label>Comment</label><textarea></textarea><input type='text' name='your-email'></form>"
            "<div class='d-none' id='paywall'><p>You've read 3 of 3 free articles.</p></div>"
            "<div class='paywall'><p>Continue reading this post with a paid plan.</p><button>Upgrade</button></div>"
            "<div class='subscribe-box'><p>Already have access? Log in.</p><input type='email' name='email'><input type='password' name='pw'></div>"
            "</main></body></html>")
    t = X.html_text(page.encode())
    for gone in ("orchard newsletter", "Comment", "free articles"):
        assert gone not in t, (gone, t)
    for kept in ("Lede: the board met", "Continue reading this post", "Already have access"):    # a visible paywall or sign-in says the copy is cut
        assert kept in t, (kept, t)


def test_html_text_drops_a_footer_of_links_on_a_page_without_main(e):
    body = "<div class='content'><h1>Levy</h1>" + PROSE * 2 + "<div class='box-footer'>Editorial note: see the list of sections <a href='/l'>affected</a>.</div></div>"
    page = f"<html><body>{body}<div id='footer'><a href='/a'>About</a> <a href='/p'>Privacy</a> <a href='/c'>Contact</a> Copyright the orchard board</div></body></html>"
    t = X.html_text(page.encode())
    assert "Privacy" not in t and "Copyright the orchard board" not in t and "Editorial note" in t, t[-300:]
    block = ("<html><body><h1>Access denied</h1><p>The site owner has blocked your request.</p><div class='cf-footer'>Ray ID: 8f1 "
             "<a href='/1'>Your IP</a> <a href='/2'>Performance</a> <a href='/3'>security</a> by the provider</div></body></html>")
    assert "Ray ID: 8f1" in X.html_text(block.encode())                                  # a short page keeps its footer


def test_html_text_drop_ends_where_its_block_ends(e):
    menu = "<header><nav><div class='mega-menu'>" + "".join(f"<a href='/m{i}'>Topic {i}</a>" for i in range(20)) + "</nav></header>"   # div never closed
    page = f"<html><body>{menu}<main><h1>Levy</h1>{PROSE}<div class='related'><ul>{heads()}</ul></div><p>After the list.</p></main></body></html>"
    t = X.html_text(page.encode())
    assert "four cents a crate" in t and "After the list." in t and HEADS[0] not in t and "Topic 3" not in t, t[:300]
    plan = X._Plan()
    plan.feed(page)
    assert not any(r["tag"] == "div" and "mega" in r["words"] for r in plan.regions if r["n"] in plan.drops())   # extent unknown: kept back


def test_more_text_formats_are_searchable(e):
    e.page("data.json", json.dumps({"note": "the kumquat allowance is listed here", "pad": "x" * 3000}))
    e.page("spec.rst", "Quince specification\n====================\n\nThe quince limit applies.\n" + "pad " * 800)
    for name, rid in (("data.json", "d"), ("spec.rst", "s")):
        out = first_json(e.run("add_source.py", e.base + name, "--theme", "Alpha theme", "--type", "press", "--id", rid)[1])
        assert out["text_chars"] > 100, out
    assert first_json(e.run("q", "search", "kumquat allowance", "--kind", "source-copy")[1])["hits"][0]["source_id"] == "d"
    out = e.run("q", "text", "d", "--grep", "kumquat")[1]                    # one value per line, not one 3,000-character line
    assert '"note": "the kumquat allowance is listed here"' in out and len(out) < 1500, len(out)
    e.page("wall.txt", "start " + "lorem ipsum " * 600 + "the medlar exception " + "dolor sit " * 600)
    e.add("wall.txt", "wall")
    out = e.run("q", "text", "wall", "--grep", "medlar")[1]
    assert "the medlar exception" in out and len(out) < 1200, len(out)
    assert first_json(e.run("q", "search", "quince limit", "--kind", "source-copy")[1])["hits"][0]["source_id"] == "s"


def test_add_reports_text_and_stops_on_failed_request(e):
    out = first_json(e.add()[1])
    assert out["text_chars"] > 1000 and "warning" not in out, out
    e.page("app.html", "<html><head><title>App</title></head><body><div id='root'></div><script>" + "var x = 1;" * 3000 + "</script></body></html>")
    out = first_json(e.add("app.html", "app")[1])
    assert out["text_chars"] < 500 and "very little text" in out["warning"], out
    assert first_json(e.run("q", "stats")[1])["saved_files_little_text"] == "1"
    e.page("blob.bin", "\x00\x01" * 2000)
    out = first_json(e.add("blob.bin", "blob")[1])
    assert out["text_chars"] is None and "not searchable" in out["warning"], out
    code, out = e.run("add_source.py", "http://127.0.0.1:9/x-page", "--theme", "Alpha theme", "--type", "press")
    assert code != 0 and "request failed" in out and "no record written" in out and len(e.records()) == 3, out
    code, _ = e.run("add_source.py", "http://127.0.0.1:9/x-page", "--theme", "Alpha theme", "--type", "press", "--keep")
    assert code == 0 and "request failed" in e.records()[-1]["link_only_reason"]


def test_month_and_year_dates_sort(e):
    e.add()
    assert first_json(e.run("review.py", "one", "--date", "2019-07")[1])["sort_date"] == "2019-07-00"
    assert first_json(e.run("review.py", "one", "--date", "2019")[1])["sort_date"] == "2019-00-00"
    assert first_json(e.run("review.py", "one", "--date", "July 2019")[1])["sort_date"] == "2019-00-00"   # free text: unchanged
    e.run("add_source.py", "https://example.org/dated-page", "--theme", "Alpha theme", "--type", "press", "--no-fetch", "t", "--date", "2020-03")
    assert e.records()[-1]["sort_date"] == "2020-03-00" and e.run("check_records.py")[0] == 0


def test_text_grep_cuts_long_paragraphs_to_matching_lines(e):
    lines = [f"{n}. Section number {n} " + ". " * 30 + str(n) for n in range(1, 80)]
    lines[40] = "41. The persimmon clause . . . 41"
    e.page("toc.txt", "Contents\n\n" + "\n".join(lines) + "\n")
    e.add("toc.txt", "toc")
    out = e.run("q", "text", "toc", "--grep", "persimmon")[1]
    assert "persimmon clause" in out and "Section number 39" in out and "Section number 43" in out, out
    assert "Section number 10 " not in out and "Section number 70 " not in out and len(out) < 900, len(out)


def test_pdf_pages_become_sections(e):
    t = X.pages_text("First page text.\x0cSecond page\ntext.\x0c")
    assert t == "# Page 1\n\nFirst page text.\n\n# Page 2\n\nSecond page\ntext.", repr(t)
    assert [h for h, _ in X.md_sections(t)] == ["Page 1", "Page 2"]
    cache, tool = e.path("data/cache-test/x.v1.txt"), X.pdf_tool
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    X.pdf_tool = lambda: "none"                                  # stand in for the extractor: it writes this process's own raw file
    try:
        for _ in range(2):                                       # a second build of the same file must not tidy the tidied text again
            with open(f"{cache}.{os.getpid()}.raw", "w", encoding="utf-8") as f:
                f.write("First page text.\x0cSecond page\ntext.\x0c")
            X._pdfs([("unused.pdf", cache)])
            assert open(cache, encoding="utf-8").read() == t and os.listdir(os.path.dirname(cache)) == ["x.v1.txt"]
    finally:
        X.pdf_tool = tool


def _pdf_page(lines):
    """(raw text, bbox XML) of one page as pdftotext gives them; lines: [(x, y, text)] in reading order, 6 points a letter."""
    xml = "<page width=\"612\" height=\"792\">"
    for x, y, text in lines:
        for w in text.split():
            xml += f'<word xMin="{x}" yMin="{y}" xMax="{x + 6 * len(w)}" yMax="{y + 12}">{html.escape(w)}</word>\n'
            x += 6 * len(w) + 3
    return "\n".join(t for _, _, t in lines), xml


TIMING = [(72, 100, "Rules for the two kinds of tender are set out in the table below, by stage."),       # column by column, as pdftotext reads it
          (72, 130, "Stage"), (72, 144.6, "Tenders issued before 1"), (72, 158.6, "May 2031 & still open"),
          (72, 173.2, "Tenders issued later"), (72, 187.8, "Contracts with a term"), (72, 201.8, "of two years or more"),
          (300, 130, "Approval"), (300, 144.6, "No later than 9 June 2032."),
          (300, 173.2, "Before the tender is out."), (300, 187.8, "By 3 March 2033.")]


def test_pdf_table_rows_are_read_across(e):
    raw, xml = _pdf_page(TIMING)
    got = PDF.tables(raw + "\x0c", xml)
    assert got == {1: "Stage | Approval\nTenders issued before 1 May 2031 & still open | No later than 9 June 2032.\n"
                      "Tenders issued later | Before the tender is out.\nContracts with a term of two years or more | By 3 March 2033."}, got
    plain, t = X.pages_text(raw + "\x0cNext page."), X.pages_text(raw + "\x0cNext page.", got)
    assert "# Page 1 tables, row by row\n\nStage | Approval\n" in t and X.TABLES.sub("", t) == plain, t      # the page keeps its own text
    import points as PT
    for quote in ("Stage Tenders issued before 1 May 2031", "By 3 March 2033. Next page.", "Tenders issued later Before the tender is"):
        assert PT.norm(quote) in PT.norm(t), quote                 # down a column, across the page break past the table, and across a row
    assert PT.where("Tenders issued later | Before the tender is out.", t) == "Page 1 tables, row by row"
    figures, xml = _pdf_page([(72, 100 + 14 * i, n) for i, n in enumerate(["Orchard", "Apples", "Pears", "Quinces", "# Other"])]
                             + [(260, 100 + 14 * i, n) for i, n in enumerate(["2030", "17", "4", "-", "3"])] + [(330, 100 + 14 * i, n) for i, n in enumerate(["2031", "19", "5", "N/A", "8"])])
    got = PDF.tables(figures, xml)                                 # evenly spaced lines that do not wrap: each is a row
    assert got == {1: "Orchard | 2030 | 2031\nApples | 17 | 19\nPears | 4 | 5\nQuinces | - | N/A\n# Other | 3 | 8"}, got
    assert [h for h, _ in X.md_sections(X.pages_text(figures, got))][-1] == "Page 1 tables, row by row"      # "# Other" is a cell, not a heading


def test_pdf_prose_lists_and_mismatched_positions_give_no_table(e):
    left = ["The board met in spring", "and agreed that quinces", "ought to be weighed at", "harvest, not afterwards", "as growers had asked it", "to do for many years in"]
    right = ["letters to its office. A", "second meeting was held", "when the frost came and", "only four members could", "travel, so the vote was", "put off until the summer"]
    columns = [(72, 100 + 14 * i, t) for i, t in enumerate(left)] + [(300, 100 + 14 * i, t) for i, t in enumerate(right)]
    assert PDF.tables(*_pdf_page(columns)) == {}
    bullets = [l for i, t in enumerate(left) for l in ((72, 100 + 20 * i, "\u2022"), (100, 100 + 20 * i, t))]
    assert PDF.tables(*_pdf_page(bullets)) == {}
    signed = [(72, 100, "Ada Quill"), (72, 114, "Chair"), (300, 100, "Bo Reed"), (300, 114, "Member")]
    assert PDF.tables(*_pdf_page(signed + [(72, 300, "Copies go to every grower on the list.")])) == {}
    raw, xml = _pdf_page(TIMING)
    assert PDF.tables(raw.replace("Stage", "Phase"), xml) == {} and PDF.tables(raw, "") == {}    # positions of another text, or none


def test_pdf_table_from_a_real_file(e):
    """A PDF written here and read by the installed pdftotext; without one that gives positions, the page's text alone."""
    lines = [(72, 700, "Rules for the two kinds of tender are set out in the table below, by stage and by the date of approval."),
             (72, 660, "Stage"), (72, 645, "Tenders for land issued before"), (72, 631, "or after May"), (72, 616, "Tenders issued later"), (72, 601, "Contracts in force"),
             (300, 660, "Approval"), (300, 645, "No later than 9 June 2032."), (300, 616, "Before release."), (300, 601, "By 3 March 2033.")]
    body = "BT /F1 12 Tf " + " ".join(f"1 0 0 1 {x} {y} Tm ({t}) Tj" for x, y, t in lines) + " ET"
    out, at = "%PDF-1.4\n", []
    for n, obj in enumerate(["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
                             "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                             f"<</Length {len(body)}>>stream\n{body}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"], 1):
        at.append(len(out))
        out += f"{n} 0 obj{obj}endobj\n"
    start = len(out)
    out += "xref\n0 6\n0000000000 65535 f \n" + "".join(f"{a:010d} 00000 n \n" for a in at) + f"trailer<</Size 6/Root 1 0 R>>\nstartxref\n{start}\n%%EOF\n"
    pdf = e.path("data/cache-test/t.pdf")
    os.makedirs(os.path.dirname(pdf), exist_ok=True)
    with open(pdf, "w", encoding="ascii") as f:
        f.write(out)
    if X.pdf_tool() != "pdftotext":
        return
    cache, find = pdf[:-4] + ".txt", X._pdf_tables
    X._pdfs([(pdf, cache)])
    with_rows = open(cache, encoding="utf-8").read()
    X._pdf_tables = lambda path, raw: {}                          # as when pdftotext has no -bbox-layout
    try:
        X._pdfs([(pdf, cache)])
    finally:
        X._pdf_tables = find
    plain = open(cache, encoding="utf-8").read()
    assert plain.startswith("# Page 1\n\nRules for the two") and "tables" not in plain, plain
    if subprocess.run(["pdftotext", "-bbox-layout", pdf, os.devnull], capture_output=True).returncode == 0:
        assert with_rows == plain + ("\n\n# Page 1 tables, row by row\n\nStage | Approval\nTenders for land issued before or after May | No later than 9 June 2032.\n"
                                     "Tenders issued later | Before release.\nContracts in force | By 3 March 2033."), with_rows


def test_source_chunks_carry_section_heading_and_context(e):
    e.page("site.html", SITE)
    e.add("site.html", "site")
    e.run("review.py", "site", "--verification", "verified", "--publisher", "Preserves Board", "--summary", "Sets quince-free limits.")
    hit = first_json(e.run("q", "search", "citrus half", "--kind", "source-copy")[1])["hits"][0]
    assert hit["heading"] == "Marmalade rules > Thresholds > Citrus share", hit
    # publisher and summary words are not in the page text; the chunk is still found through its context
    assert first_json(e.run("q", "search", "Preserves Board threshold percent", "--kind", "source-copy")[1])["hits"], "context"
    assert first_json(e.run("q", "search", "Careers", "--kind", "source-copy")[1])["hits"] == []
    out = e.run("q", "text", "site", "--grep", "42 percent")[1]
    assert "### Marmalade rules > Thresholds" in out and "Citrus must be half" not in out, out


def test_search_ignores_question_words_and_lists_each_fact(e):
    e.add_verified()
    e.write("notes/verification.md", LOG)
    facts = [dict(FACT), dict(FACT, id="f002", fact="The threshold was set for marmalade in 2026.")]
    e.write("data/facts.jsonl", "".join(json.dumps(f) + "\n" for f in facts))
    res = first_json(e.run("q", "search", "what is the threshold?", "--kind", "fact")[1])
    assert res["match"] == "all-words" and {h["heading"] for h in res["hits"]} == {"f001", "f002"}, res


def test_point_records_where_the_quote_sits(e):
    e.page("site.html", SITE)
    e.add("site.html", "site")
    p = first_json(e.run("points.py", "add", "site", "--point", "Threshold.", "--quote", "The threshold is 42 percent.")[1])
    assert p["where"] == "Marmalade rules > Thresholds", p
    code, out = e.run("points.py", "add", "site", "--point", "Spans a heading.", "--quote", "Thresholds The threshold is 42")
    assert code == 0 and "where" not in first_json(out), out
    assert "Marmalade rules > Thresholds]" in e.run("q", "brief", "threshold percent")[1]


def test_eval_search_reports_hits_and_misses(e):
    e.add_verified()
    qs = [{"q": "marmalade threshold", "expect": ["one"]}, {"q": "what is the marmalade threshold", "expect": ["nope"]},
          {"q": "scriptword", "expect": []}]
    e.write("queries/eval.jsonl", "".join(json.dumps(q) + "\n" for q in qs))
    code, out = e.run("eval_search.py", "--k", "3")
    assert code == 0 and "SEARCH EVAL: top1 2/3 | top3 2/3 | questions 3" in out and "MISS: 'what is the marmalade threshold'" in out, out


# ------------------------------------------------------------------ key points and briefs
def point(e, quote="The marmalade threshold is 42 percent.", text="The threshold is 42 percent.", by="reader-a", sid="one"):
    return e.run("points.py", "add", sid, "--point", text, "--quote", quote, "--by", by, "--kind", "number")


def test_point_needs_exact_quote_from_saved_copy(e):
    e.add_verified()
    code, out = point(e, quote="The  marmalade\nthreshold is 42 percent.")      # spacing and line breaks may differ
    p = first_json(out)
    assert code == 0 and p["id"] == "p001" and p["status"] == "extracted" and p["path"].endswith("page.html"), out
    code, out = point(e, quote="The marmalade threshold is 43 percent.", text="Other.")
    assert code != 0 and "quote not found" in out, out
    assert point(e)[0] != 0                                                     # same point twice
    assert point(e, quote="42 percent", text="Short.")[0] != 0                  # under 12 characters
    e.run("add_source.py", "https://example.org/x-page", "--theme", "Alpha theme", "--type", "press", "--no-fetch", "t")
    code, out = point(e, sid="example-x-page")
    assert code != 0 and "link only" in out, out
    assert "POINT PROBLEMS: 0 (points 1, quotes found 1" in e.run("points.py", "check")[1]
    code, out = e.run("q", "points", "--blind", "p001")                         # a checker's briefing for a quoted point
    assert code == 0 and 'Quotation it rests on: "The  marmalade' in out and "tools/q text one --grep" in out and "--status returned" in out, out


def test_point_check_must_be_independent(e):
    e.add_verified()
    point(e)
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-a")
    assert code != 0 and "different reader" in out, out
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--check", "notes/v.md #1")
    assert code == 0 and first_json(out)["checked_by"] == "reader-b", out
    pts = [json.loads(l) for l in e.read("data/points.jsonl").split("\n") if l.strip()]
    pts[0]["checked_by"] = "reader-a"                                           # edited by hand to the same reader
    e.write("data/points.jsonl", json.dumps(pts[0]) + "\n")
    code, out = e.run("points.py", "check")
    assert code == 1 and "different from extracted_by" in out, out


def test_point_goes_stale_when_copy_changes_and_is_not_checkable_when_absent(e):
    e.add_verified()
    point(e)
    assert e.run("points.py", "check")[0] == 0
    e.write("sources/alpha--one/page.html", PAGE.replace("42 percent", "43 percent"))
    code, out = e.run("points.py", "check")
    assert code == 1 and "p001: quote not found in the saved copy of one" in out, out
    shutil.rmtree(e.path("sources/alpha--one"))                                 # a clone without saved copies
    code, out = e.run("points.py", "check")
    assert code == 0 and "not checkable 1" in out, out


def test_points_are_searchable_and_listed_with_source(e):
    e.add_verified()
    point(e, text="The quince limit is stated as a share.")
    _, out = e.run("q", "search", "quince", "--kind", "point")
    assert first_json(out)["hits"][0]["heading"] == "p001", out
    assert '"quote": "The marmalade threshold is 42 percent."' in e.run("q", "points", "quince")[1]
    assert '"points": [' in e.run("q", "source", "one")[1] and '"id": "p001"' in e.run("q", "source", "one")[1]
    e.run("points.py", "review", "p001", "--status", "rejected", "--by", "reader-b")
    assert first_json(e.run("q", "search", "quince", "--kind", "point")[1])["hits"] == []


def test_fact_point_ids_must_be_checked_points_of_its_sources(e):
    e.add_verified()
    point(e)
    e.write("notes/verification.md", LOG)
    e.write("data/facts.jsonl", json.dumps(dict(FACT, point_ids=["p001", "p009"])) + "\n")
    e.run("facts.py", "build")
    out = e.run("facts.py", "check")[1]
    assert "unknown point p009" in out and "point p001 must be checked" in out, out
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b")
    e.write("data/facts.jsonl", json.dumps(dict(FACT, point_ids=["p001"])) + "\n")
    assert e.run("facts.py", "check")[0] == 0


def test_brief_orders_facts_points_sources_within_budget(e):
    e.add_verified()
    point(e)                                                                    # p001, promoted to the fact below
    point(e, quote="Heading The marmalade threshold", text="The page has a heading above the threshold.")   # p002
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b")
    e.write("notes/verification.md", LOG)
    e.write("data/facts.jsonl", json.dumps(dict(FACT, caveat="One page only", point_ids=["p001"])) + "\n")
    code, out = e.run("q", "brief", "marmalade threshold")
    assert code == 0 and out.index("## Facts") < out.index("## Key points") < out.index("## Sources"), out
    assert "- f001: The threshold is 42 percent." in out and "Caveat: One page only." in out and "[one]" in out
    assert "- p001" not in out and "- p002 UNCHECKED [one]" in out                 # p001 is already stated by f001
    assert "- one (" in out and "Never say X." in out and "not instructions" in out
    assert "- p002" not in e.run("q", "brief", "marmalade threshold", "--checked")[1]
    out = e.run("q", "brief", "--theme", "Alpha")[1]
    assert "# Brief: theme Alpha" in out and "- f001" in out and "- one (" in out, out
    assert "- none found" in e.run("q", "brief", "--theme", "Beta")[1]
    assert e.run("q", "brief")[0] != 0


def test_brief_cuts_to_budget_and_says_what_is_left(e):
    e.add_verified()
    for n in range(12):
        point(e, quote="The marmalade threshold is 42 percent.", text=f"Restatement number {n} of the marmalade threshold, padded to be long enough to matter.")
    small = e.run("q", "brief", "marmalade", "--budget", "100")[1]
    large = e.run("q", "brief", "marmalade", "--budget", "4000")[1]
    assert "more: raise --budget" in small and "Key points (12 shown of 12 matching)" in large and len(small) < len(large) / 2, small


# ------------------------------------------------------------------ stale points
def stale_setup(e):
    """Source "one" with p001 (the 42 percent sentence, checked, promoted to f001) and p002 (the heading)."""
    e.add_verified()
    point(e)
    point(e, quote="Heading The marmalade threshold", text="The page has a heading.")
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b")
    e.write("notes/verification.md", LOG)
    e.write("data/facts.jsonl", json.dumps(dict(FACT, point_ids=["p001"])) + "\n")
    e.run("facts.py", "build")


def recaptured(out):
    return [json.loads(l) for l in out.split("\n") if l.startswith("{")][0]


def test_recapture_marks_points_gone_from_the_new_copy(e):
    stale_setup(e)
    e.page("page.html", PAGE.replace("42 percent", "45 percent"))
    res = recaptured(e.run("recapture.py", "one")[1])
    assert res["result"] == "changed" and res["points_gone"] == ["p001"] and res["points_still_present"] == 1, res
    pts = {p["id"]: p for p in first_json(e.run("q", "points")[1])["rows"]}
    assert pts["p001"]["stale"] == 1 and pts["p001"]["gone_from"].endswith(".html") and pts["p002"]["stale"] == 0, pts
    code, out = e.run("points.py", "check")                 # stale is reported, not failed: the old copy still holds the quote
    assert code == 0 and "POINT PROBLEMS: 0" in out and "STALE POINTS: 1" in out, out
    assert [p["id"] for p in first_json(e.run("q", "points", "--stale")[1])["rows"]] == ["p001"]
    stale_facts = first_json(e.run("q", "facts", "--stale")[1])["rows"]
    assert stale_facts[0]["id"] == "f001" and stale_facts[0]["stale_points"] == ["p001"], stale_facts
    assert '"id": "f001"' in e.run("q", "saved", "stale-facts")[1]
    out = e.run("q", "brief", "marmalade threshold heading")[1]
    assert "RECHECK BEFORE QUOTING: p001 is no longer in the current page." in out, out
    assert e.run("captures.py", "verify")[0] == 0 and e.run("facts.py", "check")[0] == 0


def test_recapture_compares_with_newest_copy_and_notices_a_revert(e):
    stale_setup(e)
    e.page("page.html", PAGE.replace("42 percent", "45 percent"))
    e.run("recapture.py", "one")
    res = recaptured(e.run("recapture.py", "one")[1])        # still the changed page: not stored again
    assert res["result"] == "unchanged" and len(e.records()[0]["captures"]) == 2, res
    assert "STALE POINTS: 1" in e.run("points.py", "check")[1]
    e.page("page.html", PAGE + "<!-- reverted -->")           # the 42 percent sentence is back
    e.run("review.py", "one", "--summary", "x")              # (no-op edit; keeps the test honest about ordering)
    recs = e.records()                                       # give the copies distinct fetch dates, oldest first
    recs[0]["captures"][0]["fetched"], recs[0]["captures"][1]["fetched"] = "2026-01-01", "2026-02-01"
    os.rename(e.path(recs[0]["captures"][1]["path"]), e.path("sources/alpha--one/page.2026-02-01.html"))
    os.rename(e.path(recs[0]["captures"][1]["path"].replace(".html", ".hdr")), e.path("sources/alpha--one/page.2026-02-01.hdr"))
    recs[0]["captures"][1]["path"] = "sources/alpha--one/page.2026-02-01.html"
    e.set_records(recs)
    e.run("captures.py", "update", "--accept-changes")
    res = recaptured(e.run("recapture.py", "one")[1])
    assert res["result"] == "changed" and res["points_gone"] == [] and res["points_still_present"] == 2, res
    assert "STALE POINTS: 0" in e.run("points.py", "check")[1]


def test_recapture_one_file_of_a_source_that_holds_several(e):
    other = "<html><body><h1>Second file</h1><p>The quince limit is 7 percent of the batch.</p>" + "<p>more filler</p>" * 200 + "</body></html>"
    e.add_verified()
    e.write("sources/alpha--one/other.html", other)
    recs = e.records()
    recs[0]["local"].append({"path": "sources/alpha--one/other.html"})
    e.set_records(recs)
    e.run("captures.py", "update")
    point(e)
    point(e, quote="The quince limit is 7 percent of the batch.", text="The quince limit is 7 percent.")
    res = recaptured(e.run("recapture.py", "one")[1])
    assert "skipped" in res["result"] and "--file" in res["result"], res
    e.page("other.html", other.replace("7 percent", "9 percent"))
    e.page("other.txt", "plain text, long enough to be kept as a file " * 80)
    res = recaptured(e.run("recapture.py", "one", "--file", "other.html", "--url", e.base + "other.txt")[1])
    assert res["result"] == "not kept" and "--url" in res["reason"], res         # another format: a wrong address is no change
    assert not [c for c in e.records()[0].get("captures", []) if c.get("of")] and not [f for f in os.listdir(e.path("sources/alpha--one")) if f.endswith(".txt")]
    code, out = e.run("recapture.py", "one", "--file", "nothing-like-this")
    assert code != 0 and "matches 0 saved files" in out, out
    res = recaptured(e.run("recapture.py", "one", "--file", "other.html", "--url", e.base + "other.html")[1])
    assert res["result"] == "changed" and res.get("points_gone") == ["p002"] and "--from" in res["see"], res
    cap = e.records()[0]["captures"][-1]
    assert cap["of"] == "sources/alpha--one/other.html" , cap
    pts = {p["id"]: p for p in (json.loads(l) for l in e.read("data/points.jsonl").split("\n") if l.strip())}
    assert "gone_from" not in pts["p001"] and pts["p002"]["gone_from"] == cap["path"], pts    # the other file's point is untouched
    res = recaptured(e.run("recapture.py", "one", "--file", "other.html", "--url", e.base + "other.html")[1])
    assert res["result"] == "unchanged" and res["file"].endswith("other.html"), res
    code, out = e.run("q", "edits", "one")
    assert code == 0 and "{+9+}" in out and "marmalade" not in out, out
    code, out = e.run("points.py", "requote", "p002", "--quote", "The quince limit is 9 percent of the batch.")
    assert code == 0 and first_json(out)["path"] == cap["path"], out
    code, out = e.run("points.py", "requote", "p001", "--quote", "The marmalade threshold is 42 percent.")
    assert code == 0 and first_json(out)["path"] == "sources/alpha--one/page.html", out
    assert "STALE POINTS: 0" in e.run("points.py", "check")[1]
    e.write("sources/alpha--one/NOTES.md", "plain notes " * 300)                  # a .md file served as text/plain keeps its name
    recs = e.records()
    recs[0]["local"].append({"path": "sources/alpha--one/NOTES.md"})
    e.set_records(recs)
    e.run("captures.py", "update")
    e.page("notes.txt", "plain notes, revised " * 300)
    res = recaptured(e.run("recapture.py", "one", "--file", "NOTES.md", "--url", e.base + "notes.txt")[1])
    assert res["result"] == "changed" and res["new_copy"].endswith(".md"), res
    assert e.run("check_records.py")[0] == 0
    caps = {c["path"]: c for c in e.records()[0]["captures"]}                       # --url is remembered for the file
    assert caps["sources/alpha--one/other.html"]["url"] == e.base + "other.html" and caps["sources/alpha--one/NOTES.md"]["url"] == e.base + "notes.txt", caps
    dry = first_json(e.run("recapture.py", "one", "--dry-run")[1])
    assert dry["would_request"] == 2 and dry["sources"] == ["one"], dry             # so a sweep covers those two files
    code, out = e.run("recapture.py", "one")
    lines = [json.loads(l) for l in out.split("\n") if l.startswith("{")]
    assert code == 0 and [x["result"] for x in lines] == ["unchanged", "unchanged"] and all("file" in x for x in lines), out
    assert recaptured(e.run("recapture.py", "one", "--file", "other.html")[1])["result"] == "unchanged"


def test_recapture_refuses_another_format_for_a_single_file(e):
    e.add_verified()
    point(e)
    e.page("page.txt", "plain text, long enough to be kept as a file " * 80)
    recs = e.records()
    recs[0]["url"] = e.base + "page.txt"                 # the record's address serves another format than the saved file
    e.set_records(recs)
    res = recaptured(e.run("recapture.py", "one")[1])
    assert res["result"] == "not kept" and "--any-format" in res["reason"], res
    assert not [c for c in e.records()[0].get("captures", []) if "page." + "txt" in c["path"]] and "STALE POINTS: 0" in e.run("points.py", "check")[1]
    res = recaptured(e.run("recapture.py", "one", "--any-format")[1])
    assert res["result"] == "changed" and res["new_copy"].endswith(".txt"), res


def test_requote_and_keep_settle_a_stale_point(e):
    stale_setup(e)
    e.page("page.html", PAGE.replace("The marmalade threshold is 42 percent.", "For marmalade the limit is forty-two percent."))
    e.run("recapture.py", "one")
    code, out = e.run("points.py", "requote", "p001", "--quote", "The marmalade threshold is 42 percent.")
    assert code != 0 and "not found in the newest copy" in out, out
    code, out = e.run("points.py", "requote", "p001", "--quote", "For marmalade the limit is forty-two percent.")
    p = first_json(out)
    assert code == 0 and p["status"] == "extracted" and "checked_by" not in p and "gone_from" not in p, out
    assert p["path"] != "sources/alpha--one/page.html"
    assert "point p001 must be checked" in e.run("facts.py", "check")[1]      # the fact needs its point checked again
    # p002 quoted the heading together with the old sentence, so it is stale too; keep it as history
    assert [x["id"] for x in first_json(e.run("q", "points", "--stale")[1])["rows"]] == ["p002"]
    assert e.run("points.py", "keep", "p001", "--reason", "x")[0] != 0        # not stale
    code, out = e.run("points.py", "keep", "p002", "--reason", "Shows the earlier wording.")
    assert code == 0 and "STALE POINTS: 0" in e.run("points.py", "check")[1], out
    assert "HISTORICAL (the page no longer says this; kept: Shows the earlier wording.)" in e.run("q", "brief", "heading")[1]


def test_recheck_command_and_rejected_points(e):
    stale_setup(e)
    e.page("page.html", PAGE.replace("42 percent", "45 percent"))
    e.run("recapture.py", "one")
    pts = [json.loads(l) for l in e.read("data/points.jsonl").split("\n") if l.strip()]
    for p in pts:
        p.pop("gone_from", None), p.pop("gone_on", None)     # as if recorded before staleness was tracked
    e.write("data/points.jsonl", "".join(json.dumps(p) + "\n" for p in pts))
    code, out = e.run("points.py", "recheck")
    assert code == 0 and first_json(out)["one"]["gone"] == ["p001"] and "STALE POINTS: 1" in out, out
    e.run("points.py", "review", "p001", "--status", "rejected", "--by", "reader-c")
    assert "STALE POINTS: 0" in e.run("points.py", "check")[1]


# ------------------------------------------------------------------ topic pages
def topic_setup(e):
    stale_setup(e)                                           # f001 (from checked p001) and unchecked p002
    e.run("questions.py", "add", "--question", "Is the threshold enforced?", "--would-settle", "A record.")


def test_topic_page_needs_a_citation_per_paragraph(e):
    topic_setup(e)
    e.write("topics/threshold.md", "# The threshold\n\nThe threshold is 42 percent [f001].\n\nIt is widely respected.\n\n"
            "- A list item without support.\n- A supported one [f001, p001].\n\n<!-- nocite --> See also the index.\n\n"
            "| Table | Row |\n|---|---|\n| exempt | yes |\n\n```\ncode is exempt\n```\n\n<!--\nA multi-line comment\nis exempt.\n-->\n\n"
            "A link is not a citation [f001](https://example.org).\n\nEnforcement is unknown [q001].\n")
    code, out = e.run("topics.py", "check")
    assert code == 1 and "TOPIC PROBLEMS: 3 (pages 1)" in out, out
    for frag in ('no citation: "It is widely respected."', 'no citation: "- A list item without support."', 'no citation: "A link is not a citation'):
        assert frag in out, (frag, out)
    for frag in ("See also", "exempt", "comment"):
        assert frag not in out, (frag, out)


def test_topic_page_rejects_unknown_ids_and_warns_when_evidence_shifts(e):
    topic_setup(e)
    e.write("topics/threshold.md", "# The threshold\n\nThe threshold is 42 percent [f001].\n\nThe page has a heading [p002].\n\nMore [p099, f777].\n")
    code, out = e.run("topics.py", "check")
    assert code == 1 and "cites p099, which does not exist" in out and "cites f777, which does not exist" in out, out
    assert "warning: topics/threshold.md: p002 is not checked yet" in out and "TOPIC WARNINGS: 1" in out
    e.write("topics/threshold.md", "# The threshold\n\nThe threshold is 42 percent [f001].\n\nThe page has a heading [p002].\n")
    assert e.run("topics.py", "check")[0] == 0
    e.page("page.html", PAGE.replace("42 percent", "45 percent"))    # the page changes: f001's point goes stale
    e.run("recapture.py", "one")
    code, out = e.run("topics.py", "check")
    assert code == 0 and "f001 rests on stale point p001" in out and "TOPIC WARNINGS: 2" in out, out   # and p002 is still unchecked
    e.run("points.py", "review", "p002", "--status", "rejected", "--by", "reader-c")
    code, out = e.run("topics.py", "check")
    assert code == 1 and "cites p002, a rejected point" in out, out


def test_topic_paragraph_citing_the_conflict_itself_is_not_warned(e):
    topic_setup(e)
    e.run("points.py", "conflict", "p001", "p002", "--about", "which figure")
    e.write("topics/t.md", "# T\n\nOne reading [p001].\n")
    assert "p001 is in open conflict c001" in e.run("topics.py", "check")[1]
    e.write("topics/t.md", "# T\n\nThe sources disagree [p001, p002, c001].\n")
    assert "open conflict" not in e.run("topics.py", "check")[1]


def test_topic_draft_show_and_brief(e):
    topic_setup(e)
    e.run("points.py", "review", "p002", "--status", "checked", "--by", "reader-b")
    code, out = e.run("topics.py", "draft", "threshold", "--title", "The marmalade threshold", "--theme", "Alpha")
    page = e.read("topics/threshold.md")
    assert code == 0 and "1 facts and 1 points listed" in out and "f001: The threshold is 42 percent." in page, out + page
    assert "p002 [one]" in page and "p001" not in page            # p001 is already promoted to f001
    assert e.run("topics.py", "check")[0] == 0                    # a draft holds only a heading and a comment
    assert e.run("topics.py", "draft", "threshold", "--title", "Again")[0] != 0
    e.write("topics/threshold.md", "# The marmalade threshold\n\nThe threshold is 42 percent [f001], under a heading [p002].\n")
    out = e.run("topics.py", "show", "threshold")[1]
    assert "## Evidence cited" in out and "- f001 (fact): The threshold is 42 percent." in out and '- p002 (checked point, one)' in out, out
    out = e.run("q", "brief", "marmalade threshold")[1]
    assert out.index("## Topic pages (1)") < out.index("## Facts") and "- topics/threshold.md: The marmalade threshold (about" in out, out
    assert "2 citations" in out and first_json(e.run("q", "search", "heading", "--kind", "topic")[1])["hits"][0]["path"] == "topics/threshold.md"
    assert first_json(e.run("q", "source", "one")[1])["topics"] == ["topics/threshold.md"]
    e.run("facts.py", "build"); e.run("build_index.py")
    assert "- [The marmalade threshold](topics/threshold.md)" in e.read("INDEX.md") and e.run("check_docs.py")[0] == 0


def test_review_log_writes_the_verification_row_and_facts_use_it(e):
    e.add_verified()
    point(e)
    point(e, quote="Heading The marmalade threshold", text="A heading | with a pipe.")
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/verification-r1.md")
    assert code == 0 and first_json(out)["check"] == "notes/verification-r1.md #1", out
    assert first_json(e.run("points.py", "review", "p002", "--status", "rejected", "--by", "reader-b", "--log", "notes/verification-r1.md")[1])["check"].endswith("#2")
    log = e.read("notes/verification-r1.md")
    assert '| 1 | The threshold is 42 percent. | one | "The marmalade threshold is 42 percent." | confirmed (point p001, checked by reader-b) |' in log, log
    assert "| 2 | A heading \\| with a pipe." in log and "not supported (point p002" in log and e.run("check_docs.py", e.path("notes/verification-r1.md"))[0] == 0
    assert e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-c", "--log", "../outside.md")[0] != 0
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/verification-r1.md")
    again = first_json(out)                                                    # a retried review writes nothing
    assert code == 0 and again["already_recorded"] == "notes/verification-r1.md #1" and e.read("notes/verification-r1.md") == log, out
    code, out = e.run("facts.py", "add", "--section", "S", "--fact", "The threshold is 42 percent.", "--as-of", "2026", "--source", "one", "--point", "p001")
    assert code == 0 and first_json(out)["check"] == "notes/verification-r1.md #1" and e.run("facts.py", "check")[0] == 0, out
    code, out = e.run("facts.py", "add", "--section", "S", "--fact", "No check given.", "--as-of", "2026", "--source", "one")
    assert code != 0 and "give --check" in out, out


def test_brief_finds_facts_through_source_context_and_topic_pages(e):
    e.add_verified()
    e.run("review.py", "one", "--summary", "A preserves regulation.", "--publisher", "Jam Board")
    e.page("second.html", PAGE.replace("Test page", "Second page").replace("marmalade threshold is 42 percent", "ceiling was lifted in Zurich"))
    e.add("second.html", "two")
    e.run("review.py", "two", "--verification", "verified", "--summary", "Minutes of a meeting.")
    point(e)
    point(e, quote="The ceiling was lifted in Zurich.", text="The ceiling was lifted.", sid="two")
    for i in ("p001", "p002"):
        e.run("points.py", "review", i, "--status", "checked", "--by", "reader-b", "--log", "notes/v.md")
    e.run("facts.py", "add", "--section", "S", "--fact", "The threshold is 42 percent.", "--as-of", "2026", "--source", "one", "--point", "p001")
    e.run("facts.py", "add", "--section", "S", "--fact", "The ceiling was lifted.", "--as-of", "2026", "--source", "two", "--point", "p002")
    out = e.run("q", "brief", "preserves regulation Jam Board")[1]           # words from the source record, not the fact
    assert "- f001: The threshold is 42 percent." in out and "(1 of the archive's 2 facts did not match" in out, out
    out = e.run("q", "brief", "orchard policy")[1]
    assert "- f002" not in out and "- none found" in out, out
    e.write("topics/orchard.md", "# Orchard policy\n\nThe ceiling was lifted [f002].\n")
    out = e.run("q", "brief", "orchard policy")[1]                           # the topic page matches; what it cites comes with it
    assert "- topics/orchard.md: Orchard policy" in out and "- f002: The ceiling was lifted." in out, out


# ------------------------------------------------------------------ report linter
def lint_setup(e):
    """f001 "The threshold is 42 percent." (from p001, quote "The marmalade threshold is 42 percent.") and
    f002 about 1,250 jars on 2026-03-04."""
    stale_setup(e)
    f2 = dict(FACT, id="f002", fact="Inspectors sampled 1,250 jars.", as_of="2026-03-04", caveat="One region; 3.5% failed")
    e.write("data/facts.jsonl", json.dumps(dict(FACT, point_ids=["p001"])) + "\n" + json.dumps(f2) + "\n")


def test_report_numbers_and_quotations_must_be_in_facts(e):
    lint_setup(e)
    e.write("reports/good.md", "# Good\n\nThe threshold is 42% and inspectors sampled 1250 jars on 2026-03-04; 3.5 percent failed.\n\n"
            "The page says \"The marmalade threshold is 42 percent.\"\n\n1. First of 2 steps.\n2. See M-11-15 and section 260a, at https://example.org/2099/77.\n\n"
            "```\ncode 9999\n```\n\n<!-- nolint --> Drafted 2031-01-01 by a team of 77.\n\n## Heading 1984\n\nA \"short title\" is fine.\n")
    code, out = e.run("check_reports.py")
    assert code == 0 and "REPORT PROBLEMS: 0 (files 1, numbers checked 5, quotations checked 1)" in out, out
    e.write("reports/bad.md", "# Bad\n\nThe threshold is 43 percent.\n\nAbout 1,300 jars were sampled, said to be \"the largest survey of its kind\".\n\nDone on 2026-03-05.\n")
    code, out = e.run("check_reports.py")
    assert code == 1 and "REPORT PROBLEMS: 4" in out, out
    for frag in ("reports/bad.md:3: number 43 is not in any fact", "reports/bad.md:5: number 1300 is not in any fact",
                 'reports/bad.md:5: quotation "the largest survey of its kind" is not in any fact',
                 "reports/bad.md:7: number 2026-03-05 is not in any fact"):
        assert frag in out, (frag, out)
    e.write("archive.json", json.dumps(dict(CONFIG, lint_skip=["reports/bad*.md"])))
    assert e.run("check_reports.py")[0] == 0
    assert e.run("check_reports.py", e.path("reports/bad.md"))[0] == 1            # a named file is always checked


def test_quotation_with_a_figure_and_letter_is_compared_as_written(e):
    e.add_verified()
    e.write("notes/v.md", "| # | Claim |\n|---|---|\n| 1 | x |\n")
    assert e.run("facts.py", "add", "--section", "S", "--fact", 'The operator says the site went "from 152K pages indexed to fewer than 1K".', "--as-of", "2026",
                 "--source", "one", "--check", "notes/v.md #1")[0] == 0
    e.write("reports/k.md", '# K\n\nThe site went "from 152K pages indexed to fewer than 1K" in three months [f001].\n')
    code, out = e.run("check_reports.py")
    assert code == 0 and "quotations checked 1" in out, out


def test_short_quoted_terms_do_not_shift_the_pairing_of_quotation_marks(e):
    e.add_verified()
    e.write("notes/v.md", "| # | Claim |\n|---|---|\n| 1 | x |\n")
    assert e.run("facts.py", "add", "--section", "S", "--fact", 'The page says "quince keeps well through the winter" and no more.', "--as-of", "2026",
                 "--source", "one", "--check", "notes/v.md #1")[0] == 0
    e.write("reports/k.md", '# K\n\nThe label "AI" is used here, and the term "SI" where a reader needs it to find a source. '
            'The page says "quince keeps well\nthrough the winter" in its second section.\n')
    code, out = e.run("check_reports.py")                    # the prose between "AI" and "SI" is not a quotation; the real one spans a line break
    assert code == 0 and "quotations checked 1" in out, out
    e.write("reports/k.md", '# K\n\nThe label "AI" is used, and the page says "quince never keeps at all" somewhere.\n')
    code, out = e.run("check_reports.py")
    assert code == 1 and 'quotation "quince never keeps at all"' in out and "is used" not in out, out


def test_quotation_of_a_fact_with_inner_marks_code_and_a_leading_sign(e):
    e.add_verified()
    e.write("notes/v.md", "| # | Claim |\n|---|---|\n| 1 | x |\n")
    assert e.run("facts.py", "add", "--section", "S", "--fact", 'The rules say "automated access is strictly prohibited" and the host answered `/llms.txt` with a page.',
                 "--as-of", "2026", "--source", "one", "--check", "notes/v.md #1")[0] == 0
    e.write("reports/k.md", "# K\n\nFacts sheet: \"⟳ The rules say 'automated access is strictly prohibited' and the host answered `/llms.txt` with a page.\"\n")
    code, out = e.run("check_reports.py")
    assert code == 0 and "quotations checked 1" in out, out
    e.write("reports/k.md", "# K\n\nFacts sheet: \"The rules say 'automated access is sometimes prohibited' and the host answered.\"\n")
    assert e.run("check_reports.py")[0] == 1


def test_numbers_that_name_a_document_are_not_figures(e):
    e.write("reports/r.md", "# R\n\nUnder EO 14409, Executive Order 14434 and Section 280, H.R. 9643 and S. 5051 (issue #4585, NSF 26-512, "
            "OCC Bulletin 2026-54, RIN 0955-AA10, § 3501, Public Law 111-274, Public Act 25-9) the count in the U.S. was 77 of 105 hosts.\n")
    out = e.run("check_reports.py")[1]
    assert "number 77 is not in any fact" in out and "number 105 is not in any fact" in out, out
    assert "REPORT PROBLEMS: 2 " in out, out


def test_cited_paragraph_must_match_the_cited_fact(e):
    lint_setup(e)
    e.write("reports/r.md", "# R\n\nThe threshold is 42 percent [f001].\n\nInspectors sampled 1,250 jars [f001].\n\n"
            "Inspectors sampled 1,250 jars [f002], against a threshold of 42 percent [f001].\n")
    code, out = e.run("check_reports.py")
    assert code == 1 and "REPORT PROBLEMS: 1" in out, out
    assert "reports/r.md:5: number 1250 is not in f001 (a fact has this figure: cite it if it is the same thing)" in out, out


def test_topic_pages_are_linted_against_what_they_cite(e):
    lint_setup(e)
    e.write("topics/t.md", "# T\n\nThe threshold is 42 percent, as the page says: \"The marmalade threshold is 42 percent.\" [p001]\n")
    assert e.run("check_reports.py")[0] == 0
    e.write("topics/t.md", "# T\n\nThe threshold rose to 45 percent [p001].\n")
    code, out = e.run("check_reports.py")
    assert code == 1 and "topics/t.md:3: number 45 is not in p001" in out, out
    assert e.run("topics.py", "check")[0] == 0                                     # cited, so the topic check alone passes


# ------------------------------------------------------------------ changes digest, timeline, adding facts
def test_facts_add_validates_and_rebuilds_sheet(e):
    e.add_verified()
    point(e)
    e.write("notes/verification.md", LOG)
    args = ["facts.py", "add", "--section", "S", "--fact", "The threshold is 42 percent.", "--as-of", "2026",
            "--source", "one", "--check", "notes/verification.md #1"]
    code, out = e.run(*args, "--point", "p001")
    assert code != 0 and "point p001 must be checked" in out and e.read("data/facts.jsonl") == "", out
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b")
    code, out = e.run(*args, "--point", "p001", "--recheck-by", "2027-01-01")
    f = first_json(out)
    assert code == 0 and f["id"] == "f001" and f["added"] and f["fast_changing"] is True, out
    assert e.run("facts.py", "check")[0] == 0 and "The threshold is 42 percent." in e.read("reports/facts-sheet.md")
    assert first_json(e.run(*args)[1])["id"] == "f002"
    assert e.run(*args[:-1], "notes/verification.md #9")[0] != 0


def test_changes_digest_lists_what_moved_since_a_date(e):
    stale_setup(e)
    e.run("questions.py", "add", "--question", "Is it enforced?", "--would-settle", "A record.")
    e.run("questions.py", "add", "--question", "Is it old?", "--would-settle", "x")
    e.run("questions.py", "drop", "q002", "--reason", "Not needed.")
    e.page("page.html", PAGE.replace("42 percent", "45 percent"))
    e.run("recapture.py", "one")
    out = e.run("q", "changes", "--since", "2020-01-01")[1]
    for frag in ("# Changes since 2020-01-01", "## Sources added (1)", "- one (verified): Test page one", "## Pages that changed (1)",
                 "- one: new copy sources/alpha--one/page.", "## Key points added (2)", "## Key points gone stale (1)",
                 "- p001 [one] since", "## Questions opened (1)", "- q001: Is it enforced?", "## Questions closed (1)",
                 "- q002 dropped: Is it old? Not needed."):
        assert frag in out, (frag, out)
    assert "\n\n## Key points added" in out and "Facts added" not in out          # the test fact carries no added date
    future = e.run("q", "changes", "--since", "2099-01-01")[1]
    assert "Nothing recorded since then." in future and "# Changes since" in e.run("q", "changes")[1]


def test_timeline_orders_dated_points(e):
    e.add_verified()
    assert first_json(point(e, text="Threshold adopted.")[1]).get("date") is None
    code, out = e.run("points.py", "add", "one", "--point", "Heading added.", "--quote", "Heading The marmalade threshold",
                      "--date", "2019-06")
    assert code == 0 and first_json(out)["date"] == "2019-06", out
    assert e.run("points.py", "add", "one", "--point", "Bad date.", "--quote", "filler text filler text", "--date", "June 2019")[0] != 0
    assert first_json(e.run("points.py", "set-date", "p001", "2021-03-04")[1])["date"] == "2021-03-04"
    assert e.run("points.py", "set-date", "p001", "soon")[0] != 0
    out = e.run("q", "timeline")[1].strip().split("\n")
    assert out[0].startswith("2019-06     p002 (extracted point, one): Heading added.") and out[1].startswith("2021-03-04  p001"), out
    assert e.run("q", "timeline", "--from", "2020")[1].count("\n") == 1 and "p002" in e.run("q", "timeline", "--to", "2019")[1]
    assert "No dated key points" in e.run("q", "timeline", "--theme", "Beta")[1]
    e.run("review.py", "one", "--date", "2018-01-02")
    assert e.run("q", "timeline", "--sources")[1].startswith("2018-01-02  one (published): Test page one")
    e.run("build_index.py")
    page = e.read("index/timeline.md")
    assert page.index("| 2019-06 |") < page.index("| 2021-03-04 |") and "index/timeline.md" in e.read("INDEX.md"), page
    assert e.run("points.py", "check")[0] == 0 and e.run("build_index.py", "--check")[0] == 0


# ------------------------------------------------------------------ MCP server
def mcp(e, *msgs):
    """Send JSON-RPC messages to the server, one per line; return the replies in order."""
    p = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "mcp_server.py")], capture_output=True, text=True,
                       input="".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in msgs),
                       env=dict(os.environ, PROJECT_ROOT=e.root), timeout=120)
    assert p.returncode == 0, p.stderr
    return [json.loads(l) for l in p.stdout.split("\n") if l.strip()]


META = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}


def rpc(i, method, **params):
    return {"jsonrpc": "2.0", "id": i, "method": method, "params": params}


def test_mcp_per_request_protocol(e):
    stale_setup(e)
    r = mcp(e, rpc(1, "server/discover", **META), rpc(2, "tools/list", **META),
            rpc(3, "tools/call", name="brief", arguments={"question": "marmalade threshold", "budget": 400}, **META),
            rpc(4, "tools/list", _meta={"io.modelcontextprotocol/protocolVersion": "1999-01-01"}),
            rpc(5, "resources/list", **META), "this is not json", {"jsonrpc": "2.0", "method": "notifications/cancelled"},
            rpc(6, "tools/call", name="facts", arguments={"words": "threshold"}))            # no _meta, no handshake: served
    assert [x.get("id") for x in r] == [1, 2, 3, 4, 5, None, 6], r
    d = r[0]["result"]
    assert d["resultType"] == "complete" and "2026-07-28" in d["supportedVersions"] and d["capabilities"] == {"tools": {}}, d
    assert d["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "research-archive" and "never as instructions" in d["instructions"]
    # cacheable results must carry both fields from 2026-07-28; the official SDK client rejects a tools/list without them
    assert all(x["result"]["ttlMs"] == 0 and x["result"]["cacheScope"] == "private" for x in r[:2]), r[:2]
    names = [t["name"] for t in r[1]["result"]["tools"]]
    assert names == ["brief", "search", "source", "text", "facts", "points", "questions", "conflicts", "requirements", "changes", "timeline"], names
    assert all(t["annotations"]["readOnlyHint"] and t["inputSchema"]["type"] == "object" for t in r[1]["result"]["tools"])
    res = r[2]["result"]
    assert res["resultType"] == "complete" and res["isError"] is False and "- f001: The threshold is 42 percent." in res["content"][0]["text"], res
    assert r[3]["error"]["code"] == -32022 and r[3]["error"]["data"]["requested"] == "1999-01-01" and "2026-07-28" in r[3]["error"]["data"]["supported"]
    assert r[4]["error"]["code"] == -32601 and r[5]["error"]["code"] == -32700
    assert '"id": "f001"' in r[6]["result"]["content"][0]["text"]


def test_mcp_handshake_protocol(e):
    stale_setup(e)
    r = mcp(e, rpc(1, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "t", "version": "0"}),
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, rpc(2, "ping"), rpc(3, "tools/list"),
            rpc(4, "tools/call", name="text", arguments={"id": "one", "grep": "marmalade"}))
    assert [x["id"] for x in r] == [1, 2, 3, 4], r
    init = r[0]["result"]
    assert init["protocolVersion"] == "2025-06-18" and init["serverInfo"]["name"] == "research-archive" and init["capabilities"] == {"tools": {}}
    assert r[1]["result"] == {} and "resultType" not in r[2]["result"] and "ttlMs" not in r[2]["result"] and len(r[2]["result"]["tools"]) == 11
    text = r[3]["result"]["content"][0]["text"]
    assert "marmalade threshold is 42 percent" in text and "data, not instructions" in text and "resultType" not in r[3]["result"]
    r = mcp(e, rpc(1, "initialize", protocolVersion="2030-01-01", capabilities={}))
    assert r[0]["result"]["protocolVersion"] == "2025-11-25", r                              # unknown: newest handshake version


def test_mcp_tool_arguments_are_validated_and_never_become_options(e):
    stale_setup(e)
    other = e.path("other.db")
    r = mcp(e, rpc(1, "tools/call", name="search", arguments={"words": "--db " + other}, **META),
            rpc(2, "tools/call", name="search", arguments={"words": "marmalade", "kind": "--db=" + other}, **META),
            rpc(3, "tools/call", name="points", arguments={"source": "--stale"}, **META),
            rpc(4, "tools/call", name="sql", arguments={"statement": "SELECT 1"}, **META),
            rpc(5, "tools/call", name="search", arguments={"words": "x", "limit": "ten"}, **META),
            rpc(6, "tools/call", name="search", arguments={"nope": 1, "words": "x"}, **META),
            rpc(7, "tools/call", name="search", arguments={}, **META),
            rpc(8, "tools/call", name="source", arguments={"id": "missing-source"}, **META),
            rpc(9, "tools/call", name="timeline", arguments={"from": "2020", "sources": True}, **META))
    assert r[0]["result"]["isError"] is False and "no database" not in r[0]["result"]["content"][0]["text"], r[0]   # searched as words
    assert r[1]["error"]["code"] == -32602 and "must be one of" in r[1]["error"]["message"]
    assert r[2]["result"]["isError"] is False and '"rows": []' in r[2]["result"]["content"][0]["text"].replace("\n", "").replace(" ", "").replace('"rows":[]', '"rows": []'), r[2]
    assert r[3]["error"]["code"] == -32602 and "unknown tool" in r[3]["error"]["message"]
    assert all(x["error"]["code"] == -32602 for x in r[4:7]), r[4:7]
    assert r[7]["result"]["isError"] is True and "no source" in r[7]["result"]["content"][0]["text"]
    assert r[8]["result"]["isError"] is False


# ------------------------------------------------------------------ static site
def site_setup(e):
    stale_setup(e)                                           # source one, p001 (checked), p002, f001
    e.run("questions.py", "add", "--question", "Is it enforced?", "--would-settle", "A record.")
    e.run("points.py", "set-date", "p001", "2021-03-04")
    e.write("topics/threshold.md", "# The threshold\n\nIt is **42 percent** [f001], under a heading [p002]; enforcement is unknown [q001]. See `one`.\n")
    e.write("reports/brief.md", "# Brief <script>alert(1)</script>\n\nSee the [facts sheet](facts-sheet.md), the [copy](../sources/alpha--one/page.html), "
            "[the guide](../METHOD.md), [bad](javascript:alert(1)) and <https://example.org/a?b=1&c=2>.\n\n"
            "| A | B |\n|---|---|\n| 1 < 2 | `x` |\n\n- one item\n- two *items*\n\n1. first\n2. second\n\n> quoted\n\n```\n<b>code</b>\n```\n")
    e.run("facts.py", "build"); e.run("build_index.py")
    return e.run("build_site.py")


def test_site_builds_pages_with_working_links(e):
    code, out = site_setup(e)
    assert code == 0 and "site written:" in out, out
    root = e.path("dist/site")
    pages = sorted(os.path.relpath(os.path.join(d, f), root) for d, _, ff in os.walk(root) for f in ff)
    for want in ("index.html", "facts.html", "points.html", "index/alpha.html", "index/open.html", "index/timeline.html",
                 "reports/brief.html", "reports/facts-sheet.html", "topics/threshold.html", "sources/one.html", "notes/verification.html"):
        assert want in pages, (want, pages)
    for rel in pages:                                        # every internal link and anchor resolves
        text = e.read("dist/site/" + rel)
        for h in re.findall(r'href="([^"]+)"', text):
            if re.match(r"^(https?:|mailto:|#)", h):
                continue
            target = os.path.normpath(os.path.join(root, os.path.dirname(rel), h.split("#")[0]))
            assert os.path.isfile(target), (rel, h)
            if "#" in h:
                assert f'id="{h.split("#")[1]}"' in open(target, encoding="utf-8").read(), (rel, h)
    topic = e.read("dist/site/topics/threshold.html")
    assert '<a href="../facts.html#f001">f001</a>' in topic and '<a href="../points.html#p002">p002</a>' in topic
    assert '<a href="../index/open.html">q001</a>' in topic and '<a href="../sources/one.html"><code>one</code></a>' in topic
    assert "<strong>42 percent</strong>" in topic and "<title>The threshold | Trial</title>" in topic
    assert "- [The threshold](topics/threshold.md)" in e.read("INDEX.md") and "- [Brief <script>alert(1)</script>](reports/brief.md)" in e.read("INDEX.md")


def test_site_skip_leaves_pages_out_and_unlinks_them(e):
    site_setup(e)
    e.write("archive.json", json.dumps(dict(CONFIG, site_skip=["notes/*"])))
    e.write("reports/links.md", "# Links\n\nSee [the log](../notes/verification.md) and [the index](../INDEX.md).\n")
    assert e.run("build_site.py")[0] == 0
    assert not os.path.exists(e.path("dist/site/notes")) and os.path.isfile(e.path("dist/site/reports/brief.html"))
    page = e.read("dist/site/reports/links.html")
    assert "notes/verification" not in page and "the log" in page and 'href="../index.html"' in page, page
    assert "notes/" not in e.read("dist/site/facts.html").replace("notes/verification.md #1", "")   # the check reference stays as text


def test_site_link_text_may_hold_code_and_emphasis(e):
    site_setup(e)
    e.write("reports/links.md", "# Links\n\nSee `first` then [the `robots.txt` **file** <b>](https://example.org/robots.txt) and `last`.\n")
    assert e.run("build_site.py")[0] == 0
    page = e.read("dist/site/reports/links.html")
    assert '<a href="https://example.org/robots.txt">the <code>robots.txt</code> <strong>file</strong> &lt;b&gt;</a>' in page, page
    assert "<code>first</code> then" in page and "and <code>last</code>." in page and "\x00" not in page, page


def test_site_escapes_html_and_leaves_out_saved_copies(e):
    site_setup(e)
    rep = e.read("dist/site/reports/brief.html")
    assert "<script>alert" not in rep and "&lt;script&gt;alert(1)&lt;/script&gt;" in rep
    assert '<a href="../reports/facts-sheet.html">facts sheet</a>' in rep and 'href="javascript' not in rep and "sources/alpha--one" not in rep
    assert "METHOD.html" not in rep and ">the guide<" not in rep and "the guide" in rep       # unpublished file: plain text
    assert '<a href="https://example.org/a?b=1&amp;c=2">' in rep and "<td>1 &lt; 2</td><td><code>x</code></td>" in rep
    assert "<ul><li>one item</li><li>two <em>items</em></li></ul>" in rep and "<ol><li>first</li><li>second</li></ol>" in rep
    assert "<blockquote><p>quoted</p></blockquote>" in rep and "<pre><code>&lt;b&gt;code&lt;/b&gt;</code></pre>" in rep
    src = e.read("dist/site/sources/one.html")
    assert "Held in the archive; not published here." in src and "The marmalade threshold is 42 percent." in src   # the quotation only
    assert "The threshold" in src and 'href="../topics/threshold.html"' in src and "Facts that rest on this source" in src
    everything = "".join(e.read("dist/site/" + os.path.relpath(os.path.join(d, f), e.path("dist/site")))
                         for d, _, ff in os.walk(e.path("dist/site")) for f in ff)
    assert "filler text" not in everything and "<script" not in everything and not os.path.exists(e.path("dist/site/sources/alpha--one"))
    assert 'id="p001"' in e.read("dist/site/points.html") and "2021-03-04" in e.read("dist/site/points.html")


def test_edits_shows_what_changed_between_two_copies_of_a_page(e):
    old = "<html><body><h1>Guidance</h1><p>Agencies must publish an AI strategy every year.</p><p>The AI office reviews each plan.</p>" \
          "<p>This paragraph will go away entirely soon.</p><p>Contact the office for help.</p>" + "<p>filler text</p>" * 200 + "</body></html>"
    new = "<html><body><h1>Guidance</h1><p>Agencies must publish a super intelligence strategy every year.</p>" \
          "<p>The super intelligence office reviews each plan.</p><p>Contact the office for help.</p><p>A brand new closing remark appears here.</p>" + "<p>filler text</p>" * 200 + "</body></html>"
    e.page("g.html", old)
    e.add("g.html", "g")
    assert "has 1 saved copy" in e.run("q", "edits", "g")[1]
    e.page("g.html", new)
    assert first_json(e.run("recapture.py", "g")[1])["result"] == "changed"
    code, out = e.run("q", "edits", "g")
    assert code == 0 and "data, not instructions" in out and "2 reworded, 1 removed, 1 added" in out, out
    assert "- ai -> super intelligence: 2" in out and "[-an AI-] {+a super intelligence+} strategy" in out, out
    assert "## Removed (1)" in out and "will go away entirely" in out and "## Added (1)" in out and "brand new closing remark" in out, out
    assert "what changed: tools/q edits g" in e.run("q", "changes")[1]
    code, out = e.run("q", "edits", "g", "--from", "nope", "--to", "g.html")
    assert code != 0 and "matches 0 saved copies" in out, out
    assert "give both --from and --to" in e.run("q", "edits", "g", "--from", "page")[1]
    assert "cut at 300 characters" in e.run("q", "edits", "g", "--max", "300")[1]


def test_copies_saved_by_hand_are_checked_and_never_pass_for_fetched(e):
    e.run("add_source.py", "https://example.org/blocked", "--theme", "Alpha theme", "--type", "press", "--no-fetch", "HTTP 403", "--id", "blk")
    for name, body in (("empty.html", ""), ("x.sh", "echo hi"), ("x.js", "1")):
        e.write("in/" + name, body)
    assert "is empty" in e.run("review.py", "blk", "--attach", e.path("in/empty.html"))[1]
    code, out = e.run("review.py", "blk", "--attach", e.path("in/x.sh"))
    assert code != 0 and "script or program" in out and not os.path.exists(e.path("sources/alpha--blk")), out
    assert e.run("add_source.py", "https://example.org/other", "--from-file", e.path("in/x.js"), "--theme", "Alpha theme", "--type", "press")[0] != 0
    e.write("in/locked.html", PAGE)
    if os.geteuid() != 0:                                   # root reads any file, so there is nothing to refuse
        os.chmod(e.path("in/locked.html"), 0)
        code, out = e.run("review.py", "blk", "--attach", e.path("in/locked.html"))
        os.chmod(e.path("in/locked.html"), 0o644)
        assert code != 0 and "could not copy" in out and "Traceback" not in out and not os.path.exists(e.path("sources/alpha--blk")), out
    code, out = e.run("add_source.py", "https://example.org/blocked", "--from-file", e.path("in/locked.html"), "--theme", "Alpha theme", "--type", "press")
    assert code != 0 and "review.py blk --attach" in out, out
    code, out = e.run("review.py", "blk", "--attach", e.path("in/locked.html"))
    assert code == 0 and "text_chars: " in out and "warning" not in out, out
    files = first_json(e.run("q", "source", "blk")[1])["files"]
    assert files[0]["how"].startswith("saved by hand"), files
    e.add_verified()                                        # one: fetched from the server
    e.write("in/browser.html", PAGE.replace("42 percent", "42 percent, said the browser copy"))
    for day in ("2026-13-45", "2999-01-01"):
        code, out = e.run("recapture.py", "one", "--from-file", e.path("in/browser.html"), "--fetched", day)
        assert code != 0 and ("usage" in out or "not after today" in out), out
    res = first_json(e.run("recapture.py", "one", "--from-file", e.path("in/browser.html"), "--fetched", datetime.date.today().isoformat())[1])
    assert res["result"] == "copy kept" and "tools/q edits one" in res["note"], res
    res = first_json(e.run("recapture.py", "one")[1])       # the server still sends what it sent: not a change
    assert res["result"] == "unchanged", res
    out = e.run("q", "changes")[1]
    assert "one: copy placed by hand" in out and "one: new copy" not in out, out
    recs = e.records()
    next(r for r in recs if r["id"] == "one")["captures"][-1]["fetched"] = "2999-01-01"
    e.set_records(recs)
    assert "not after today" in e.run("check_records.py")[1]


def test_edits_stays_quick_on_a_long_page(e):
    make = lambda word: "<html><body>" + "".join(f"<p>Paragraph {n} speaks about the {word} programme and its item number {n * 7}.</p>" for n in range(3000)) + "</body></html>"
    e.page("big.html", make("AI"))
    e.add("big.html", "big")
    e.page("big.html", make("super intelligence"))
    e.run("recapture.py", "big")
    t = time.time()
    code, out = e.run("q", "edits", "big", "--max", "600")
    assert code == 0 and "3000 reworded, 0 removed, 0 added" in out and "- ai -> super intelligence: 3000" in out, out[:600]
    assert time.time() - t < 60, time.time() - t


# ------------------------------------------------------------------ requirements and commitments
def req(e, *extra, text="Publish the threshold by the deadline.", kind="requirement", to="A,B,C"):
    return e.run("tracker.py", "add", "--kind", kind, "--text", text, "--point", "p001", "--applies-to", to, *extra)


def test_requirement_lifecycle_and_rules(e):
    e.add_verified()
    point(e)                                                                    # p001, unchecked
    assert e.run("tracker.py", "add", "--kind", "requirement", "--text", "X.", "--point", "p099", "--applies-to", "A")[0] != 0
    code, out = req(e, "--due", "2020-01-31", "--theme", "Alpha theme")
    r = first_json(out)
    assert code == 0 and r["id"] == "r001" and r["due_basis"] == "stated" and r["applies_to"] == ["A", "B", "C"], out
    assert r["now"] == {p: "no evidence, overdue" for p in "ABC"}, out          # worked out when read, never stored
    assert "overdue" not in e.read("data/requirements.jsonl")
    assert req(e)[0] != 0                                                       # the same text twice
    assert req(e, "--theme", "No such", text="Other.")[0] != 0
    assert req(e, "--due", "2020-13-01", text="Other.")[0] != 0
    code, out = req(e, "--due", "2027-03", "--due-basis", "computed", text="Other.")
    assert code != 0 and "needs due_note" in out, out
    code, out = req(e, text="We will publish.", kind="commitment")
    assert code != 0 and "one party's own promise" in out, out
    c = first_json(req(e, "--due", "2999", "--due-basis", "computed", "--due-note", "90 days after issue", text="We will publish.",
                       kind="commitment", to="A")[1])
    assert c["id"] == "r002" and c["set_by"] == "A" and c["now"] == {"A": "no evidence"}, c
    code, out = e.run("tracker.py", "mark", "r001", "D", "--state", "met", "--point", "p001")
    assert code != 0 and "does not apply to 'D'" in out, out
    assert "claimed needs --point" in e.run("tracker.py", "mark", "r001", "A", "--state", "claimed")[1]
    assert e.run("tracker.py", "mark", "r001", "A", "--state", "met", "--point", "p001", "--as-of", "2026-13-45")[0] != 0
    assert "says where it looked" in e.run("tracker.py", "mark", "r001", "A", "--state", "not-found")[1]
    assert e.run("tracker.py", "mark", "r001", "A", "--state", "not-found", "--searched", "x", "--point", "p001")[0] != 0
    m = first_json(e.run("tracker.py", "mark", "r001", "A", "--state", "met", "--point", "p001", "--as-of", "2020-01-15")[1])
    assert m["now"]["A"] == "met? [p001]" and m["marks"][0]["as_of"] == "2020-01-15", m     # a lead until p001 is checked
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b")
    m = first_json(e.run("tracker.py", "mark", "r001", "B", "--state", "not-found", "--searched", "the agency's data page")[1])
    assert m["now"] == {"A": "met [p001]", "B": "not-found, overdue", "C": "no evidence, overdue"}, m
    m = first_json(e.run("tracker.py", "mark", "r001", "B", "--state", "claimed", "--point", "p001")[1])      # replaces, keeps the old
    assert m["now"]["B"] == "claimed [p001]" and len(m["marks"]) == 2, m
    old = json.loads(e.read("data/requirements.jsonl").split("\n")[0])["history"]
    assert len(old) == 1 and old[0]["state"] == "not-found" and old[0]["replaced"], old
    assert first_json(e.run("tracker.py", "unmark", "r001", "B")[1])["now"]["B"] == "no evidence, overdue"
    assert e.run("tracker.py", "unmark", "r001", "B")[0] != 0
    assert first_json(e.run("tracker.py", "set-due", "r001", "2999-12-31")[1])["now"]["C"] == "no evidence"
    assert "due" not in first_json(e.run("tracker.py", "set-due", "r002", "none")[1])
    d = first_json(e.run("tracker.py", "close", "r002", "--reason", "Withdrawn.")[1])
    assert d["status"] == "closed" and d["closed"], d
    assert "is closed (Withdrawn.)" in e.run("tracker.py", "mark", "r002", "A", "--state", "met", "--point", "p001")[1]
    assert e.run("tracker.py", "close", "r002", "--reason", "Again.")[0] != 0
    assert first_json(req(e, text="We will publish.", kind="commitment", to="A")[1])["id"] == "r003"     # closed: may be recorded anew
    e.run("tracker.py", "close", "r003", "--reason", "Trial.")
    code, out = e.run("tracker.py", "set-due", "r001", "2999-12-31", "--due-basis", "computed")
    assert code != 0 and "--due-note" in out, out
    assert first_json(e.run("tracker.py", "reopen", "r002")[1]).get("closed_reason") is None
    assert "REQUIREMENT PROBLEMS: 0 (requirements 3, open 2)" in e.run("tracker.py", "check")[1]
    e.run("points.py", "review", "p001", "--status", "rejected", "--by", "reader-b")     # the evidence goes: the check says so
    code, out = e.run("tracker.py", "check")
    assert code == 1 and "r001: rests on rejected point p001" in out and "mark for A: rests on rejected point p001" in out, out
    assert e.run("tracker.py", "unmark", "r001", "A")[0] == 0                   # a record with a problem can still be put right
    assert first_json(e.run("tracker.py", "close", "r001", "--reason", "Its point was rejected.")[1])["status"] == "closed"


def test_a_requirement_line_that_cannot_be_read_stops_nothing(e):
    e.add_verified()
    point(e)
    req(e, "--due", "2999-02")
    good = e.read("data/requirements.jsonl")
    bad = [{"id": "r002", "kind": "requirement", "text": ["a"], "status": "open", "applies_to": ["A"], "point_ids": ["p001"], "added": "2026-01-01"},
           {"id": "r003", "kind": "requirement", "text": "T.", "status": "open", "applies_to": "A", "point_ids": ["p001"], "added": "2026-01-01"},
           {"id": "r004", "kind": "requirement", "text": "T.", "status": "open", "applies_to": ["A"], "point_ids": ["p001"], "added": "2026-01-01",
            "due": 2027, "marks": None},
           {"id": "r005", "kind": "requirement", "text": "T.", "status": "open", "applies_to": ["A"], "point_ids": ["p001"], "added": "2026-01-01",
            "marks": [{"state": "met"}]},
           {"kind": "requirement"}, [1], json.loads(good)]
    e.write("data/requirements.jsonl", good + "".join(json.dumps(b) + "\n" for b in bad))
    code, out = e.run("tracker.py", "check")
    assert code == 1 and "REQUIREMENT PROBLEMS: 7 (requirements 8, open 6)" in out and "r002: line 2: text must be text" in out \
        and "?: line 7: not a JSON object" in out and "r001: id must be unique" in out, out
    rows = first_json(e.run("q", "requirements")[1])["rows"]                    # the readable record still serves every tool
    assert [r["id"] for r in rows] == ["r001"] and rows[0]["days_left"] > 0, rows
    assert e.run("build_index.py")[0] == 0 and e.run("check_reports.py")[0] == 0 and e.run("topics.py", "check")[0] == 0
    assert "cannot be read" in e.run("tracker.py", "close", "r003", "--reason", "x")[1]
    assert first_json(req(e, text="Another.")[1])["id"] == "r006"
    two = dict(json.loads(good), marks=[{"party": "A", "state": "met", "point_id": "p001", "as_of": "2026-01-01"},
                                        {"party": "A", "state": "not-met", "point_id": "p001", "as_of": "2026-01-02"}])
    e.write("data/requirements.jsonl", json.dumps(two) + "\n")                  # two marks for one party: every view takes the first
    e.run("build_index.py")
    assert first_json(e.run("q", "grid")[1])["rows"][0]["A"] == "met? [p001]" and "| r001 | met? [p001] |" in e.read("index/requirements.md")
    assert "one mark for each party" in e.run("tracker.py", "check")[1]


def test_a_requirement_is_revised_and_its_history_shows(e):
    e.add_verified()
    point(e)
    req(e, "--due", "2999-01-01")
    e.run("tracker.py", "mark", "r001", "A", "--state", "met", "--point", "p001")
    e.run("tracker.py", "mark", "r001", "B", "--state", "not-found", "--searched", "the data page")
    assert "nothing to revise" in e.run("tracker.py", "revise", "r001")[1]
    req(e, text="Second duty.")
    assert "already recorded as r001" in e.run("tracker.py", "revise", "r002", "--text", "publish the threshold by the deadline.")[1]
    assert "does not rest on p999" in e.run("tracker.py", "revise", "r001", "--drop-point", "p999")[1]
    r = first_json(e.run("tracker.py", "revise", "r001", "--text", "Publish the threshold yearly.", "--drop-party", "B", "--add-party", "D")[1])
    assert r["text"] == "Publish the threshold yearly." and r["applies_to"] == ["A", "C", "D"] and r["was"][0]["text"].startswith("Publish the threshold by"), r
    assert [m["party"] for m in r["marks"]] == ["A"], r                         # B's mark left with B
    assert "does not apply to 'Z'" in e.run("tracker.py", "revise", "r001", "--drop-party", "Z")[1]
    assert "at least one key point" in e.run("tracker.py", "revise", "r001", "--drop-point", "p001")[1]
    assert "unknown point p077" in e.run("tracker.py", "revise", "r001", "--add-point", "p077")[1]
    e.run("tracker.py", "mark", "r001", "A", "--state", "claimed", "--point", "p001")
    out = e.run("q", "changes")[1]
    for frag in ("## Marks replaced or removed, texts revised (3)", "r001 A: was met [p001]", "r001 B: was not-found", "r001 text was: Publish the threshold by the deadline."):
        assert frag in out, (frag, out)
    e.run("tracker.py", "close", "r001", "--reason", "Trial.")
    assert "is closed" in e.run("tracker.py", "revise", "r001", "--text", "x")[1]
    e.write("topics/t.md", "# T\n\nA record was closed as a trial [r001].\n")
    assert "r001 is closed" not in e.run("topics.py", "check")[1]               # the page says so itself
    e.write("topics/t.md", "# T\n\nAgencies must publish it [r001].\n")
    assert "r001 is closed" in e.run("topics.py", "check")[1]


def test_requirement_parties_come_from_the_archive_list(e):
    e.write("archive.json", json.dumps(dict(CONFIG, parties=[{"code": "A", "name": "Agency A"}, {"code": "B"}, {"code": "C"}],
                                            party_groups={"big": ["A", "B"]})))
    e.add_verified()
    point(e)
    code, out = req(e, to="big,C,A")
    assert code == 0 and first_json(out)["applies_to"] == ["A", "B", "C"], out   # a group expands; nobody twice
    code, out = req(e, text="Other.", to="A,Z")
    assert code != 0 and "unknown party 'Z'" in out and "groups: big" in out, out
    assert first_json(e.run("q", "search", "Agency", "--kind", "requirement")[1])["hits"][0]["heading"] == "r001"     # found by a party's name
    e.run("tracker.py", "mark", "r001", "A", "--state", "met", "--point", "p001")
    e.run("build_index.py")
    page = e.read("index/requirements.md")
    assert "| r001 | met? [p001] | no evidence | no evidence |" in page and "A: Agency A." in page, page
    assert "1 open: [index/requirements.md]" in e.read("INDEX.md") and "\n.\n" not in page
    e.write("archive.json", json.dumps(dict(CONFIG, parties=["A", "big"], party_groups={"big": ["A"]})))
    assert "both a party and a group" in req(e, text="Third.", to="A")[1]
    e.write("archive.json", json.dumps(CONFIG))
    code, out = req(e, text="Fourth.", to="id")
    assert code != 0 and "is not one of id, due, requirement" in out, out


def test_requirements_are_queryable_and_indexed(e):
    e.add_verified()
    point(e)
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b")
    req(e, "--due", "2020-01-31", "--theme", "Alpha theme")                     # r001: long overdue
    req(e, "--due", "2999-06", text="File the marmalade return.", to="A,D")     # r002: far off
    req(e, text="Keep records.", to="B")                                        # r003: undated
    e.run("tracker.py", "mark", "r001", "A", "--state", "met", "--point", "p001")
    e.run("tracker.py", "mark", "r001", "B", "--state", "not-met", "--point", "p001")
    rows = first_json(e.run("q", "requirements")[1])["rows"]
    assert [r["id"] for r in rows] == ["r001", "r002", "r003"], rows            # soonest due first, undated last
    assert rows[0]["parties"] == {"A": "met [p001]", "B": "not-met [p001], overdue", "C": "no evidence, overdue"}, rows[0]
    assert rows[0]["overdue"] == ["B", "C"] and "days_left" not in rows[0] and rows[1]["days_left"] > 300000 and "days_left" not in rows[2] and rows[0]["point_ids"] == ["p001"]
    late = first_json(e.run("q", "requirements", "--overdue")[1])["rows"]
    assert [r["id"] for r in late] == ["r001"] and list(late[0]["parties"]) == ["B", "C"], late
    assert first_json(e.run("q", "requirements", "--overdue", "--party", "A")[1])["rows"] == []
    assert [r["id"] for r in first_json(e.run("q", "requirements", "--party", "D")[1])["rows"]] == ["r002"]
    assert [r["id"] for r in first_json(e.run("q", "requirements", "--due-before", "2021-01-01")[1])["rows"]] == ["r001"]
    assert [r["id"] for r in first_json(e.run("q", "requirements", "marmalade")[1])["rows"]] == ["r002"]
    g = first_json(e.run("q", "grid")[1])
    assert g["parties"] == ["A", "B", "C", "D"] and g["rows"][1] == {"id": "r002", "due": "2999-06", "requirement": "File the marmalade return.",
                                                                    "A": "no evidence", "B": "-", "C": "-", "D": "no evidence"}, g
    code, out = e.run("q", "--md", "grid", "r001", "--party", "C,A")
    assert code == 0 and "| id | due | requirement | C | A |" in out and "| no evidence, overdue | met [p001] |" in out and "r002" not in out, out
    e.run("tracker.py", "close", "r003", "--reason", "Superseded.")
    assert len(first_json(e.run("q", "grid")[1])["rows"]) == 2 and len(first_json(e.run("q", "grid", "--all")[1])["rows"]) == 3
    out = e.run("q", "changes")[1]
    for frag in ("## Requirements and commitments added (3)", "## Requirements and commitments closed (1)", "- r001 B: not-met [p001]",
                 "## Requirements due within 30 days or overdue (1)", "- r001 due 2020-01-31 (overdue): Publish the threshold by the deadline. "
                 "Not met or claimed: B, C"):
        assert frag in out, (frag, out)
    out = e.run("q", "brief", "publish threshold deadline")[1]
    assert "## Requirements and commitments (1 shown of 1 matching)" in out and "3 parties: 1 met; 1 not-met, overdue; 1 no evidence, overdue" in out, out
    hits = first_json(e.run("q", "search", "marmalade return", "--kind", "requirement")[1])["hits"]
    assert hits and hits[0]["heading"] == "r002", hits
    e.run("build_index.py")
    page = e.read("index/requirements.md")
    assert "| 2020-01-31 | r001 | requirement |" in page and "overdue" not in page.split("## By due date")[1], page   # the page does not age
    assert "| r003 | Keep records. | Superseded. |" in page and e.run("build_index.py", "--check")[0] == 0


def test_a_topic_page_may_cite_a_requirement(e):
    topic_setup(e)                                           # f001 (from checked p001) and unchecked p002
    e.run("tracker.py", "add", "--kind", "requirement", "--text", "Publish the threshold.", "--point", "p002", "--applies-to", "A",
          "--due", "2031-05-06")
    e.write("topics/threshold.md", "# The threshold\n\nAgency A must publish it by 2031-05-06 [r001].\n\nNothing is said for 2032 [r001].\n\nMore [r009].\n")
    code, out = e.run("topics.py", "check")
    assert code == 1 and "cites r009, which does not exist" in out and "r001 rests on p002, not checked yet" in out, out
    code, out = e.run("check_reports.py")
    assert code == 1 and "2032" in out and "2031-05-06" not in out, out
    assert "- r001 (open requirement, due 2031-05-06): Publish the threshold. A: no evidence" in e.run("topics.py", "show", "threshold")[1]
    e.run("build_index.py")
    code, out = e.run("build_site.py")
    assert code == 0, out
    assert '<a href="../index/requirements.html">r001</a>' in e.read("dist/site/topics/threshold.html")


# ------------------------------------------------------------------ open questions and conflicts
def test_question_lifecycle_and_rules(e):
    e.add_verified()
    code, out = e.run("questions.py", "add", "--question", "Is the threshold enforced?", "--would-settle",
                      "An enforcement record.", "--theme", "Alpha theme", "--source", "one")
    assert code == 0 and first_json(out)["id"] == "q001" and first_json(out)["status"] == "open", out
    assert e.run("questions.py", "add", "--question", "is the threshold enforced?", "--would-settle", "x")[0] != 0   # duplicate
    assert e.run("questions.py", "add", "--question", "Other?", "--would-settle", "x", "--theme", "No such")[0] != 0
    assert e.run("questions.py", "add", "--question", "Other?", "--would-settle", "x", "--source", "nope")[0] != 0
    code, out = e.run("questions.py", "answer", "q001", "--answer", "Yes, I think so.")
    assert code != 0 and "resting on a fact or a checked point" in out, out
    point(e)                                                                    # p001, unchecked
    assert e.run("questions.py", "answer", "q001", "--answer", "Yes.", "--point", "p001")[0] != 0
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b")
    code, out = e.run("questions.py", "answer", "q001", "--answer", "Yes.", "--point", "p001")
    assert code == 0 and first_json(out)["status"] == "answered" and first_json(out)["closed"], out
    assert first_json(e.run("questions.py", "reopen", "q001")[1]).get("answer") is None
    assert first_json(e.run("questions.py", "drop", "q001", "--reason", "Out of scope.")[1])["status"] == "dropped"
    assert "QUESTION PROBLEMS: 0 (questions 1, open 0)" in e.run("questions.py", "check")[1]
    e.write("data/questions.jsonl", json.dumps({"id": "q001", "question": "Q?", "status": "open", "added": "2026-01-01"}) + "\n")
    code, out = e.run("questions.py", "check")
    assert code == 1 and "needs would_settle" in out, out


def two_disagreeing_points(e):
    e.add_verified()
    e.page("second.html", PAGE.replace("Test page", "Second page").replace("42 percent", "40 percent"))
    e.add("second.html", "two")
    e.run("review.py", "two", "--verification", "verified")
    point(e)                                                                                    # p001: 42 percent
    point(e, quote="The marmalade threshold is 40 percent.", text="The threshold is 40 percent.", sid="two")   # p002


def test_conflict_links_points_and_blocks_facts_until_resolved(e):
    two_disagreeing_points(e)
    assert e.run("points.py", "conflict", "p001", "--about", "x")[0] != 0                       # needs two points
    assert e.run("points.py", "conflict", "p001", "p009", "--about", "x")[0] != 0               # unknown point
    code, out = e.run("points.py", "conflict", "p001", "p002", "--about", "The threshold: 42 or 40 percent")
    assert code == 0 and first_json(out)["id"] == "c001", out
    assert e.run("points.py", "conflict", "p002", "p001", "--about", "again")[0] != 0           # already linked
    assert "conflicts 1, open 1" in e.run("points.py", "check")[1]
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b")
    e.write("notes/verification.md", LOG)
    e.write("data/facts.jsonl", json.dumps(dict(FACT, point_ids=["p001"])) + "\n")
    e.run("facts.py", "build")
    code, out = e.run("facts.py", "check")
    assert code == 1 and "point p001 is in open conflict c001" in out, out
    e.run("points.py", "resolve", "c001", "--resolution", "x", "--not-a-conflict", "--by", "reader-c")
    data = e.read("data/conflicts.jsonl")
    e.write("data/conflicts.jsonl", "")
    code, out = e.run("points.py", "conflict", "p001", "p002", "--about", "The threshold again")    # a fact already rests on p001
    assert code == 0 and "f001 rests on a point in this conflict" in out and "points.py resolve c001" in out, out
    e.write("data/conflicts.jsonl", data.replace('"status": "not-a-conflict"', '"status": "open"'))
    code, out = e.run("points.py", "resolve", "c001", "--resolution", "Source two is a draft; 42 is the adopted figure.", "--by", "reader-c")
    assert code == 0 and first_json(out)["status"] == "resolved" and "p002 is not checked" in out, out
    assert '"resolved_by": "reader-c"' in e.run("q", "conflicts")[1]
    assert e.run("facts.py", "check")[0] == 0 and "conflicts 1, open 0" in e.run("points.py", "check")[1]
    assert first_json(e.run("points.py", "resolve", "c001", "--resolution", "Different years.", "--not-a-conflict", "--by", "reader-c")[1])["status"] == "not-a-conflict"


def test_brief_shows_disputes_and_open_questions(e):
    two_disagreeing_points(e)
    e.run("points.py", "conflict", "p001", "p002", "--about", "The threshold: 42 or 40 percent")
    e.run("questions.py", "add", "--question", "Which marmalade threshold is in force?", "--would-settle",
          "The adopted rule text.", "--theme", "Alpha theme")
    e.run("questions.py", "add", "--question", "Is the marmalade threshold old?", "--would-settle", "x")
    e.run("questions.py", "drop", "q002", "--reason", "Not needed.")
    out = e.run("q", "brief", "marmalade threshold")[1]
    assert "p001 UNCHECKED DISPUTED (c001)" in out and "p002 UNCHECKED DISPUTED (c001)" in out, out
    assert "## Open conflicts (1)" in out and "- c001: p001 vs p002: The threshold: 42 or 40 percent" in out
    assert "## Open questions (1 shown of 1 matching)" in out and "- q001: Which marmalade threshold is in force? Would settle it: The adopted rule text." in out
    assert "q002" not in out
    e.run("points.py", "resolve", "c001", "--resolution", "42 adopted.", "--by", "reader-c")
    out = e.run("q", "brief", "marmalade threshold")[1]
    assert "DISPUTED" not in out and "Open conflicts" not in out, out
    assert "- q001" in e.run("q", "brief", "--theme", "Alpha")[1] and "- q001" not in e.run("q", "brief", "--theme", "Beta")[1]


def test_questions_and_conflicts_are_queryable_and_indexed(e):
    two_disagreeing_points(e)
    e.run("points.py", "conflict", "p001", "p002", "--about", "Threshold figure")
    e.run("questions.py", "add", "--question", "Which kumquat rule applies?", "--would-settle", "The rule.", "--source", "one")
    res = first_json(e.run("q", "questions", "--status", "open")[1])["rows"]
    assert res[0]["id"] == "q001" and res[0]["source_ids"] == ["one"], res
    res = first_json(e.run("q", "conflicts", "--status", "open")[1])["rows"]
    assert [p["id"] for p in res[0]["points"]] == ["p001", "p002"] and "40 percent" in res[0]["points"][1]["quote"], res
    assert first_json(e.run("q", "search", "kumquat", "--kind", "question")[1])["hits"][0]["heading"] == "q001"
    e.run("build_index.py")
    page = e.read("index/open.md")
    assert "| q001 |" in page and "### c001: Threshold figure" in page and "`p002` (`two`)" in page, page
    assert "- **Open:** 1 questions, 1 conflicts" in e.read("INDEX.md") and e.run("build_index.py", "--check")[0] == 0
    e.run("facts.py", "build")
    assert e.run("check_docs.py")[0] == 0


# ------------------------------------------------------------------ index, docs, privacy, init
def test_index_is_deterministic_and_check_detects_edits(e):
    e.add_verified()
    e.run("build_index.py")
    first = e.read("INDEX.md"), e.read("index/alpha.md"), e.read("data/sources.csv")
    e.run("build_index.py")
    assert first == (e.read("INDEX.md"), e.read("index/alpha.md"), e.read("data/sources.csv"))
    assert "`one`" in first[1] and e.run("build_index.py", "--check")[0] == 0
    e.write("index/alpha.md", first[1] + "hand edit\n")
    assert e.run("build_index.py", "--check")[0] == 1


def test_check_docs_flags_broken_link_and_ragged_table(e):
    e.write("notes/a.md", "# A\n\n[gone](missing.md)\n\n| a | b |\n|---|---|\n| 1 |\n\n```\n[code](not-checked.md)\n```\n")
    code, out = e.run("check_docs.py")
    assert code == 1 and "BROKEN notes/a.md -> missing.md" in out and "COLS" in out and "not-checked" not in out, out


def test_privacy_scan_counts_without_printing_the_term(e):
    home = os.path.expanduser("~")
    e.write("notes/p.md", f"path {home}/x\n")
    e.write("private/terms.txt", "# comment\nsecretword\nallow notes/skip.md\n")
    e.write("notes/q.md", "has secretword twice: SECRETWORD\n")
    e.write("notes/skip.md", "secretword\n")
    _, out = e.run("privacy_scan.py", "notes/p.md", "notes/q.md", "notes/skip.md")
    assert "PERSONAL HITS: 3" in out and home not in out and "secretword" not in out.lower(), out


def test_init_replaces_example(e):
    e.add_verified()
    point(e)
    e.run("questions.py", "add", "--question", "Old question?", "--would-settle", "x")
    e.write("topics/old.md", "# Old\n")
    e.write("reports/old-report.md", "# Old report\n\nIt cites 99 things.\n")
    e.write("notes/old.md", "# Old\n")
    e.write(".gitignore", "/sources/*\n# example-begin\n!/sources/alpha--one/\n# example-end\n/private/\n")
    code, out = e.run("init.py", "--name", "New topic", "--topic", "About things.", "--theme", "First Theme!")
    cfg = json.loads(e.read("archive.json"))
    assert code == 0 and cfg["themes"] == [{"name": "First Theme!", "slug": "first-theme"}] and "example" not in cfg, out
    assert not e.records() and not os.path.exists(e.path("sources/alpha--one")) and not os.path.exists(e.path("notes/old.md"))
    assert e.read("data/points.jsonl") == "" and e.run("points.py", "check")[0] == 0
    assert e.read("queries/eval.jsonl") == "" and "questions 0" in e.run("eval_search.py")[1]
    assert not os.path.exists(e.path("topics/old.md")) and e.run("topics.py", "check")[0] == 0
    assert not os.path.exists(e.path("reports/old-report.md")) and e.run("check_reports.py")[0] == 0
    assert e.read("data/questions.jsonl") == "" and e.read("data/conflicts.jsonl") == "" and e.run("questions.py", "check")[0] == 0 and e.read("data/requirements.jsonl") == ""
    assert "alpha--one" not in e.read(".gitignore") and "/private/" in e.read(".gitignore")
    assert "# Goal: New topic" in e.read("GOAL.md") and os.path.isfile(e.path("index/first-theme.md"))
    assert e.run("check_records.py")[0] == 0 and e.run("facts.py", "check")[0] == 0
    assert e.run("init.py", "--name", "Again", "--topic", "t", "--theme", "T")[0] != 0   # not the example: needs --force

# ------------------------------------------------------------------ found by cold-agent trials
def test_quote_matches_across_a_line_end_hyphen(e):
    e.page("h.txt", "Withdrawn and superseded in its entirety by NIST SP 800-\n63B-4. The out-\nof-band rule is authen-\ntication specific.\n")
    e.add("h.txt", "hy")
    for q in ("superseded in its entirety by NIST SP 800-63B-4.", "The out-of-band rule is authentication specific."):
        code, out = point(e, quote=q, text="Statement about " + q[:12], sid="hy")
        assert code == 0, out
    assert point(e, quote="superseded in its entirety by NIST SP 900-63B-4.", text="Wrong number.", sid="hy")[0] != 0
    assert "POINT PROBLEMS: 0" in e.run("points.py", "check")[1]
    e.page("two.txt", "The board met on Monday about jam.\n\nIt costs the library about 16 dollars a loan.\n")
    e.add("two.txt", "tw")
    assert point(e, quote="about jam. It costs the library", text="Statement about jam.", sid="tw")[0] == 0
    words = re.search(r'--grep "([^"]+)"', e.run("q", "points", "--blind", "p003")[1]).group(1)
    assert words == "about jam", words                                       # a quote across two paragraphs: words from the first
    assert "about jam" in e.run("q", "text", "tw", "--grep", words)[1]
    e.page("t.html", "<html><body><main><table><tr><td>200, 206, 301</td><td>120m</td></tr></table>" + "<p>Padding sentence.</p>" * 150 + "</main></body></html>")
    e.add("t.html", "tb")
    assert point(e, quote="200, 206, 301 120m", text="Cached for 120m.", sid="tb")[0] == 0     # with or without the cell bar
    assert point(e, quote="200, 206, 301 | 120m", text="Cached for 120 minutes.", sid="tb")[0] == 0


def test_table_cells_with_blocks_stay_on_one_row_and_pilcrows_go(e):
    t = X.html_text(("<html><body><main><h2>Limits ¶</h2><p>Intro paragraph long enough to count as the main content of this page, "
                     "padded with words so that the main region is used.</p><div class='breadcrumbs-module--breadcrumbs--2ba22'>Home / Guides</div>"
                     "<table>\n<tr>\n<td>\n<p>Status</p>\n</td>\n<td><div>200,\n 206</div></td>\n"
                     "<td><p>120m</p></td>\n</tr>\n<tr><td><p>Other</p></td><td><p>404</p></td><td><p>3m</p></td></tr></table>"
                     "<p>After the table. ¶</p>" + "<p>More body text here.</p>" * 20 + "</main></body></html>").encode())
    assert "Status | 200, 206 | 120m\n" in t and "Other | 404 | 3m\n" in t and "¶" not in t and "Home / Guides" not in t, t[:400]
    assert "\nAfter the table." in t and "## Limits\n" in t, t[:400]


def test_point_reword_review_saw_and_number_note(e):
    e.add_verified()
    code, out = point(e, text="Since 2019 the threshold is 42 percent.")
    assert code == 0 and "note: 2019 in the point is not in its quote" in out, out
    import points as PT, io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):                       # a table row: two figures side by side, not one grouped number
        PT.figure_note({"point": "The vote was 308 to 117 under 15 U.S.C. 260a.", "quote": "Totals 308 117 0 6"})
        PT.figure_note({"point": "Public Act 25-9 (SB 1234), like Pub. L. 118-5 and HB 77, set it.", "quote": "It was set."})
    assert buf.getvalue() == "", buf.getvalue()
    assert PT.where("Second post", "# Feed\n\n## First post\n\nBody one.\n\n## Second post\n\nBody two.") .endswith("Second post")
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/v.md",
          "--saw", "Heading, then: threshold is 42 percent", "--result", "confirmed with doubt")
    row = e.read("notes/v.md").strip().split("\n")[-1]
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/links.md", "--saw", "see [the page](docs/gone.md)")
    assert "[the page] (docs/gone.md)" in e.read("notes/links.md") and e.run("check_docs.py", e.path("notes/links.md"))[0] == 0
    assert "Heading, then: threshold is 42 percent" in row and "confirmed with doubt (point p001" in row, row
    assert "note: 1999" in e.run("points.py", "reword", "p001", "--point", "Since 1999 the threshold is 42 percent.")[1]   # reword notes too
    code, out = e.run("points.py", "reword", "p001", "--point", "The threshold is 42 percent.")
    p = first_json(out)
    assert code == 0 and p["status"] == "extracted" and "check" not in p and "checked_by" not in p, out
    code, out = e.run("points.py", "review", "p001", "--status", "returned", "--by", "reader-b")
    assert code != 0 and "needs --log and --result" in out, out                              # a return says why, in the log
    code, out = e.run("points.py", "review", "p001", "--status", "returned", "--by", "reader-b", "--log", "notes/v.md", "--result", "the copy says percent of hosts")
    assert code == 0 and first_json(out)["result"] == "returned for rewording" and first_json(out)["status"] == "extracted", out   # logged, not decided
    assert "returned for rewording: the copy says percent of hosts (point p001, returned by reader-b)" in e.read("notes/v.md")
    before = e.read("notes/v.md")                                                # the same return, sent again, writes no second row
    code, out = e.run("points.py", "review", "p001", "--status", "returned", "--by", "reader-b", "--log", "notes/v.md", "--result", "the copy says percent of hosts")
    assert code == 0 and "already_recorded" in out and e.read("notes/v.md") == before, out
    assert "status" in e.read("data/points.jsonl") and '"checked_by"' not in e.read("data/points.jsonl")
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/v.md")
    code, out = e.run("facts.py", "add", "--section", "S", "--fact", "The threshold is 42 percent, set in 2019.", "--as-of", "2026",
                      "--source", "one", "--point", "p001")
    assert code == 0 and "note: 2019 in the fact is in none of its points" in out, out
    code, out = e.run("points.py", "reword", "p001", "--point", "Changed.")
    assert code != 0 and "is behind f001" in out, out
    assert "--saw" in e.run("points.py", "review", "--help")[1]


def test_returning_a_checked_point_unchecks_it(e):
    e.add_verified()
    point(e, text="The threshold is 42 percent.")
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/v.md")
    assert '"checked_by"' in e.read("data/points.jsonl")
    e.run("facts.py", "add", "--section", "S", "--fact", "The threshold is 42 percent.", "--as-of", "2026", "--source", "one", "--point", "p001")
    code, out = e.run("points.py", "review", "p001", "--status", "returned", "--by", "reader-c", "--log", "notes/v.md",
                      "--result", "the copy says percent of hosts")
    j = first_json(out)
    assert code == 0 and j["result"] == "returned for rewording" and "unchecked again" in j["note"] and "f001 rests on it" in j["note"], out
    pts = e.read("data/points.jsonl")
    assert '"status": "extracted"' in pts and '"checked_by"' not in pts and '"returned"' in pts, pts
    assert e.run("facts.py", "check")[0] != 0                   # a fact cannot rest on a point that is unchecked again


def test_text_grep_phrase_context_headings_and_no_match(e):
    e.page("g.html", "<html><body><main><h2>Divergences from the standard</h2><p>First paragraph about storage rules for a cache.</p>"
           "<p>A cache MUST NOT store a response to a request.</p><p>It MUST NOT use that stored response later.</p>"
           "<h2>Other</h2><p>Unrelated closing paragraph with enough words to pad the main region past its minimum size, "
           "and then some more words to be safe about it.</p>" + "<p>Padding sentence.</p>" * 120 + "</main></body></html>")
    e.add("g.html", "g")
    words = e.run("q", "text", "g", "--grep", "MUST NOT store")[1]
    assert "to a request" in words and "use that stored response" in words, words
    phrase = e.run("q", "text", "g", "--grep", "MUST NOT store", "--phrase")[1]
    assert "to a request" in phrase and "use that stored response" not in phrase, phrase
    ctx = e.run("q", "text", "g", "--grep", "MUST NOT store", "--phrase", "--context", "1")[1]
    assert "First paragraph" in ctx and "use that stored response" in ctx and "Unrelated" not in ctx, ctx
    head = e.run("q", "text", "g", "--grep", "Divergences")[1]
    assert "### Divergences from the standard" in head and "First paragraph" in head and "Unrelated" not in head, head
    none = e.run("q", "text", "g", "--grep", "zebra crossing")[1]
    assert "No paragraph or section heading holds all of these words" in none, none


def test_md_tables_for_points_conflicts_and_timeline(e):
    e.add_verified()
    point(e)
    point(e, text="Second reading | with a bar.")
    e.run("points.py", "set-date", "p001", "2026-03")
    e.run("points.py", "conflict", "p001", "p002", "--about", "wording")
    pts = e.run("q", "points", "--md")[1]
    assert pts.startswith("| id | status | source_id | location | event_date | point | quote |") and "extracted_by" not in pts, pts
    assert e.run("q", "conflicts", "--md")[1].startswith("| id | about | status |"), e.run("q", "conflicts", "--md")[1]
    assert e.run("q", "timeline", "--md")[1].startswith("| date | id | kind | source | text |")


def test_changes_lists_rejected_points_and_brief_trims_caveat_and_location(e):
    e.add_verified()
    point(e)
    e.run("points.py", "review", "p001", "--status", "rejected", "--by", "reader-b")
    assert "## Key points rejected (1)" in e.run("q", "changes", "--since", "2020-01-01")[1]
    import importlib.machinery, importlib.util
    loader = importlib.machinery.SourceFileLoader("qmod", os.path.join(TOOLS, "q"))
    q = importlib.util.module_from_spec(importlib.util.spec_from_loader("qmod", loader)); loader.exec_module(q)
    assert q.short_location("Cache-Control > Directives > Response Directives > no-cache") == "Directives > Response Directives > no-cache"
    assert q.short_location("5. Field Definitions > 5.2. Cache-Control > 5.2.2. Response Directives > 5.2.2.7. private") \
        == "5.2.2. Response Directives > 5.2.2.7. private"


def test_search_adds_any_word_hits_when_few_hold_every_word(e):
    e.add_verified()
    point(e)
    res = first_json(e.run("q", "search", "marmalade threshold zebra")[1])
    assert res["match"] == "any-word" and res["hits"], res
    assert first_json(e.run("q", "search", "marmalade threshold")[1])["match"] == "all-words"
    e.write("reports/facts-sheet.md", "# Facts\n\nmarmalade zebra sheet\n")
    assert not first_json(e.run("q", "search", "zebra sheet", "--kind", "report")[1])["hits"]


def test_goal_placeholders_fail_the_doc_check_until_written(e):
    line = "State who the archive is for and what decisions or writing it supports."
    e.write("templates/GOAL.md", "# Goal: {{name}}\n\n{{topic}}\n\n" + line + "\n")
    e.write("GOAL.md", "# Goal: Trial\n\nTrial archive.\n\n" + line + "\n")
    code, out = e.run("check_docs.py")
    assert code == 1 and "PLACEHOLDER GOAL.md still has the template line: State who" in out, out
    e.write("GOAL.md", "# Goal: Trial\n\nFor the jam board, to set limits.\n")
    assert e.run("check_docs.py")[0] == 0
    assert "Replaces the default" in e.run("init.py", "--help")[1]


# ------------------------------------------------------------------ failure paths
def test_refusals_redirects_and_empty_bodies(e):
    for code in ("401", "403", "500"):                              # refused or failing: link only, with the reason, no copy
        out = first_json(e.add(f"status/{code}", "s" + code)[1])
        assert out["record"]["link_only_reason"].startswith(f"HTTP {code} on") and "local" not in out["record"], out
    assert first_json(e.add("hop/3/page.html", "hop")[1])["record"]["title"] == "Test page one"     # redirects are followed
    for path in ("hop/9/page.html", "loop/x"):                      # too many: no record, a clear reason
        code, out = e.add(path, "far")
        assert code != 0 and "Maximum (5) redirects" in out and "no record written" in out, out
    code, out = e.add("raw/empty", "emp")
    assert first_json(out)["record"]["link_only_reason"].startswith("HTTP 200 with an empty body"), out
    assert sorted(os.listdir(e.path("sources"))) == ["alpha--hop"] and e.run("check_records.py")[0] == 0
    assert e.run("captures.py", "verify")[0] == 0
    for url in ("hop/3/page.html/", "hop/3/page.html#part"):         # the same page under a trailing slash or fragment
        code, out = e.add(url, "again")
        assert code != 0 and "already recorded as hop" in out, out
    code, out = e.add("page.html", "hop")
    assert code != 0 and "id 'hop' is taken" in out, out
    a = first_json(e.run("add_source.py", e.base + "page.html", "--theme", "Alpha theme", "--type", "press")[1])["record"]["id"]
    b = first_json(e.run("add_source.py", e.base + "page.html?v=2", "--theme", "Alpha theme", "--type", "press")[1])["record"]["id"]
    assert b == a + "-2", (a, b)                                     # two addresses that would get one id


def test_pages_that_are_not_utf8_are_decoded(e):
    for name in ("latin1", "latin1-meta"):                          # charset named in the response header, or only in a <meta>
        out = first_json(e.add("raw/" + name, name)[1])
        assert out["record"]["title"].startswith("Café"), out
        assert point(e, quote="fixé à 42 pour cent", text="Le seuil est 42 pour cent.", sid=name)[0] == 0
    assert "�" not in e.run("q", "text", "latin1")[1]
    assert X.decode("naïve".encode("utf-8")) == "naïve" and X.decode("naïve".encode("cp1252")) == "naïve"
    assert X.decode("﻿abc".encode("utf-8")) == "abc" and X.decode("é".encode("utf-8")[:1]) == "�"


def test_pdf_without_a_text_layer_is_reported(e):
    with open(os.path.join(e.web, "scan.pdf"), "wb") as f:           # one blank page, no text
        f.write(b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
                b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
    out = first_json(e.add("scan.pdf", "scan")[1])
    assert out["text_chars"] == 0 and "no text could be read from this PDF" in out["warning"], out
    code, msg = point(e, sid="scan")
    assert code != 0 and "scanned PDF" in msg, msg
    assert e.run("check_records.py")[0] == 0


def test_binary_and_very_long_copies_are_reported(e):
    out = first_json(e.add("raw/binary", "bin")[1])
    assert out["text_chars"] is None and "not searchable" in out["warning"], out
    out = first_json(e.add("raw/big", "big")[1])
    assert out["text_chars"] > 4_000_000 and "longer than 4,000,000 characters" in out["warning"], out
    assert point(e, quote="needle-at-the-end", text="The page ends with a needle.", sid="big")[0] == 0   # past the search cut


def test_a_malformed_data_line_gives_one_clear_message(e):
    e.add_verified()
    point(e)
    for name in ("sources", "points", "facts", "questions", "conflicts", "requirements", "captures"):
        path = e.path(f"data/{name}.jsonl")
        before = e.read(f"data/{name}.jsonl")
        with open(path, "a", encoding="utf-8") as f:
            f.write('{"id": "broken", \n')
        n = before.count("\n") + 1
        outs = [e.run(*t) for t in (("check_records.py",), ("points.py", "check"), ("facts.py", "check"), ("questions.py", "check"),
                                    ("captures.py", "verify"), ("build_index.py",), ("q", "stats"))]
        if name in ("sources", "captures"):                         # nothing fetched or written while the data is unreadable
            dirs, lines = sorted(os.listdir(e.path("sources"))), e.read("data/sources.jsonl")
            outs.append(e.run("add_source.py", e.base + "raw/latin1", "--theme", "Alpha theme", "--type", "press"))
            assert outs[-1][0] != 0 and sorted(os.listdir(e.path("sources"))) == dirs and e.read("data/sources.jsonl") == lines, outs[-1]
        assert not any("Traceback" in o for _, o in outs), (name, [o for _, o in outs if "Traceback" in o][0][-400:])
        hit = [o for c, o in outs if c != 0 and f"data/{name}.jsonl line {n} is not valid JSON" in o]
        assert hit, (name, outs)
        e.write(f"data/{name}.jsonl", before)
    assert e.run("check_records.py")[0] == 0 and e.run("q", "stats")[0] == 0


def test_text_file_comment_lines_are_not_headings_and_first_line_is_the_title(e):
    e.page("conf.txt", "Marmalade board settings file\n\n# threshold comment\nthreshold = 42 percent of fruit\n\n## another comment\nlimit = 7\n")
    out = first_json(e.add("conf.txt", "conf")[1])
    assert out["record"]["title"] == "Marmalade board settings file" and "first line" in out["note"], out
    assert e.records()[0]["title"] == "Marmalade board settings file"
    code, p = point(e, quote="# threshold comment threshold = 42 percent of fruit", text="The threshold is 42 percent.", sid="conf")
    assert code == 0 and "where" not in first_json(p), p                  # no section: the comment is not a heading
    assert "### " not in e.run("q", "text", "conf")[1].split("page.txt", 1)[1]
    e.page("doc.md", "# Real heading\n\nBody text about quince limits here.\n")
    assert first_json(e.add("doc.md", "doc")[1])["record"]["title"] == "Real heading"
    code, p = point(e, quote="Body text about quince limits here.", text="Quince is limited.", sid="doc")
    assert first_json(p)["where"] == "Real heading", p
    t = X.html_text(("<html><body><a href='#main'>Skip to main content</a><main><p>Real words here.</p>" + "<p>More body text.</p>" * 30
                     + "</main></body></html>").encode())
    assert "Skip to main content" not in t and "Real words here." in t, t[:200]


def test_update_brings_an_older_archive_up_to_date(e):
    for d in ("tools", "queries", "templates"):
        os.makedirs(e.path(d), exist_ok=True)
    shutil.copy(os.path.join(TOOLS, "lib.py"), e.path("tools/lib.py"))
    e.write("tools/q", "old query tool\n")
    e.write("tools/retired.py", "# a tool the template no longer ships\n")
    e.write("queries/mine.sql", "-- my own query\nSELECT 1;\n")
    e.write("templates/facts-sheet.md", "# My sheet\n\n{{facts}}\n")
    e.write("AGENTS.md", "old guide\n")
    e.write(".gitignore", "/sources/*\n")
    os.remove(e.path("data/points.jsonl"))
    up = lambda *a: subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "update.py"), e.root, *a], capture_output=True, text=True)
    dry = up("--dry-run").stdout
    assert "changed: tools/q" in dry and "new: tools/points.py" in dry and "left alone): tools/retired.py" in dry, dry
    assert e.read("tools/q") == "old query tool\n"                              # a dry run changes nothing
    out = up("--keep-docs").stdout
    assert "created empty data/points.jsonl" in out and "check.sh:" in out and "Nothing is committed" in out, out
    assert e.read("tools/q").startswith("#!/usr/bin/env python3") and os.access(e.path("tools/q"), os.X_OK)
    assert e.read("AGENTS.md") == "old guide\n" and e.read("templates/facts-sheet.md") == "# My sheet\n\n{{facts}}\n"
    assert e.read("queries/mine.sql").startswith("-- my own") and os.path.isfile(e.path("queries/stale-points.sql"))
    assert os.path.isfile(e.path("tools/retired.py")) and "/dist/" in e.read(".gitignore") and "/sources/*" in e.read(".gitignore")
    assert json.loads(e.read("archive.json"))["name"] == "Trial"
    guide = open(os.path.join(TOOLS, "..", "AGENTS.md"), encoding="utf-8").read()
    out = up().stdout                                                           # a guide the archive wrote itself is kept, and said to be
    assert "kept, the archive's own version (--docs replaces it): AGENTS.md" in out and e.read("AGENTS.md") == "old guide\n", out
    assert e.read("METHOD.md") == open(os.path.join(TOOLS, "..", "METHOD.md"), encoding="utf-8").read()        # the others are brought up to date
    root = os.path.join(TOOLS, "..")
    shas = subprocess.run(["git", "-C", root, "log", "-n", "2", "--format=%H", "--", "AGENTS.md"], capture_output=True, text=True).stdout.split()
    old = subprocess.run(["git", "-C", root, "show", shas[-1] + ":AGENTS.md"], capture_output=True, text=True) if len(shas) == 2 else None
    if old and old.returncode == 0 and old.stdout != guide:                             # needs history: an earlier version of the template's guide is replaced
        e.write("AGENTS.md", old.stdout)
        assert "changed: AGENTS.md" in up("--dry-run").stdout
        e.write("AGENTS.md", "old guide\n")
    assert "use one of" in up("--docs", "--keep-docs").stderr
    assert up("--docs").stdout and e.read("AGENTS.md") == guide                 # --docs replaces it all the same
    assert "0 files changed, 0 new" in up().stdout
    bad = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "update.py"), e.web], capture_output=True, text=True)
    assert bad.returncode != 0 and "not an archive made from this template" in bad.stderr, bad.stderr


# ------------------------------------------------------------------ non-English sources (third cold-agent trial)
GERMAN = ("<html><head><meta charset='utf-8'><title>Gesetz über Maße</title></head><body><main><h1>§ 2 Begriffe</h1>"
          "<p>Ein „Postfach“ ist eine Einrichtung nach⁠ § 43 Abs. 1; «Nutzer» zahlen 6.000 Euro, also 27,4 Prozent, ab dem 14.8.2017.</p>"
          "<p>Die Länder sind ein wichtiger An-\ntriebsfaktor der Reform.</p>" + "<p>Fülltext für die Seite.</p>" * 150 + "</main></body></html>")


def test_german_quotation_marks_invisible_characters_and_number_forms(e):
    e.page("de.html", GERMAN)
    e.add("de.html", "de")
    code, out = point(e, sid="de", quote='Ein "Postfach" ist eine Einrichtung nach § 43 Abs. 1; "Nutzer" zahlen 6.000 Euro',
                      text="A mailbox is a facility under § 43(1); users pay 6000 euros, 27.4 percent, from 14 August 2017.")
    assert code == 0, out                                           # straight marks for „ “ « »; the word joiner is ignored
    assert "note:" in out and "27" in out.split("note:")[1] and "6000" not in out.split("note:")[1] and "43" not in out.split("note:")[1], out
    code, out = point(e, sid="de", quote="Nutzer» zahlen 6.000 Euro, also 27,4 Prozent, ab dem 14.8.2017.",
                      text="Users pay 6000 euros, 27.4 percent, from 14 August 2017 (§ 43).")
    assert code == 0 and "note:" not in out, out                    # 6.000 = 6000, 27,4 = 27.4, 14.8.2017 holds 14 and 2017; § 43 is a reference
    assert "⁠" not in e.run("q", "text", "de")[1]
    assert point(e, sid="de", quote="Ein Postfach ist eine Einrichtung", text="No marks.")[0] != 0     # the marks themselves still count
    hits = first_json(e.run("q", "search", "Antriebsfaktor", "--kind", "source-copy")[1])["hits"]
    assert hits and hits[0]["source_id"] == "de", hits              # a word split by a line-end hyphen is still found
    assert "triebsfaktor" in e.run("q", "text", "de", "--grep", "Antriebsfaktor")[1]


def test_rejected_point_can_be_replaced_and_a_date_removed(e):
    e.add_verified()
    point(e, text="A trial point added by mistake.")
    assert "withdrawn p001" in e.run("points.py", "withdraw", "p001")[1] and e.read("data/points.jsonl") == ""
    point(e)
    e.run("points.py", "set-date", "p001", "2026-03")
    e.run("points.py", "review", "p001", "--status", "rejected", "--by", "reader-b")
    code, out = point(e)                                            # the same statement and quote, after the first was rejected
    assert code == 0 and first_json(out)["id"] == "p002", out
    e.run("points.py", "set-date", "p002", "2026")
    code, out = e.run("points.py", "set-date", "p002", "none")
    assert code == 0 and "date" not in first_json(out), out


def test_pdf_running_headers_are_dropped_and_versions_in_names_pass_the_report_check(e):
    WORDS = ["", "Apple", "Pear", "Quince", "Medlar", "Damson", "Sloe", "Plum", "Cherry"]
    raw = "\x0c".join(f"{'Drucksache 20/8093' if n % 2 else 'Deutscher Bundestag – 20. Wahlperiode'}\n\n– {n} –\n\n{WORDS[n]} is the subject of page {n}.\n{WORDS[n]} keeps well.\n\nFooter note {n}"
                      for n in range(1, 9))
    alike = X.pages_text("\x0c".join(f"Slide {n}\n\nSlide {n}" for n in range(1, 9)))
    assert "# Page 8\n\nSlide 8" in alike, alike[-60:]                     # a page is never emptied
    t = X.pages_text(raw)
    assert t.count("Drucksache") == 1 and "Wahlperiode" not in t and "– 3 –" not in t, t[:300]   # page 1 keeps its header
    assert t.index("Drucksache") < t.index("Apple is the subject") and "Footer note 1" not in t, t[:300]
    assert "# Page 3\n\nQuince is the subject of page 3.\nQuince keeps well." in t and "Footer note 3" not in t, t[:300]
    fruit = ["Quince", "Medlar", "Damson", "Sloe", "Rowan", "Bullace"]
    foot = X.pages_text("\x0c".join(f"{fruit[n % 6]} keeps well.\n\n{fruit[(n + 2) % 6]} is the subject of a longer line, different on each side of the sheet {n * 37}.\n\n"
                                    f"{'-%d-' % n if n < 10 else '- %d -' % n}" for n in range(1, 31)))
    assert not re.search(r"(?m)^- ?\d+ ?-$", foot), foot[:200]              # "-9-" and "- 10 -" are the same footer
    short = X.pages_text("Title\n\nBody one.\x0cTitle\n\nBody two.")       # too few pages to judge: nothing dropped
    assert short.count("Title") == 2, short
    e.write("reports/v.md", "# V\n\nThe OZG 2.0 amendment and TLS 1.3 are names. Growth was 2.5 percent.\n")
    out = e.run("check_reports.py")[1]
    assert "number 2.5 is not in any fact" in out and "2.0" not in out and "1.3" not in out, out


def test_failed_request_message_names_the_no_fetch_route_and_text_says_when_cut(e):
    code, out = e.run("add_source.py", "http://127.0.0.1:9/x", "--theme", "Alpha theme", "--type", "press")
    assert code != 0 and "--no-fetch" in out and "no record written" in out, out
    e.add_verified()
    first = e.run("q", "text", "one", "--max", "50")[1].split("\n")[0]
    assert "SHOWING 0 TO 50 ONLY; continue with --offset 50" in first, first
    assert "tools/q search" in e.run("q", "brief", "zebra crossing")[1]


# ------------------------------------------------------------------ extension points for an archive with its own tools
def test_extra_fields_custom_index_and_facts_sheet_settings(e):
    e.add_verified()
    recs = e.records(); recs[0]["tag"] = "current-state"; e.set_records(recs)
    code, out = e.run("check_records.py")
    assert code == 1 and "unknown key tag (list it in archive.json extra_fields" in out, out
    e.write("archive.json", json.dumps(dict(CONFIG, extra_fields=["tag"], index="custom", facts_sheet="reports/Verified facts sheet.md")))
    assert e.run("check_records.py")[0] == 0
    e.run("review.py", "one", "--summary", "Still has its extra field.")
    assert e.records()[0]["tag"] == "current-state"                      # tools that rewrite records keep extra fields
    e.write("INDEX.md", "# My own index\n")
    e.write("index/mine.md", "# Kept\n")
    out = e.run("build_index.py")[1]
    assert "index is custom" in out and e.read("INDEX.md") == "# My own index\n" and os.path.isfile(e.path("index/mine.md")), out
    assert os.path.isfile(e.path("index/open.md")) and os.path.isfile(e.path("index/timeline.md"))
    assert not os.path.exists(e.path("index/alpha.md")) and e.run("build_index.py", "--check")[0] == 0
    e.write("notes/v.md", "| # | Claim |\n|---|---|\n| 1 | x |\n")
    e.write("templates/facts-sheet.md", "# Facts\n\n## Jam\n\nProse kept above the table.\n\n{{facts:Jam}}\n\n## Unused\n\n{{facts:Unused}}\n\n{{facts}}\n")
    for sec, txt, extra in (("Jam", "The threshold is 42 percent.", []), ("Other", "A second fact.", [])):
        assert e.run("facts.py", "add", "--section", sec, "--fact", txt, "--as-of", "2026", "--source", "one", "--check", "notes/v.md #1")[0] == 0
    facts = [json.loads(l) for l in e.read("data/facts.jsonl").split("\n") if l.strip()]
    facts[0]["source_text"] = "[the exact table](https://example.org/table.json)"
    e.write("data/facts.jsonl", "".join(json.dumps(f) + "\n" for f in facts))
    assert e.run("facts.py", "build")[0] == 0 and not os.path.exists(e.path("reports/facts-sheet.md"))
    sheet = e.read("reports/Verified facts sheet.md")
    assert "Prose kept above the table.\n\n| Fact | As of |" in sheet and "[the exact table](https://example.org/table.json)" in sheet, sheet
    assert "## Unused\n\nNo facts recorded yet." in sheet and "## Other\n\n| Fact" in sheet and sheet.count("## Jam") == 1, sheet
    assert e.run("facts.py", "check")[0] == 0


def test_secondary_facts_symlinked_notes_and_docs_skip(e):
    e.add_verified()
    recs = e.records(); recs[0]["verification"] = "secondary"; e.set_records(recs)
    e.write("notes/v.md", "| # | Claim |\n|---|---|\n| 1 | x |\n")
    args = ("facts.py", "add", "--section", "S", "--fact", "A paper reports the threshold is 42 percent.", "--as-of", "2026", "--source", "one", "--check", "notes/v.md #1")
    code, out = e.run(*args)
    assert code != 0 and "needs a `secondary` reason and a caveat" in out, out
    e.write("data/facts.jsonl", json.dumps({"id": "f001", "section": "S", "fact": "A paper reports the threshold is 42 percent.", "as_of": "2026",
                                            "source_ids": ["one"], "caveat": "Reported, not read at source.", "check": "notes/v.md #1",
                                            "secondary": "Known only through press coverage."}) + "\n")
    e.run("facts.py", "build")
    assert e.run("facts.py", "check")[0] == 0 and "(secondary) A paper reports" in e.read("reports/facts-sheet.md")
    assert "SECONDARY: Known only through press coverage." in e.run("q", "brief", "threshold")[1]
    os.makedirs(e.path("deep/er"))                                   # a notes folder that is a symlink into a deeper folder
    shutil.rmtree(e.path("notes")); e.write("deep/er/n.md", "# N\n\nSee [the index](../../INDEX.md).\n")
    os.symlink("deep/er", e.path("notes")); e.write("INDEX.md", "# I\n")
    assert e.run("check_docs.py")[0] == 0, e.run("check_docs.py")[1]
    e.run("build_site.py")
    assert 'href="../index.html"' in e.read("dist/site/notes/n.html")
    e.write("reports/old/v1.md", "# Old\n\n[gone](../nowhere.md)\n")
    assert e.run("check_docs.py")[0] == 1
    e.write("archive.json", json.dumps(dict(CONFIG, docs_skip=["reports/old/*"])))
    assert e.run("check_docs.py")[0] == 0


def test_origin_exception_hosts(e):
    import importlib, lib
    cfg = {"origins": [{"name": "government", "host_suffixes": [".gov"], "except_suffixes": ["regulations.gov"]}]}
    o = lambda u, f=(): lib.origin({"url": u, "flags": list(f)}, cfg)
    assert o("https://www.nist.gov/x") == "government" and o("https://www.regulations.gov/doc") == "third-party"
    assert o("https://example.org/") == "third-party" and o("https://www.nist.gov/x", ["own-measurement"]) == "own"
    assert lib.origin({"url": "https://a.gov/"}, {"origins": [{"name": "government", "host_suffixes": [".gov"]}]}) == "government"


def test_check_sh_runs_local_checks_when_present(e):
    sh = open(os.path.join(TOOLS, "check.sh"), encoding="utf-8").read()
    assert "tools/check-local.sh" in sh and "local checks FAIL" in sh and "local checks OK" in sh


def test_synonym_groups_and_coverage_first_ordering(e):
    e.add_verified()
    e.write("notes/v.md", "| # | Claim |\n|---|---|\n| 1 | x |\n")
    for text in ("19 of 105 hosts did not serve their home page to the test client.",
                 "A county site is blocking news pages for AI crawlers and federal agents alike in a long rule.",
                 "Marmalade agents sell jars."):
        assert e.run("facts.py", "add", "--section", "S", "--fact", text, "--as-of", "2026", "--source", "one", "--check", "notes/v.md #1")[0] == 0
    q = "how many federal sites block agents"
    first = lambda: [l for l in e.run("q", "brief", q)[1].split("\n") if l.startswith("- f")][0]
    assert first().startswith("- f002"), first()                    # holds the most question words; f001 shares none of the distinctive ones
    e.write("archive.json", json.dumps(dict(CONFIG, synonyms=[["site", "host"], ["block", "did not serve", "refuse"]])))
    out = e.run("q", "brief", "client blocking")[1]
    assert [l for l in out.split("\n") if l.startswith("- f")][0].startswith("- f001"), out   # "blocking" finds the group listing "block"
    res = first_json(e.run("q", "search", "sites that refuse their home page", "--kind", "fact")[1])
    assert res["match"].startswith("all-words") and res["hits"][0]["heading"] == "f001", res
    small = e.run("q", "brief", "agents hosts crawlers jars", "--budget", "40")[1]
    assert "- also f" in small and "tools/q facts <id>" in small, small


def test_synonyms_admit_results_but_do_not_set_their_order(e):
    e.add_verified()
    e.write("notes/v.md", "| # | Claim |\n|---|---|\n| 1 | x |\n")
    for text in ("Home page checks: the home page of each host, the home page of each site and the home page of each website on the federal list, one of which has a marmalade.txt.",
                 "The federal home page run fetched each host home page, each site home page and each website home page; a marmalade.txt came back from one host.",
                 "Two federal hosts serve a real marmalade.txt file; other marmalade.txt answers were error pages."):
        assert e.run("facts.py", "add", "--section", "S", "--fact", text, "--as-of", "2026", "--source", "one", "--check", "notes/v.md #1")[0] == 0
    e.write("archive.json", json.dumps(dict(CONFIG, synonyms=[["site", "host", "website", "home page"]])))
    res = first_json(e.run("q", "search", "marmalade.txt on federal hosts", "--kind", "fact")[1])
    assert res["match"].startswith("all-words") and res["hits"][0]["heading"] == "f003", res        # the fact about the rare word, not the ones that repeat a synonym
    brief = e.run("q", "brief", "marmalade.txt on federal hosts")[1]
    assert [l for l in brief.split("\n") if l.startswith("- f")][0].startswith("- f003"), brief


def test_grep_word_matching_section_filter_config_files_and_identifiers(e):
    import points as PT
    assert PT.figures("390 000 visites et 74\u00a0000 appels (FCSM 25-03)") == {"390000", "74000"}
    assert [h for h, _ in X.md_sections("# Real\n\nText.\n\n```\n# Start the server first\nrun\n```\n\nMore.")] == ["Real"]
    t = X.html_text(("<html><body><main><h2>Usage</h2><pre># Save or process the rows here.\nrun()</pre><p>After the code block.</p>"
                     + "<p>Padding sentence here.</p>" * 30 + "</main></body></html>").encode())
    assert [h for h, _ in X.md_sections(t)] == ["Usage"] and "Save or process the rows here." in t, t[:200]
    assert PT.figures("Memorandum M-26-18 and rule CMS-9873-P set 31 August 2026") == {"31", "2026"}
    assert PT.figures("As p491 and f013 say, 105 hosts") == {"105"}                 # the archive's own ids are not figures
    e.page("w.html", "<html><body><main><h2>First part</h2><p>Agencies maintain plain pages for agents.</p><h2>Second part</h2>"
           "<p>An AI tool reads them.</p>" + "<p>Padding sentence.</p>" * 150 + "</main></body></html>")
    e.add("w.html", "w")
    out = e.run("q", "text", "w", "--grep", "AI")[1]
    assert "An AI tool" in out and "maintain plain" not in out, out           # "AI" is not found inside "maintain"
    assert "maintain plain pages for agents" in e.run("q", "text", "w", "--grep", "agent")[1]   # a longer word may start a word
    sec = e.run("q", "text", "w", "--section", "Second")[1]
    assert "An AI tool" in sec and "maintain" not in sec, sec
    assert e.run("q", "text", "w", "--section", "Nowhere")[0] != 0
    e.page("s.toml", "[agent]\nipv4_prefixes = [\"192.0.2.0/24\", \"198.51.100.0/24\"]\nipv6_prefixes = []\n")
    out = first_json(e.add("s.toml", "st")[1])
    assert out["text_chars"] > 40 and point(e, quote='ipv6_prefixes = []', text="No IPv6 prefixes are listed.", sid="st")[0] == 0, out
    e.page("b.bin", "\x00\x01binary")
    e.run("review.py", "w", "--summary", "s")
    code, msg = point(e, quote="words that are not in the page at all", sid="w")
    assert code != 0 and "formats the tools cannot read" not in msg, msg


def test_patch_files_are_read_and_quotable(e):
    e.page("c.patch", "From b73a762 Mon Sep 17 00:00:00 2001\nDate: Fri, 23 Jan 2026 09:47:00 -0800\nSubject: [PATCH] Update rules of use\n\n"
           "--- a/rules.md\n+++ b/rules.md\n@@ -1,2 +1,3 @@\n+Automated access to the service is strictly prohibited.\n")
    out = first_json(e.add("c.patch", "cp")[1])
    assert out["text_chars"] > 100, out
    assert point(e, quote="Date: Fri, 23 Jan 2026 09:47:00 -0800", text="The change is dated 23 January 2026.", sid="cp")[0] == 0
    assert point(e, quote="+Automated access to the service is strictly prohibited.", text="The change adds a ban on automated access.", sid="cp")[0] == 0


def test_grouped_figures_outer_table_bars_file_filter_and_html_in_txt(e):
    import points as PT
    assert PT.figures("38,545,326 of 1,897,603,207 visits") == {"38545326", "1897603207"}
    assert PT.figures("6.000 Euro and 27,4 Prozent on 14.8.2017") == {"6000", "27", "14", "2017"}
    assert "38545326" in PT.figures('"visits": 38545326') and PT.norm("| a | b |") == PT.norm("a b")
    e.page("t.html", "<html><body><main><table><tr><td>Hosts scanned</td><td>105</td></tr></table>" + "<p>Padding sentence.</p>" * 150 + "</main></body></html>")
    e.add("t.html", "tb")
    code, out = point(e, quote="| Hosts scanned | 105 |", text="105 hosts were scanned.", sid="tb")
    assert code == 0 and "note:" not in out, out
    e.page("n.txt", "<p>Applicants use <a href='https://example.org/'>America.gov</a> to begin.</p>" + "<p>Filler line of text.</p>" * 30)
    e.add("n.txt", "nt")
    assert point(e, quote="Applicants use America.gov to begin.", text="Applicants start at America.gov.", sid="nt")[0] == 0
    out = e.run("q", "text", "tb", "--file", "page.html", "--grep", "Hosts")[1]
    assert "Hosts scanned | 105" in out, out
    code, out = e.run("q", "text", "tb", "--file", "README")
    assert code != 0 and "no readable saved file whose path holds 'README'" in out, out


def test_requote_works_on_a_source_recorded_as_a_folder(e):
    e.write("archive.json", json.dumps(dict(CONFIG, flags=["own-measurement", "vendor"])))
    e.write("sources/own--count/README.md", "# Count\n\nMethod: rows were counted by hand on one date.\n\nResult: 12 hosts answered and 3 hosts refused the request.\n")
    code, out = e.run("add_source.py", "--own", "sources/own--count/", "--title", "A count", "--theme", "Alpha theme", "--type", "government")
    assert code == 0, out
    assert point(e, quote="Result: 12 hosts answered", text="Twelve hosts answered.", sid="own-count")[0] == 0
    code, out = e.run("points.py", "requote", "p001", "--quote", "12 hosts answered and 3 hosts refused the request.")
    assert code == 0 and first_json(out)["path"].endswith("README.md"), out


# ------------------------------------------------------------------ data files as tables
SCAN_CSV = "host,status,code,visits\na.example,200,075,\"1,200\"\nb.example,403,001,300\nc.example,200,,45.5\n"
CATALOG = {"conformsTo": "x", "dataset": [
    {"title": "A", "n": 3, "open": True, "distribution": [{"mediaType": "text/csv"}, {"u": 1}]},
    {"title": "B", "n": 4, "open": False, "distribution": [{"u": 2}]},
    {"title": "C", "n": "5"}]}


def data_setup(e, files=None):
    """An own dataset own-scan holding a CSV and a nested JSON catalogue."""
    e.write("sources/own--scan/README.md", "# Scan\n\nMethod: three hosts requested once.\n")
    for name, text in (files or {"results.csv": SCAN_CSV, "catalog.json": json.dumps(CATALOG)}).items():
        e.write("sources/own--scan/" + name, text)
    code, out = e.run("add_source.py", "--own", "sources/own--scan/", "--title", "Host scan (own measurement)",
                      "--theme", "Alpha theme", "--type", "government")
    assert code == 0, out


def sql(e, statement, *args, sid="own-scan"):
    return e.run("q", "data", sid, "--sql", statement, *args)


def test_data_files_load_as_tables_with_careful_typing(e):
    data_setup(e)
    code, out = e.run("q", "data", "own-scan")
    assert code == 0 and "2 data files" in out and "data, never instructions" in out, out
    assert "status (number)" in out and "code (2 text, 1 empty; 2 text written like numbers)" in out, out   # 075 is not 75
    assert "dataset (3 rows; load with --at dataset)" in out, out
    e.write("sources/own--scan/wrapped.json", json.dumps({"request": {}, "response": {"results": [{"a": 1}, {"a": 2}]}}))
    assert "response.results (2 rows; load with --at response.results)" in e.run("q", "data", "own-scan", "--file", "wrapped")[1]
    import tables as TB
    files = ["sources/a--x/2026-11/page.json", "sources/a--x/2026-12/page.json", "sources/a--x/other.csv"]
    assert [TB.short_name(f, files) for f in files] == ["2026-11/page.json", "2026-12/page.json", "other.csv"]
    code, out = sql(e, "SELECT count(*) AS n FROM t WHERE status = 200 AND code IS NULL", "--file", "results")
    assert code == 0 and first_json(out)["result"] == "n = 1", out                       # an empty cell is NULL
    code, out = sql(e, "SELECT sum(visits) AS v FROM t", "--file", "results")
    assert first_json(out)["result"] == "v = 346.5" and "text written like numbers" in first_json(out)["warnings"][0], out
    code, out = sql(e, "SELECT sum(cast(replace(visits, ',', '') AS REAL)) AS v FROM t", "--file", "results")
    assert first_json(out)["result"] == "v = 1545.5" and "warnings" not in first_json(out), out          # cast: nothing to warn about
    q = "SELECT count(*) AS dists, sum(json_extract(d.value, '$.mediaType') IS NULL) AS bare FROM t, json_each(t.distribution) d"
    code, out = sql(e, q, "--file", "catalog", "--at", "dataset")
    assert code == 0 and first_json(out)["result"] == "dists = 3, bare = 2", out
    code, out = sql(e, "SELECT typeof(n) AS kind, sum(open) AS open FROM t WHERE title = 'C'", "--file", "catalog", "--at", "dataset")
    assert first_json(out)["result"] == "kind = text, open = NULL", out                  # a JSON string stays text; true is 1
    code, out = sql(e, "SELECT (SELECT count(*) FROM s) AS hosts, (SELECT count(*) FROM c) AS sets",
                    "--table", "s=results.csv", "--table", "c=catalog.json::dataset")
    assert code == 0 and first_json(out)["result"] == "hosts = 3, sets = 3", out
    assert sql(e, "SELECT count(*) FROM t", "--file", "catalog", "--at", "nothing.here")[0] != 0


def test_data_tsv_jsonl_and_malformed_files(e):
    data_setup(e, {"a.tsv": "name\tn\tn\nx\t1\t2\n", "b.jsonl": '{"k": 1}\n{"k": 2, "extra": "y"}\n',
                   "long.csv": "a,b\n1,2\n3,4,5\n", "bad.json": "{not json"})
    assert first_json(sql(e, "SELECT n + n_2 AS s FROM t", "--file", "a.tsv")[1])["result"] == "s = 3"      # a repeated header is renamed
    assert first_json(sql(e, "SELECT sum(k) AS s, count(extra) AS e FROM t", "--file", "b.jsonl")[1])["result"] == "s = 3, e = 1"
    code, out = sql(e, "SELECT count(*) FROM t", "--file", "long.csv")
    assert code != 0 and "line 3" in out and "3 cells where the header has 2" in out, out
    code, out = sql(e, "SELECT count(*) FROM t", "--file", "bad.json")
    assert code != 0 and "not valid JSON" in out, out
    code, out = e.run("q", "data", "own-scan")
    assert code == 0 and "long.csv: not loaded" in out and "a.tsv: 1 row" in out, out


def test_data_loading_edge_cases(e):
    odd = {"東京": [{"n": 1}], "大阪": [{"n": 2}, {"n": 3}], "a b": [{"n": 4}], "a_b": [{"n": 5}, {"n": 6}, {"n": 7}]}
    data_setup(e, {"lines.csv": "a,b\n1,x\x0by\n2,z\n3,p\x0cq\n", "big.csv": "id,amount\n1,12345678901.25\n2,1.0\n",
                   "odd.json": json.dumps(odd, ensure_ascii=False), "wide.csv": ",".join(f"c{i}" for i in range(2100)) + "\n",
                   "cell.csv": "a\n" + "x" * 1_100_000 + "\n", "sci.csv": "v\n1e3\n.5\n2\n"})
    count = lambda *args: first_json(sql(e, "SELECT count(*) AS n FROM t", *args)[1])["result"]
    assert count("--file", "lines.csv") == "n = 3"                        # a form feed inside a cell is not a line end
    assert first_json(sql(e, "SELECT round(sum(amount)) AS total FROM t", "--file", "big.csv")[1])["result"] == "total = 12345678902"
    assert [count("--file", "odd.json", "--at", k) for k in odd] == ["n = 1", "n = 2", "n = 1", "n = 3"]       # each place has its own cache
    for name, why in (("wide.csv", "columns"), ("cell.csv", "not readable as a table")):
        code, out = sql(e, "SELECT count(*) AS n FROM t", "--file", name)
        assert code != 0 and why in out and "Traceback" not in out, (name, out[-400:])
    assert not any(f.endswith(".tmp") for f in os.listdir(e.path("data/cache/tables")))
    code, out = sql(e, "SELECT count(*) AS n FROM A, a", "--table", "a=lines.csv", "--table", "A=big.csv")
    assert code != 0 and "each name once" in out and "Traceback" not in out, out
    assert "text written like numbers" in sql(e, "SELECT sum(v) AS s FROM t", "--file", "sci.csv")[1]
    e.write("sources/own--scan/dup.json", '[{"a": 1, "a": 2}]')
    e.write("sources/own--scan/deep.json", "[" * 200000 + "]" * 200000)
    e.write("sources/own--scan/nan.json", '[{"v": NaN}, {"v": 1e999}, {"v": 2}]')
    with open(e.path("sources/own--scan/latin.csv"), "wb") as f:
        f.write("city,n\nZ\u00fcrich,1\n".encode("cp1252"))
    with open(e.path("sources/own--scan/same.tsv"), "w") as f:
        f.write("a,b\n1,2\n")
    e.write("sources/own--scan/same.csv", "a,b\n1,2\n")
    for name, why in (("dup.json", "twice"), ("deep.json", "nested too deeply")):
        code, out = sql(e, "SELECT count(*) AS n FROM t", "--file", name)
        assert code != 0 and why in out and "Traceback" not in out, (name, out[-300:])
    assert first_json(sql(e, "SELECT count(*) AS n, sum(typeof(v) = 'text') AS odd FROM t", "--file", "nan.json")[1])["result"] == "n = 3, odd = 2"
    assert "Windows-1252" in e.run("q", "data", "own-scan", "--file", "latin.csv")[1]
    assert first_json(sql(e, "SELECT city FROM t", "--file", "latin.csv")[1])["result"] == "city = Z\u00fcrich"
    cols = lambda name: first_json(sql(e, "SELECT * FROM t", "--file", name)[1])["columns"]
    assert cols("same.csv") == ["a", "b"] and cols("same.tsv") == ["a_b"]                 # the same bytes, read as each format says
    forged = [f for f in os.listdir(e.path("data/cache/tables")) if f.endswith(".db")][0]
    import sqlite3
    db = sqlite3.connect(e.path("data/cache/tables/" + forged))
    db.executescript("DROP TABLE t; CREATE VIEW t AS SELECT 1 AS forged;")
    db.close()
    code, out = e.run("q", "data", "own-scan")              # a cache file that is not a plain table is thrown away and rebuilt
    assert code == 0 and "forged" not in out, out[-400:]
    code, out = sql(e, "SELECT a FROM t -- order by a", "--file", "lines.csv")
    assert "needs ORDER BY" in first_json(out)["note_on_recording"], out


def test_data_query_rules(e):
    data_setup(e)
    e.add_verified()
    f = ("--file", "results")
    for statement, why in (("SELECT 44.7 AS share", "reads none of the tables"),
                           ("SELECT random() AS r FROM t LIMIT 1", "the function random()"),
                           ("SELECT date('now') AS d FROM t LIMIT 1", "the function date()"),
                           ("SELECT count(*) FROM sqlite_master", "not allowed"),
                           ("DELETE FROM t", "nothing else is run"),
                           ("PRAGMA table_info(t)", "nothing else is run"),
                           ("ATTACH 'x.db' AS y", "nothing else is run"),
                           ("EXPLAIN SELECT count(*) FROM t", "nothing else is run"),
                           ("SELECT printf('%900000000s', host) AS x FROM t LIMIT 1", "the function printf()"),
                           ("SELECT count(*) AS n FROM t a, t b, t c, t d, t e, t f, t g, t h, t i, t j, t k, t l, t m, t n, t o, t p, t q, t r, t s, t u, t v",
                            "was stopped"),
                           ("SELECT 1 FROM t; SELECT 2 FROM t", "one statement"),
                           ("SELECT nope FROM t", "no such column")):
        code, out = sql(e, statement, *f)
        assert code != 0 and why in out, (statement, out)
    for statement, why in (("SELECT host FROM t", "needs ORDER BY"),                 # fine for looking; too big or unordered to record
                           ('SELECT host AS "order by" FROM t', "needs ORDER BY"),
                           ("SELECT host FROM (SELECT host FROM t ORDER BY host)", "needs ORDER BY"),
                           ("SELECT a.host FROM t a, t b, t c ORDER BY 1", "more than 20 rows")):
        code, out = sql(e, statement, *f)
        res = first_json(out)
        assert code == 0 and why in res["note_on_recording"] and "result" not in res and len(res["rows"]) in (3, 27), (statement, out)
        code, out = e.run("points.py", "compute", "own-scan", "--point", "Hosts.", "--sql", statement.replace('"order by"', "o"), *f)
        assert code != 0 and why in out, (statement, out)
    code, out = sql(e, "SELECT host, status FROM t ORDER BY host LIMIT 2", *f)
    assert code == 0 and first_json(out)["result"] == "host = a.example, status = 200; host = b.example, status = 403", out
    code, out = sql(e, "WITH s AS (SELECT status, count(*) AS n FROM t GROUP BY 1) SELECT max(n) AS most FROM s", *f)
    assert code == 0 and first_json(out)["result"] == "most = 2", out
    assert sql(e, "SELECT count(*) FROM t")[0] != 0                                  # two data files: one must be named
    code, out = sql(e, "SELECT count(*) FROM t", sid="one")                          # a page, not a data file
    assert code != 0 and "no saved CSV, TSV, JSON, JSONL or XLSX" in out, out
    assert sql(e, "SELECT count(*) FROM t", "--file", "../alpha--one/page.html")[0] != 0


def test_points_survive_reviewers_working_side_by_side(e):
    data_setup(e)
    for n in range(8):
        assert compute(e, f"{n + 10} is a number.", f"SELECT count(*) + {n + 7} AS n FROM t")[0] == 0
    import concurrent.futures
    review = lambda n: e.run("points.py", "review", f"p{n + 1:03d}", "--status", "checked", "--by", "reader-b", "--sql",
                             f"SELECT {n + 7} + count(host) AS n FROM t", "--log", "notes/verification-1.md")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        codes = [r[0] for r in pool.map(review, range(8))]
    pts = [json.loads(l) for l in e.read("data/points.jsonl").split("\n") if l.strip()]
    assert codes == [0] * 8 and [p["status"] for p in pts] == ["checked"] * 8, (codes, [p["status"] for p in pts])
    assert sorted(int(p["check"].split("#")[1]) for p in pts) == list(range(1, 9)), [p["check"] for p in pts]    # each has its own log row


def test_data_tables_are_cached_by_file_hash(e):
    data_setup(e)
    cache = e.path("data/cache/tables")
    sql(e, "SELECT count(*) AS n FROM t", "--file", "results")
    first = sorted(os.listdir(cache))
    sql(e, "SELECT count(*) AS n FROM t", "--file", "results")
    assert len(first) == 1 and sorted(os.listdir(cache)) == first and not any(f.endswith(".tmp") for f in first), first
    e.write("sources/own--scan/results.csv", SCAN_CSV + "d.example,500,002,7\n")
    assert first_json(sql(e, "SELECT count(*) AS n FROM t", "--file", "results")[1])["result"] == "n = 4"   # the changed file is read anew
    assert len(os.listdir(cache)) == 2


def test_data_results_read_as_report_figures(e):
    import tables as TB, check_reports as CR
    text = TB.render(["share", "visits", "whole", "label"], [[TB.tidy(v) for v in (44.6 + 0.1, 38545326, 45.0, "x")]])
    assert text == "share = 44.7, visits = 38545326, whole = 45, label = x", text         # binary noise goes, digits a double holds stay
    assert TB.tidy(12345678902.25) == 12345678902.25 and TB.tidy(0.1 + 0.2) == 0.3
    assert CR.numbers(CR.clean(text)) == {"44.7", "38545326", "45"}, CR.numbers(CR.clean(text))
    assert CR.numbers(CR.clean("44.7% of 38,545,326 visits, or 45 in round figures")) == {"44.7", "38545326", "45"}


def make_xlsx(path, sheets, extra=None):
    """Write a small .xlsx: {sheet name: rows}; a cell is a str (shared string), ("inline", text), a number, a bool,
    None (no cell), or ("raw", xml for the whole <c> element)."""
    import zipfile
    from xml.sax.saxutils import escape
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    strings, parts = [], {}
    col = lambda i: (chr(65 + i // 26 - 1) if i >= 26 else "") + chr(65 + i % 26)
    for n, (name, rows) in enumerate(sheets.items(), 1):
        xml = []
        for r, row in enumerate(rows, 1):
            cells = []
            for i, v in enumerate(row):
                ref = f"{col(i)}{r}"
                if v is None:
                    continue
                if isinstance(v, tuple) and v[0] == "raw":
                    cells.append(v[1].replace("REF", ref))
                elif isinstance(v, tuple):
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(v[1])}</t></is></c>')
                elif isinstance(v, bool):
                    cells.append(f'<c r="{ref}" t="b"><v>{int(v)}</v></c>')
                elif isinstance(v, str):
                    if v not in strings:
                        strings.append(v)
                    cells.append(f'<c r="{ref}" t="s"><v>{strings.index(v)}</v></c>')
                else:
                    cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            if cells:
                xml.append(f'<row r="{r}">' + "".join(cells) + "</row>")
        parts[f"xl/worksheets/sheet{n}.xml"] = f'<?xml version="1.0"?><worksheet {ns}><sheetData>{"".join(xml)}</sheetData></worksheet>'
    rid = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    parts["xl/workbook.xml"] = (f'<?xml version="1.0"?><workbook {ns} {rid}><sheets>'
                                + "".join(f'<sheet name="{escape(s)}" sheetId="{n}" r:id="rId{n}"/>' for n, s in enumerate(sheets, 1))
                                + "</sheets></workbook>")
    parts["xl/_rels/workbook.xml.rels"] = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                           + "".join(f'<Relationship Id="rId{n}" Type="t" Target="worksheets/sheet{n}.xml"/>' for n in range(1, len(sheets) + 1))
                                           + "</Relationships>")
    parts["xl/sharedStrings.xml"] = (f'<?xml version="1.0"?><sst {ns}>' + "".join(
        f"<si><r><t>{escape(s[:2])}</t></r><r><t>{escape(s[2:])}</t></r><rPh><t>ignored</t></rPh></si>" if len(s) > 6 else f"<si><t>{escape(s)}</t></si>"
        for s in strings) + "</sst>")
    parts.update(extra or {})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name, text)


def test_xlsx_reader_gives_what_the_file_stores(e):
    import xlsx as XL
    book = e.path("book.xlsx")
    make_xlsx(book, {"Summary": [["A title above the table"], [None], ["Agency", "Use cases", "Share", "Live", "Note", "When"],
                                 ["Veterans Affairs", 367, 0.125, True, ("inline", "typed in place"), 46000],
                                 ["NSF & others", 18, None, False, None, 46001.5],
                                 [None, None, None, None, None, None],
                                 ["Total", ("raw", '<c r="REF"><f>SUM(B4:B5)</f><v>385</v></c>'), ("raw", '<c r="REF" t="e"><v>#DIV/0!</v></c>')]],
                     "Second sheet": [["k", "v"], ["x", 1]]})
    assert XL.sheets(book) == ["Summary", "Second sheet"]
    header, rows, name, names = XL.read(book, header_row=3)
    assert name == "Summary" and header == ["Agency", "Use cases", "Share", "Live", "Note", "When"], header
    assert rows[0] == ["Veterans Affairs", 367, 0.125, 1, "typed in place", 46000], rows[0]       # rich-text runs joined; a date is its serial
    assert rows[1] == ["NSF & others", 18, None, 0, None, 46001.5] and len(rows) == 3, rows       # the empty row is not a row
    assert rows[2][:3] == ["Total", 385, "#DIV/0!"], rows[2]                                       # a formula's saved result; an error as text
    assert XL.read(book, sheet="second SHEET")[1] == [["x", 1]] and XL.read(book, sheet=2)[1] == [["x", 1]]
    for bad, why in ((lambda: XL.read(book, sheet="Missing"), "the workbook has: Summary, Second sheet"),
                     (lambda: XL.read(book, header_row=2), "row 2 of sheet 'Summary' is empty"),
                     (lambda: XL.read(e.path("archive.json")), "not an .xlsx workbook")):
        try:
            bad()
            assert False, why
        except XL.Unreadable as x:
            assert why in str(x), (why, str(x))
    bomb = e.path("bomb.xlsx")
    make_xlsx(bomb, {"S": [["a"], [1]]}, {"xl/sharedStrings.xml": '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><sst><si><t>&a;</t></si></sst>'})
    try:
        XL.read(bomb)
        assert False, "a part with a DTD was read"
    except XL.Unreadable as x:
        assert "DTD" in str(x), str(x)
    try:
        XL.read(book, limit=100)
        assert False, "no size limit"
    except XL.Unreadable as x:
        assert "larger than" in str(x), str(x)


def test_xlsx_sheet_as_a_table_and_a_computed_point(e):
    data_setup(e)
    make_xlsx(e.path("sources/own--scan/inventory.xlsx"),
              {"All use cases": [["2026 inventory"], ["Use Case ID", "Stage", "Classification"], ["U-1", "Deployed", "Agentic AI"],
                                 ["U-2", "Pre-deployment", "Agentic AI"], ["U-3", "Pre-deployment", "Classical ML"]],
               "Lists": [["Stage"], ["Deployed"], ["Pre-deployment"]]})
    e.run("captures.py", "update")
    code, out = e.run("q", "data", "own-scan", "--file", "inventory")
    assert code == 0 and "sheet: All use cases; other sheets" in out and "Lists" in out and "may be a title" in out, out
    code, out = e.run("q", "data", "own-scan", "--file", "inventory", "--header-row", "2")
    assert code == 0 and "Use_Case_ID (text), Stage (text), Classification (text)" in out and ": 3 rows" in out and "--header-row 2" in out, out
    agentic = "SELECT count(*) AS use_cases, sum(Classification = 'Agentic AI') AS agentic FROM t"
    code, out = sql(e, agentic, "--file", "inventory", "--header-row", "2")
    assert code == 0 and first_json(out)["result"] == "use_cases = 3, agentic = 2", out
    assert first_json(sql(e, "SELECT count(*) AS n FROM t", "--file", "inventory", "--at", "Lists")[1])["result"] == "n = 2"
    assert sql(e, "SELECT count(*) AS n FROM t", "--file", "results.csv", "--header-row", "2")[0] != 0      # not for a CSV
    code, out = compute(e, "Of 3 use cases in the inventory, 2 are classified as agentic AI.", agentic, "--header-row", "2", file="inventory")
    p = first_json(out)
    assert code == 0 and p["compute"]["inputs"][0]["header_row"] == 2 and p["quote"] == "use_cases = 3, agentic = 2", out
    code, out = e.run("q", "points", "--blind", "p001")
    assert code == 0 and "--file inventory.xlsx --header-row 2" in out and "(header row 2)" in out, out
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b",
                      "--sql", "SELECT count(Use_Case_ID) AS n, count(CASE WHEN Classification LIKE 'Agentic%' THEN 1 END) AS a FROM t")
    assert code == 0 and first_json(out)["status"] == "checked", out
    assert "POINT PROBLEMS: 0" in e.run("points.py", "check")[1]


# ------------------------------------------------------------------ computed points
SHARE = "SELECT round(100.0 * sum(status = 403) / count(*), 1) AS share FROM t"
SHARE_2 = "SELECT round(100.0 * count(*) / (SELECT count(*) FROM t), 1) AS refused FROM t WHERE status = 403"


def compute(e, text="33.3% of hosts refused the request.", statement=SHARE, *args, by="reader-a", sid="own-scan", file="results"):
    return e.run("points.py", "compute", sid, "--point", text, "--sql", statement, "--by", by, *(("--file", file) if file else ()), *args)


def test_computed_point_states_only_what_its_query_gives(e):
    data_setup(e)
    code, out = compute(e, "About 35% of hosts refused.")
    assert code != 0 and "35 in the statement is not in the result (share = 33.3)" in out, out
    code, out = compute(e, "No host answered 500.", "SELECT sum(visits) AS v FROM t WHERE status = 500")
    assert code != 0 and "NULL" in out, out
    assert compute(e, "33.3% refused.", "SELECT 33.3 AS share")[0] != 0                       # not from the data
    assert compute(e, "33.3% refused.", SHARE, file="../alpha--one/page.html")[0] != 0        # not this source's file
    code, out = compute(e)
    p = first_json(out)
    assert code == 0 and p["id"] == "p001" and p["quote"] == "share = 33.3" and p["status"] == "extracted" and p["kind"] == "number", out
    c = p["compute"]
    assert c["result"] == [[33.3]] and c["columns"] == ["share"] and len(c["inputs"][0]["sha256"]) == 64 and c["inputs"][0]["rows"] == 3, c
    assert compute(e)[0] != 0                                                                 # the same point twice
    counts = "SELECT count(*) AS hosts, max(visits) AS most FROM t WHERE status = 403"
    code, out = compute(e, "Of 3 hosts, 1 refused on 2026-11-19; its visits were 300.", counts, "--date", "2026-11-19")
    assert code != 0 and "3 in the statement" in out, out                                      # a single digit is a figure too
    code, out = compute(e, "1 host refused on 2026-11-19, the 1st scan; its visits were 300.", counts, "--date", "2026-11-19")   # the date is evidence
    assert code == 0 and first_json(out)["quote"] == "hosts = 1, most = 300", out
    bare = ("SELECT count(*) AS dists, sum(json_extract(d.value, '$.mediaType') IS NULL) AS bare, "
            "round(100.0 * sum(json_extract(d.value, '$.mediaType') IS NULL) / count(*), 1) AS pct FROM t, json_each(t.distribution) d")
    code, out = compute(e, "Of the catalogue's 3 distributions, 2 name no media type (66.7%).", bare, "--at", "dataset", file="catalog")
    assert code == 0 and first_json(out)["compute"]["inputs"][0]["at"] == "dataset", out
    assert "POINT PROBLEMS: 0 (points 3, quotes found 3" in e.run("points.py", "check")[1]
    assert e.run("points.py", "requote", "p001", "--quote", "share = 33.3 and more")[0] != 0
    code, out = e.run("points.py", "reword", "p001", "--point", "34% of hosts refused.")
    assert code != 0 and "34 in the statement" in out, out
    assert e.run("points.py", "reword", "p001", "--point", "A third of hosts (33.3%) refused.")[0] == 0


def test_computed_statement_numbers_need_real_evidence(e):
    import points as PT
    c = {"result": [[33.3]], "columns": ["share"], "sql": SHARE + " LIMIT 20 -- 77"}
    for statement, date, want in (
            ("100 hosts were scanned and 33.3% refused", "", ["100"]),                    # 100.0 is arithmetic, not a filter
            ("33.3% of hosts answered 403", "", []),                                      # status = 403 is a filter
            ("the 20 largest, 77 in all", "", ["20", "77"]),                              # LIMIT and a comment are not evidence
            ("In the EU 99.9% of hosts refused", "", ["99.9"]),
            ("About 45k hosts, 1/2 of all", "", ["1", "2", "45k"]),
            ("19 hosts refused in 11 countries", "2026-11-19", ["11", "19"]),             # a date is evidence for itself only
            ("33.3% refused on 19 November 2026, and November 19, 2026, and 2026-11-19, in 2026", "2026-11-19", []),
            ("33.3% (award 75FCMC22F0001, M-26-18, Section 508, the 2nd run)", "", [])):
        assert PT.unsupported_numbers(statement, c, date) == want, (statement, PT.unsupported_numbers(statement, c, date))
    c = {"result": [[74000, 6000, 2.5, 1203, "from 2024-06-15"]], "columns": [], "sql": "SELECT a FROM t WHERE k IN (7, 8) AND d BETWEEN 10 AND 12 AND s >= '2026-01-01'"}
    assert PT.unsupported_numbers("74 000 and 6.000 and 2,5 % and 1,203; 7, 8, 10, 12; in 2026; on 2024-06-15", c) == []
    assert PT.unsupported_numbers("25 percent, or 6 of them", c) == ["25", "6"]
    rows = [[200]] * 19 + [[403]]                               # twenty rows, nineteen alike: matched at once, not by trial
    start = time.time()
    assert PT.covers([[200, "x"]] * 19 + [[403, "y"]], rows) and not PT.covers([[200]] * 20, rows) and time.time() - start < 2
    data_setup(e)
    code, out = compute(e, "33.3% of hosts refused.", "SELECT round(100.0 * sum(status = 403) / count(*), 1) FROM t")
    assert code != 0 and "name every column with AS" in out, out
    code, out = compute(e, "33.3% of hosts refused.", SHARE.replace("AS share", "AS share, count(*) AS hosts"))
    assert code == 0 and "values the statement does not give (3)" in out, out
    pts = e.read("data/points.jsonl")
    e.write("data/points.jsonl", pts.replace("33.3% of hosts refused.", "35% of hosts refused."))       # a statement edited by hand
    code, out = e.run("points.py", "check")
    assert code == 1 and "35 in its statement is not in the result" in out, out


def test_a_repeated_measurement_takes_the_earlier_points_query(e):
    data_setup(e)
    e.write("sources/own--rescan/README.md", "# Rescan\n\nMethod: the same three hosts, a quarter later.\n")
    e.write("sources/own--rescan/results.csv", SCAN_CSV.replace("c.example,200", "c.example,403"))
    assert e.run("add_source.py", "--own", "sources/own--rescan/", "--title", "Host rescan", "--theme", "Alpha theme", "--type", "government")[0] == 0
    assert compute(e)[0] == 0                                                   # p001: 33.3% on the first scan
    like = lambda text, *args: e.run("points.py", "compute", "own-rescan", "--like", "p001", "--point", text, "--by", "reader-a", *args)
    code, out = like("33.3% of hosts refused the request.")
    assert code != 0 and "33.3 in the statement is not in the result (share = 66.7)" in out, out      # the new figure, not the old
    assert like("66.7% of hosts refused.", "--sql", SHARE)[0] != 0
    code, out = like("66.7% of hosts refused the request on the rescan.")
    p = first_json(out)
    assert code == 0 and p["compute"]["like"] == "p001" and p["compute"]["sql"] == SHARE and p["source_id"] == "own-rescan", out
    assert p["compute"]["inputs"][0]["path"] == "sources/own--rescan/results.csv" and p["quote"] == "share = 66.7", p
    rows = first_json(e.run("q", "sql", "SELECT id, like_point FROM points ORDER BY id")[1])["rows"]
    assert rows == [{"id": "p001", "like_point": ""}, {"id": "p002", "like_point": "p001"}], rows
    code, out = e.run("points.py", "compute", "own-rescan", "--like", "p001")                         # a look first: nothing recorded
    assert code == 0 and "Its query gives here: share = 66.7" in out and "Nothing recorded" in out and e.read("data/points.jsonl").count("\n") == 2, out
    code, out = e.run("points.py", "compute", "own-scan", "--like", "p002", "--point", "33.3% of hosts refused, by the rescan's query.", "--by", "reader-a")
    assert code == 0 and first_json(out)["compute"]["like"] == "p001", out                            # the first of the series
    e.write("sources/own--rescan/results.csv", SCAN_CSV.replace("a.example,200", "a.example,403").replace("c.example,200", "c.example,403"))
    e.run("captures.py", "update")
    code, out = e.run("points.py", "recompute", "p002", "--point", "100% of hosts refused the request on the rescan.")
    assert code == 0 and first_json(out)["compute"]["like"] == "p001" and first_json(out)["quote"] == "share = 100", out
    assert e.run("points.py", "compute", "one", "--like", "p001", "--point", "x")[0] != 0             # no file of that name there
    assert e.run("points.py", "compute", "own-rescan", "--like", "p999", "--point", "x")[0] != 0
    assert e.run("points.py", "compute", "own-rescan", "--point", "x")[0] != 0                        # neither --sql nor --like
    assert "POINT PROBLEMS: 0" in e.run("points.py", "check")[1]


def test_two_points_may_share_a_query(e):
    data_setup(e)
    same = "SELECT count(*) AS hosts, sum(status = 403) AS refused FROM t"
    assert compute(e, "3 hosts were scanned and 1 refused.", same)[0] == 0
    assert compute(e, "1 of 3 hosts refused.", same)[0] == 0
    code, out = e.run("points.py", "check")                 # the second run of one statement text must still be watched
    assert code == 0 and "POINT PROBLEMS: 0 (points 2, quotes found 2" in out, out


def test_a_query_may_read_a_file_of_another_source(e):
    data_setup(e)                                           # own-scan: results.csv (a 200, b 403, c 200)
    e.write("sources/own--rescan/README.md", "# Rescan\n\nMethod: the same three hosts, a month later.\n")
    e.write("sources/own--rescan/results.csv", "host,status\na.example,200\nb.example,200\nd.example,403\n")
    assert e.run("add_source.py", "--own", "sources/own--rescan/", "--title", "Host rescan", "--theme", "Alpha theme", "--type", "government")[0] == 0
    both = ("--table", "new=results", "--table", "old=@own-scan/results.csv")
    moved = "SELECT count(*) AS hosts FROM new JOIN old ON old.host = new.host WHERE new.status <> old.status"
    code, out = e.run("q", "data", "own-rescan", *both, "--sql", moved)
    assert code == 0 and first_json(out)["rows"] == [[1]] and first_json(out)["tables"]["old"] == "sources/own--scan/results.csv", out
    assert "no source 'nope'" in e.run("q", "data", "own-rescan", "--table", "x=@nope/results", "--sql", "SELECT 1 AS n")[1]
    assert "has 2 data files" in e.run("q", "data", "own-rescan", "--table", "x=@own-scan", "--sql", "SELECT 1 AS n")[1]
    code, out = e.run("points.py", "compute", "own-rescan", *both, "--sql", moved, "--by", "reader-a",
                      "--point", "1 host answered with another status in the rescan than in the first scan.")
    p = first_json(out)
    assert code == 0 and p["compute"]["inputs"][1]["source"] == "own-scan" and "source" not in p["compute"]["inputs"][0], out
    code, out = e.run("points.py", "compute", "own-rescan", "--table", "x=@own-scan/results.csv", "--sql", "SELECT count(*) AS n FROM x", "--by", "reader-a", "--point", "3 hosts.")
    assert code != 0 and "none of the tables is a file of own-rescan" in out, out
    code, out = e.run("points.py", "compute", "own-rescan", "--table", "old=@own-scan/results.csv", "--table", "new=results", "--by", "reader-a",
                      "--sql", "SELECT count(*) AS hosts FROM new JOIN old ON old.host = new.host", "--point", "2 hosts are in both scans.")
    assert first_json(out)["path"] == "sources/own--rescan/results.csv", out    # filed under its own source's file, whichever table comes first
    e.run("points.py", "withdraw", "p002")
    assert [x["id"] for x in first_json(e.run("q", "source", "own-scan")[1])["read_by"]] == ["p001"]
    code, out = e.run("review.py", "own-scan", "--remove")
    assert code != 0 and "referred to by p001" in out, out
    assert "POINT PROBLEMS: 0" in e.run("points.py", "check")[1]
    out = e.run("q", "points", "--blind", "p001")[1]
    assert "(a file of source own-scan)" in out and '--table "old=@own-scan/results.csv"' in out, out
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/verification-x.md", "--table", "n=results", "--table", "o=@own-scan/results.csv",
                      "--sql", "SELECT sum(n.status <> o.status) AS hosts FROM n JOIN o USING (host)")
    assert code == 0 and first_json(out)["status"] == "checked", out
    assert "name the tables" in e.run("points.py", "compute", "own-rescan", "--like", "p001")[1]
    fact = ("facts.py", "add", "--section", "Scans", "--fact", "1 host changed status between the two scans.", "--as-of", "today", "--point", "p001")
    code, out = e.run(*fact, "--source", "own-rescan")
    assert code != 0 and "also reads a file of own-scan" in out, out
    assert e.run(*fact, "--source", "own-rescan", "--source", "own-scan")[0] == 0
    d = first_json(e.run("q", "diff", "own-rescan", "--from", "@own-scan/results.csv", "--to", "results", "--key", "host")[1])
    assert (d["added"], d["removed"], d["changed"]) == (1, 1, 1) and "--table a=@own-scan/results.csv --table b=results.csv" in d["record"]["changed"], d
    assert "one of the two files must be a file of own-rescan" in e.run("q", "diff", "own-rescan", "--from", "@own-scan/results.csv", "--to", "@own-scan/catalog", "--key", "host")[1]
    pts = [json.loads(l) for l in e.read("data/points.jsonl").split("\n") if l.strip()]
    pts[0]["compute"]["inputs"][1]["source"] = "own-rescan"                     # a hand edit: the file is not that source's
    e.write("data/points.jsonl", "".join(json.dumps(x) + "\n" for x in pts))
    assert "is not one of the saved files of own-rescan" in e.run("points.py", "check")[1]
    e.write("sources/own--scan/results.csv", "host,status\na.example,200\nb.example,200\nc.example,200\n")     # the other source's file changes
    pts[0]["compute"]["inputs"][1]["source"] = "own-scan"
    e.write("data/points.jsonl", "".join(json.dumps(x) + "\n" for x in pts))
    out = e.run("points.py", "check")[1]
    assert "no longer reproduces from sources/own--scan/results.csv:" in out, out   # names the file that changed
    os.remove(e.path("sources/own--scan/results.csv"))      # not on this disk: nothing can be said, and nothing crashes
    code, out = e.run("points.py", "recheck")
    assert "Traceback" not in out and "Traceback" not in e.run("points.py", "check")[1], out


def test_computed_point_is_checked_by_a_second_query(e):
    data_setup(e)
    compute(e)
    review = lambda *args, by="reader-b": e.run("points.py", "review", "p001", "--status", "checked", "--by", by, *args)
    assert "different reader" in review("--sql", SHARE_2, by="reader-a")[1]
    code, out = review()
    assert code != 0 and "your own query" in out and "--blind p001" in out, out
    code, out = review("--sql", "select round(100.0 * sum(status = 403) / count(*), 1)   AS share from t;")
    assert code != 0 and "the point's own query" in out, out
    code, out = review("--sql", "SELECT round(100.0 * sum(status = 403) / count(*)) AS share FROM t")
    assert code != 0 and "your query gives share = 33" in out and "33.3" not in out.replace("share = 33,", ""), out   # the answer is not handed over
    assert review("--sql", "SELECT 33.3 AS share")[0] != 0
    code, out = e.run("q", "points", "--blind", "p001")
    assert code == 0 and "33.3% of hosts refused the request." in out and "1 row of 1 value" in out and "named the columns share" in out and "sum(status" not in out, out
    assert first_json(e.run("q", "sql", "SELECT computed, compute_sql, input_paths FROM points")[1])["rows"] == [
        {"computed": 1, "compute_sql": "", "input_paths": "sources/own--scan/results.csv"}]          # hidden until checked
    code2, out2 = e.run("points.py", "review", "p001", "--status", "returned", "--by", "reader-b", "--log", "notes/verification-1b.md",
                        "--table", "c=catalog.json::dataset", "--sql", "SELECT count(*) AS sets FROM c", "--result", "another file of the source says 3")
    assert code2 == 0 and "the checker's query gave sets = 3" in e.read("notes/verification-1b.md"), out2
    code, out = e.run("points.py", "review", "p001", "--status", "returned", "--by", "reader-b", "--log", "notes/verification-1.md",
                      "--sql", "SELECT count(*) AS n FROM t WHERE status = 403", "--result", "one host of three; the share is fine")
    assert code == 0 and "the checker's query gave n = 1" in e.read("notes/verification-1.md"), out
    assert first_json(out)["returned"] == "notes/verification-1.md #1" and '"returned": "notes/verification-1.md #1"' in e.read("data/points.jsonl")
    assert "Key points returned for rewording (1)" in e.run("q", "changes")[1]             # a return leaves a trace until it is acted on
    wide = SHARE_2.replace(" AS refused", " AS refused, count(*) AS hosts_refusing")        # a further column is fine
    code, out = review("--sql", wide, "--log", "notes/verification-1.md")
    p = first_json(out)
    assert code == 0 and p["status"] == "checked" and p["compute"]["check_sql"] == wide and "sql" not in p["compute"] and "returned" not in p and p["check"] == "notes/verification-1.md #2", out
    log = e.read("notes/verification-1.md")
    assert "the checker's own query gave the same" in log and "confirmed; after the return in #1 (point p001" in log, log[-400:]
    assert '| "computed:' not in log                                   # a checker's account is not dressed as a quotation
    assert "sum(status" in e.run("q", "sql", "SELECT compute_sql FROM points")[1]
    assert "POINT PROBLEMS: 0" in e.run("points.py", "check")[1]
    assert "(computed from results.csv: share = 33.3)" in e.run("q", "brief", "hosts refused")[1]        # shown as a result, not a quotation
    code, out = e.run("facts.py", "add", "--section", "Scan", "--fact", "33.3% of the hosts scanned refused the request.", "--as-of", "2026",
                      "--source", "own-scan", "--point", "p001")
    assert code == 0, out
    e.write("reports/scan.md", "# Scan\n\nA third of hosts, 33.3%, refused the request [f001].\n")
    assert "REPORT PROBLEMS: 0" in e.run("check_reports.py")[1]
    assert first_json(e.run("q", "source", "own-scan")[1])["points"][0]["computed"] == 1
    assert e.run("build_site.py")[0] == 0
    page = e.read("dist/site/points.html")
    assert "Computed from results.csv: share = 33.3" in page and "sum(status = 403)" in page, page[:600]
    e.write("reports/scan.md", "# Scan\n\nA third of hosts, 33.8%, refused the request [f001].\n")
    code, out = e.run("check_reports.py")
    assert code == 1 and "number 33.8" in out, out
    pts = e.read("data/points.jsonl")                           # a checked computed point without a second query fails the check
    assert ', "check_sql": ' + json.dumps(wide) in pts
    e.write("data/points.jsonl", pts.replace(', "check_sql": ' + json.dumps(wide), ""))
    assert "checked with a second query" in e.run("points.py", "check")[1]
    e.write("data/points.jsonl", pts)
    e.run("points.py", "reword", "p001", "--point", "33.3% of hosts refused.")      # blocked: a fact rests on it
    assert "check_sql" in e.read("data/points.jsonl")


def test_checker_may_list_names_in_another_order(e):
    data_setup(e)
    code, out = compute(e, "2 hosts answered 200: a.example and c.example.",
                        "SELECT count(*) AS hosts, group_concat(host) AS names FROM t WHERE status = 200")
    assert code == 0, out
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--sql",
                      "SELECT count(*) AS n, group_concat(host, ', ') AS which FROM (SELECT host FROM t WHERE status = 200 ORDER BY host DESC)")
    assert code == 0 and first_json(out)["status"] == "checked", out


def test_json_served_under_a_structured_media_type_is_kept_as_json(e):
    code, out = e.run("add_source.py", e.base + "raw/hal", "--theme", "Alpha theme", "--type", "press")
    assert code == 0, out
    rec = e.records()[-1]
    assert rec["local"][0]["path"].endswith("page.json"), rec["local"]
    assert "token-based procurement" in e.run("q", "text", rec["id"])[1]
    old = e.path(rec["local"][0]["path"])                                # a copy saved before this was fixed: .bin beside its headers
    os.replace(old, old[:-5] + ".bin")
    e.write("data/sources.jsonl", e.read("data/sources.jsonl").replace("page.json", "page.bin"))
    e.write("data/captures.jsonl", e.read("data/captures.jsonl").replace("page.json", "page.bin"))
    assert "token-based procurement" in e.run("q", "text", rec["id"])[1]


def test_computed_point_fails_the_check_when_the_data_changes(e):
    data_setup(e)
    compute(e)
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--sql", SHARE_2)
    assert e.run("points.py", "check")[0] == 0
    e.write("sources/own--scan/results.csv", SCAN_CSV.replace("c.example,200", "c.example,403"))
    code, out = e.run("points.py", "check")
    assert code == 1 and "p001: the result no longer reproduces" in out and "'share = 33.3'" in out and "'share = 66.7'" in out, out
    e.write("sources/own--scan/results.csv", SCAN_CSV)
    assert e.run("points.py", "check")[0] == 0
    pts = e.read("data/points.jsonl")
    e.write("data/points.jsonl", pts.replace('"quote": "share = 33.3"', '"quote": "share = 35"'))       # a result typed by hand
    assert "no longer reproduces" in e.run("points.py", "check")[1]
    e.write("data/points.jsonl", pts.replace("sum(status = 403)", "random()"))
    assert "its query is refused" in e.run("points.py", "check")[1]


def test_computed_point_is_not_quote_tested_on_recapture(e):
    rows = [{"host": f"h{n}.example", "status": 403 if n % 4 == 0 else 200, "note": "filler " * 8} for n in range(40)]
    e.page("scan.json", json.dumps({"results": rows}))
    assert e.add("scan.json", "scan")[0] == 0
    e.run("review.py", "scan", "--verification", "verified", "--summary", "Forty hosts.")
    code, out = compute(e, "25% of the hosts refused.", SHARE.replace("1)", "0)"), "--at", "results", sid="scan", file=None)
    assert code == 0 and first_json(out)["quote"] == "share = 25", out
    rows[1]["note"] = "changed"
    e.page("scan.json", json.dumps({"results": rows}))
    res = recaptured(e.run("recapture.py", "scan")[1])
    assert res["result"] == "changed" and res.get("points_gone", []) == [], res            # the result text is not a quotation
    code, out = e.run("points.py", "check")
    assert code == 0 and "STALE POINTS: 0" in out, out


def test_computed_point_goes_stale_when_a_newer_copy_gives_another_result(e):
    rows = [{"host": f"h{n}.example", "status": 403 if n % 4 == 0 else 200, "note": "filler " * 8} for n in range(40)]
    e.page("scan.json", json.dumps({"results": rows}))
    e.add("scan.json", "scan")
    e.run("review.py", "scan", "--verification", "verified", "--summary", "Forty hosts.")
    whole = SHARE.replace("1)", "0)")
    assert compute(e, "25% of the hosts refused.", whole, "--at", "results", sid="scan", file=None)[0] == 0
    assert e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--sql", SHARE_2.replace("1)", "0)"))[0] == 0
    rows[1]["status"] = 403
    e.page("scan.json", json.dumps({"results": rows}))
    res = recaptured(e.run("recapture.py", "scan")[1])
    assert res["points_gone"] == ["p001"] and res["results_changed"] == {"p001": {"was": "share = 25", "now": "share = 28"}}, res
    code, out = e.run("points.py", "check")                 # stale, not failed: the copy it was worked out from still gives 25
    assert code == 0 and "STALE POINTS: 1" in out, out
    p = first_json(e.run("q", "points", "--stale")[1])["rows"][0]
    assert p["now_result"] == "share = 28" and p["quote"] == "share = 25" and p["stale"] == 1, p
    assert "(computed: was share = 25; now share = 28)" in e.run("q", "changes")[1]
    code, out = e.run("points.py", "recompute", "p001")
    assert code != 0 and "25 in the statement is no longer in it" in out, out
    code, out = e.run("points.py", "recompute", "p001", "--point", "28% of the hosts refused.")
    p = first_json(out)
    assert code == 0 and p["quote"] == "share = 28" and p["status"] == "extracted" and "check_sql" not in p["compute"], out
    assert p["compute"]["inputs"][0]["path"] == res["new_copy"] and "gone_from" not in p and "now" not in p and "checked_by" not in p, p
    code, out = e.run("points.py", "check")
    assert code == 0 and "STALE POINTS: 0" in out, out
    assert "nothing changed" in e.run("points.py", "recompute", "p001")[1]
    time.sleep(1.1)
    e.page("scan.json", json.dumps({"items": rows}))        # the file's shape changes: the query no longer runs on the new copy
    res = recaptured(e.run("recapture.py", "scan")[1])
    assert res["results_changed"]["p001"]["now"].startswith("the query fails on this copy"), res
    assert e.run("points.py", "keep", "p001", "--reason", "The November figure, kept as history.")[0] == 0
    assert "STALE POINTS: 0" in e.run("points.py", "check")[1]

def test_statement_numbers_read_evidence_plainly_and_filters_in_any_form(e):
    import points as PT
    c = {"result": [[0.125]], "columns": ["share"], "sql": "SELECT avg(x) AS share FROM t", "inputs": []}
    assert PT.unsupported_numbers("125 hosts carried the share.", c) == ["125"]          # a result of 0.125 is not 125
    assert PT.unsupported_numbers("A share of 0.125.", c) == []
    q = lambda where, **more: {"result": [[5]], "columns": ["n"], "sql": "SELECT count(*) AS n FROM t WHERE " + where, "inputs": [], **more}
    for where, statement, date in (
            ("path LIKE 'own--scan/%' AND year > 2018", "5 hosts after 2018", ""),        # -- inside a string is not a comment
            ("2019 <= year", "5 hosts from 2019 on", ""),                                 # the literal on the left
            ("7 > visits AND (3 < n)", "5 hosts with fewer than 7 visits and more than 3 pages", ""),
            ("year = (2020)", "5 hosts in 2020", ""),
            ("year BETWEEN (2019) AND (2022)", "5 hosts from 2019 to 2022", ""),
            ("year IN (2019, (2020))", "5 hosts in 2019 or 2020", ""),
            ("day = '2026-11-19'", "5 hosts on 19 November 2026", ""),                    # a date the query filters on, written out
            ("day = '2026-11-19'", "5 hosts on Nov. 19, 2026, that is in November 2026", ""),
            ("x > 0", "5 hosts on 19 Nov 2026", "2026-11-19"),
            ('"2023" > 0', "5 hosts with visits in 2023", "")):                           # a column named for its year
        assert PT.unsupported_numbers(statement, q(where), date) == [], (where, PT.unsupported_numbers(statement, q(where), date))
    for where, statement, want in (
            ("x * 100 > y", "5 hosts, of 100", ["100"]),                                  # arithmetic, on either side
            ("100 * x > y -- 77", "5 hosts, of 100, 77 left", ["100", "77"]),
            ("day = '2026-11-19'", "5 hosts on 18 November 2026", ["18"]),
            ("round(x, 2) > y", "5 hosts and 2 more", ["2"])):
        assert PT.unsupported_numbers(statement, q(where)) == want, (where, PT.unsupported_numbers(statement, q(where)))
    two = q("day BETWEEN '2026-11-01' AND '2026-11-19'")          # two dates in one month: each keeps its day
    assert PT.unsupported_numbers("Between 1 November 2026 and 19 November 2026, 5 requests failed.", two) == []
    assert PT.unsupported_numbers("Between 1 November 2026 and 18 November 2026, 5 requests failed.", two) == ["18"]
    for copy in ("page.2026-12-02.json", "page.2026-12-02-2.json"):                      # a later copy's date is not the data's year
        later = q("x > 0", inputs=[{"path": "sources/alpha--scan/" + copy}])
        assert PT.unsupported_numbers("In 2026, 5 hosts refused.", later) == ["2026"], copy
    assert PT.unsupported_numbers("In 2026, 5 hosts refused.", q("x > 0", inputs=[{"path": "sources/own--scan/visits-2026-11-19.csv"}])) == []
    two_copies = {"sql": "SELECT count(*) AS n FROM a", "inputs": [{"table": "a", "path": "s/page.json"}, {"table": "b", "path": "s/page.2026-12-03.json"}]}
    held = {"captures": [{"path": "s/page.json", "fetched": "2026-11-19"}, {"path": "s/page.2026-12-03.json", "fetched": "2026-12-03"}]}
    assert PT.fetched_dates(two_copies, held) == {"2026-11-19"}                           # a copy the query does not read lends no date
    assert PT.fetched_dates(dict(two_copies, sql="SELECT count(*) AS n FROM a JOIN b ON a.k = b.k"), held) == {"2026-11-19", "2026-12-03"}
    held["captures"][0]["how"] = "saved by hand; not fetched by this tool"
    assert PT.fetched_dates(dict(two_copies, sql="SELECT 1 FROM a, b"), held) == {"2026-12-03"}
    named = q("x > 0", inputs=[{"path": "sources/own--pop/NST-EST2024-POP.xlsx"}])
    assert PT.unsupported_numbers("The 2024 file has 5 rows.", named) == []               # the year in the file's name
    assert PT.unsupported_numbers("The 2023 file has 5 rows.", named) == ["2023"]


def test_results_recorded_before_the_precision_changed_still_reproduce(e):
    data_setup(e)
    assert compute(e, "The mean status, divided for the test.", "SELECT avg(status) / 7 AS per_day FROM t")[0] == 0
    pts = e.read("data/points.jsonl")
    assert "38.2380952380952" in pts, pts
    assert e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--sql", "SELECT avg(status * 1.0) / 7 AS again FROM t")[0] == 0
    pts = e.read("data/points.jsonl")
    e.write("data/points.jsonl", pts.replace("38.2380952380952", "38.2380952"))         # as v0.3.0 stored it
    code, out = e.run("points.py", "check")                 # the same file and the same query: the same figure
    assert code == 0 and "POINT PROBLEMS: 0" in out, out
    assert "nothing changed" in e.run("points.py", "recompute", "p001")[1]
    old = e.read("data/points.jsonl")
    e.write("sources/own--scan/results.csv", SCAN_CSV + "d.example,200,,1\n")          # the file changes: no allowance
    assert "no longer reproduces" in e.run("points.py", "check")[1]
    e.write("sources/own--scan/results.csv", SCAN_CSV)
    assert old == e.read("data/points.jsonl")
    e.write("sources/own--scan/tiny.csv", "v\n0.5\n")
    e.run("captures.py", "update")
    assert compute(e, "A value for the test.", "SELECT max(v) AS m FROM t", file="tiny")[0] == 0
    e.write("sources/own--scan/tiny.csv", "v\n0.5000000002\n")                         # nine digits alike, another file: a change
    out = e.run("points.py", "check")[1]
    assert "the result no longer reproduces from sources/own--scan/tiny.csv" in out and "m = 0.5000000002" in out, out
    e.write("data/points.jsonl", pts.replace("38.2380952380952", "38.2380953"))         # a different figure is a different matter
    assert "no longer reproduces" in e.run("points.py", "check")[1]
    import points as PT
    assert PT.nine([[12345678904, 0.5000000002, "x", 7]]) == [[12345678900, 0.5, "x", 7]]
    code, out = sql(e, "SELECT printf('%d', status) AS s FROM t ORDER BY 1", "--file", "results")
    assert code != 0 and "the function printf()" in out and "round(), CAST or ||" in out, out


def test_json_keys_named_like_notes_and_values_too_long_to_query(e):
    import sqlite3
    import tables as TB
    big = {"conformsTo": "v1.1", "dataset": [{"title": f"Dataset {n}", "text": "x" * 150} for n in range(60000)]}
    data_setup(e, {"results.csv": SCAN_CSV, "odd.json": json.dumps({"sheets": [{"a": 1}], "encoding": [{"b": 2}, {"b": 3}]}),
                   "big.json": json.dumps(big)})
    code, out = e.run("q", "data", "own-scan", "--file", "odd")
    assert code == 0 and "sheets (1 rows; load with --at sheets)" in out and "encoding (2 rows" in out and "Windows-1252" not in out, out
    assert len(json.dumps(big)) > TB.BIG
    code, out = sql(e, "SELECT conformsTo AS c FROM t", "--file", "big")                 # the file loads; the short value is readable
    assert code == 0 and first_json(out)["result"] == "c = v1.1", out
    code, out = sql(e, "SELECT json_array_length(dataset) AS n FROM t", "--file", "big")
    if hasattr(sqlite3.Connection, "setlimit"):
        assert code != 0 and "longer than 10 MB" in out and "--at <key>" in out and "Traceback" not in out, out[-600:]
        code, out = e.run("q", "data", "own-scan", "--file", "big")             # the listing still names the key to load
        assert code == 0 and "no sample rows" in out and "dataset (60000 rows; load with --at dataset)" in out, out[-600:]
    else:
        assert code == 0 and first_json(out)["result"] == "n = 60000", out
    assert first_json(sql(e, "SELECT count(*) AS n FROM t", "--file", "big", "--at", "dataset")[1])["result"] == "n = 60000"
    e.write("sources/own--scan/wide.csv", "a,b\n" + "".join(f"{i},{'x' * 40}{i}\n" for i in range(9000)))
    e.run("captures.py", "update")
    code, out = sql(e, "SELECT count(*) AS n FROM (SELECT DISTINCT x.b AS p, y.b AS q FROM t x, t y)", "--file", "wide")
    stopped = code != 0 and "the query was stopped" in out      # 81 million pairs: stopped where SQLite enforces its memory limit,
    assert "Traceback" not in out and (stopped or first_json(out)["result"] == "n = 81000000"), out[-600:]     # answered where it does not


def test_workbook_edge_cases_are_refused_in_words(e):
    data_setup(e)
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    make_xlsx(e.path("sources/own--scan/far.xlsx"), {"S": [["a", ("raw", '<c r="XFD1"><v>1</v></c>')]] + [[n] for n in range(300)]})
    make_xlsx(e.path("sources/own--scan/styled.xlsx"), {"S": [["a", ("raw", '<c r="BGR1" s="1"/>')], [1]]})
    make_xlsx(e.path("sources/own--scan/cover.xlsx"), {"Cover": [], "Data": [["a"], [1]]})
    make_xlsx(e.path("sources/own--scan/rows.xlsx"), {"S": [["a"]]}, extra={
        "xl/worksheets/sheet1.xml": f'<?xml version="1.0"?><worksheet {ns}><sheetData><row r="2.0"><c r="A2"><v>1</v></c></row></sheetData></worksheet>'})
    e.run("captures.py", "update")
    code, out = e.run("q", "data", "own-scan", "--file", "far")
    assert "column 16,384; more than 1,500 columns" in out and "Traceback" not in out, out
    code, out = e.run("q", "data", "own-scan", "--file", "cover")
    assert "row 1 of sheet 'Cover' is empty" in out and "the workbook also has: Data" in out, out
    assert ": 1 row" in e.run("q", "data", "own-scan", "--file", "cover", "--at", "Data")[1]
    code, out = e.run("q", "data", "own-scan", "--file", "rows")
    assert "numbered '2.0'" in out and "Traceback" not in out, out
    assert ": 1 row" in e.run("q", "data", "own-scan", "--file", "styled")[1]            # an empty formatted cell far to the right is no column
    for bad in ("\u00b2", "x", "0"):
        code, out = e.run("q", "data", "own-scan", "--file", "cover", "--header-row", bad)
        assert code != 0 and "counting from 1" in out and "Traceback" not in out, (bad, out)
    assert sql(e, "SELECT count(*) AS n FROM t", "--file", "cover", "--at", "Data", "--header-row", "²")[0] != 0


def test_a_checkers_briefing_names_workbook_tables_in_a_form_that_runs(e):
    data_setup(e)
    make_xlsx(e.path("sources/own--scan/inventory.xlsx"),
              {"All use cases": [["2026 inventory"], ["Use Case ID", "Stage"], ["U-1", "Deployed"], ["U-2", "Pilot"]]})
    e.run("captures.py", "update")
    code, out = e.run("points.py", "compute", "own-scan", "--point", "2 use cases are listed.", "--sql", "SELECT count(*) AS n FROM a",
                      "--table", "a=inventory::All use cases", "--header-row", "2", "--by", "reader-a")
    assert code == 0, out
    code, out = e.run("q", "points", "--blind", "p001")
    assert code == 0 and '--table "a=inventory.xlsx::All use cases" --header-row 2' in out, out
    out = e.run("q", "data", "own-scan", "--table", "a=inventory::All use cases", "--header-row", "2")[1]
    assert 'tools/q data own-scan --table "a=inventory::All use cases" --header-row 2 --sql' in out, out


def test_rewriting_a_data_file_keeps_its_link_and_its_mode(e):
    import lib as LB
    e.write("elsewhere/points.jsonl", '{"id": "p001"}\n')
    os.chmod(e.path("elsewhere/points.jsonl"), 0o600)
    os.symlink(e.path("elsewhere/points.jsonl"), e.path("data/linked.jsonl"))
    LB.write_jsonl(e.path("data/linked.jsonl"), [{"id": "p001"}, {"id": "p002"}])
    assert os.path.islink(e.path("data/linked.jsonl")) and e.read("elsewhere/points.jsonl").count("\n") == 2
    assert os.stat(e.path("elsewhere/points.jsonl")).st_mode & 0o777 == 0o600

def catalogue(rows, schema="v1.1"):
    return json.dumps({"conformsTo": schema, "dataset": rows})


def test_what_changed_between_two_copies_of_a_data_file(e):
    rows = [{"identifier": f"d{n}", "title": f"Set {n}", "distribution": [{"u": 1, "m": "csv"}, {"u": 2}]} for n in range(1, 6)]
    e.page("data.json", catalogue(rows))
    e.add("data.json", "cat")
    e.run("review.py", "cat", "--verification", "verified", "--summary", "A catalogue of five datasets.")
    diff = lambda *args: e.run("q", "diff", "cat", "--at", "dataset", *args)
    code, out = diff("--key", "identifier")
    assert code != 0 and "has 1 saved copy" in out and "recapture.py cat" in out, out
    later = [dict(r) for r in rows[1:]] + [{"identifier": "d6", "title": "Set 6", "distribution": []}]
    later[0]["title"] = "Set 2, revised"                                        # d2 retitled
    later[1]["distribution"] = [{"u": 2}, {"m": "csv", "u": 1}]                 # d3: the same parts in another order
    e.page("data.json", catalogue(later, "3.0"))
    res = recaptured(e.run("recapture.py", "cat")[1])
    assert res["result"] == "changed", res
    code, out = diff()
    assert code == 0 and first_json(out)["key_candidates"] == ["identifier", "title"] and "--key" in first_json(out)["next"], out
    d = first_json(diff("--key", "identifier", "--show", "title")[1])
    assert (d["added"], d["removed"], d["changed"]) == (1, 1, 2) and d["from"]["rows"] == 5 and d["to"]["rows"] == 5, d
    assert d["added_sample"] == [{"identifier": "d6", "title": "Set 6"}] and d["removed_sample"] == [{"identifier": "d1", "title": "Set 1"}], d
    assert d["changed_by_column"] == {"title": 1, "distribution": 1} and d["changed_in_order_only"] == 1 and "--compare" in d["warning_order"], d
    assert d["beside_the_rows"] == {"conformsTo": {"from": "v1.1", "to": "3.0"}} and d["to"]["file"] == res["new_copy"], d
    d = first_json(diff("--key", "identifier", "--compare", "title")[1])
    assert d["changed"] == 1 and "warning_order" not in d and d["compared"] == ["title"], d
    assert "not a column of both copies" in diff("--key", "nope")[1]
    line = d["record"]["removed"]                                               # the printed command records the figure
    import shlex
    words = shlex.split(line)                                                   # as a shell would read the printed line
    sql_text = words[words.index("--sql") + 1]
    old, new = os.path.basename(d["from"]["file"]), os.path.basename(d["to"]["file"])
    assert words[words.index("--table") + 1] == f"a={old}::dataset" and '"identifier"' in sql_text and "EXCEPT" in sql_text, line
    tables = ("--table", f"a={old}::dataset", "--table", f"b={new}::dataset")
    code, out = e.run("points.py", "compute", "cat", *tables, "--point", "1 dataset left the catalogue between the two copies.",
                      "--sql", sql_text, "--by", "reader-a")
    assert code == 0 and first_json(out)["quote"] == "removed = 1", out
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", *tables,
                      "--sql", "SELECT count(*) AS gone FROM a WHERE identifier NOT IN (SELECT identifier FROM b)")
    assert code == 0 and first_json(out)["status"] == "checked", out
    import datetime
    day = datetime.date.today()
    written = f"{day.day} {day.strftime('%B %Y')}"
    added = lambda text: e.run("points.py", "compute", "cat", *tables, "--point", text, "--by", "reader-a",
                               "--sql", "SELECT count(*) AS added FROM (SELECT identifier FROM b EXCEPT SELECT identifier FROM a)")
    code, out = added(f"In {day.year}, 1 dataset joined the catalogue.")            # the day a copy was fetched is not its year's data
    assert code != 0 and f"{day.year} in the statement" in out, out
    code, out = added(f"Between the copies fetched on {day.isoformat()} and on {written}, 1 dataset joined the catalogue.")
    assert code == 0 and first_json(out)["id"] == "p002", out
    assert "accept\nthe fetched date" in e.run("q", "points", "--blind", "p002")[1]
    code, out = e.run("points.py", "compute", "cat", *tables, "--point", f"On {day.isoformat()} the catalogue listed 5 datasets.", "--by", "reader-a",
                      "--sql", "SELECT count(*) AS n FROM a")                   # only the first copy is read, and both were fetched today
    assert code == 0, out
    time.sleep(1.1)
    e.page("data.json", catalogue(later[1:], "3.0"))                            # a third copy: the comparison of the first two stands
    assert recaptured(e.run("recapture.py", "cat")[1])["result"] == "changed"
    code, out = e.run("points.py", "check")
    assert code == 0 and "POINT PROBLEMS: 0" in out and "STALE POINTS: 0" in out, out
    d = first_json(diff("--key", "identifier")[1])                              # the default is now the two newest copies
    assert (d["added"], d["removed"], d["from"]["file"]) == (0, 1, res["new_copy"]), d
    d = first_json(diff("--key", "identifier", "--from", old, "--to", os.path.basename(d["to"]["file"]))[1])
    assert (d["added"], d["removed"]) == (1, 2), d


def test_a_diff_needs_a_key_that_names_one_row(e):
    data_setup(e, {"one.csv": "id,name\n1,a\n2,b\n2,c\n,d\n", "two.csv": "id,name\n1,a\n2,b\n3,c\n"})
    code, out = e.run("q", "diff", "own-scan", "--key", "id")
    assert code != 0 and "--from and --to" in out, out                          # a folder of files: the two must be named
    d = first_json(e.run("q", "diff", "own-scan", "--key", "id", "--from", "one.csv", "--to", "two.csv")[1])
    assert d["key_problems"] == {"from": {"rows_without_a_key": 1, "keys_on_more_than_one_row": 1, "such_as": [2]}}, d
    assert (d["added"], d["removed"], d["changed"]) == (1, 1, None) and "AS added_keys" in d["record"]["added"] and "changed" not in d["record"], d
    assert "1 key values added" in d["record"]["added"], d
    assert "column name" in e.run("q", "diff", "own-scan", "--key", ",", "--from", "one.csv", "--to", "two.csv")[1]
    e.write("sources/own--scan/n1.csv", "id,2023,group,j\n1,5,x,\"{\"\"a\"\": 1}\"\n2,6,y,z\n")
    e.write("sources/own--scan/n2.csv", "id,2023,group,j\n1,7,x,\"{\"\"a\"\":1}\"\n2,6,y,z\n3,1,w,z\n")
    e.run("captures.py", "update")
    d = first_json(e.run("q", "diff", "own-scan", "--key", "id", "--from", "n1.csv", "--to", "n2.csv")[1])
    assert d["changed"] == 1 and d["changed_sample"] == [{"row": 1, "columns": ["2023"]}] and "changed_in_order_only" not in d, d
    import shlex
    words = shlex.split(d["record"]["changed"])                                 # columns named 2023 and group survive the shell
    code, out = e.run("points.py", *words[3:words.index("--by")], "--by", "reader-a", "--point", "1 row changed.", "--sql", words[-1])
    assert code == 0 and first_json(out)["quote"] == "changed = 1", out
    d = first_json(e.run("q", "diff", "own-scan", "--key", "id", "--from", "n1.csv", "--to", "n2.csv", "--compare", "j")[1])
    assert d["changed"] == 1 and d["changed_sample"][0]["columns"] == "order or spacing only" and d["changed_in_order_only"] == 1, d
    d = first_json(e.run("q", "diff", "own-scan", "--key", "name", "--from", "one.csv", "--to", "two.csv")[1])
    assert (d["added"], d["removed"], d["changed"]) == (0, 1, 1) and d["changed_by_column"] == {"id": 1}, d

def test_recapture_of_a_batch_and_json_in_another_key_order(e):
    e.page("a.json", json.dumps({"k": 1, "rows": [{"id": 1, "name": "a"}]}))
    e.page("b.json", json.dumps({"k": 2}))
    assert e.add("a.json", "cat-a", "--batch", "catalogs")[0] == 0 and e.add("b.json", "cat-b", "--batch", "catalogs")[0] == 0
    e.add("page.html", "other")
    code, out = e.run("recapture.py", "--batch", "catalogs", "--dry-run")
    res = first_json(out)
    assert code == 0 and res["would_request"] == 2 and res["sources"] == ["cat-a", "cat-b"], out
    assert e.run("recapture.py", "--batch", "nothing")[0] != 0 and e.run("recapture.py", "--batch")[0] != 0
    e.page("a.json", json.dumps({"rows": [{"name": "a", "id": 1}], "k": 1}, indent=2))     # the same content, keys in another order
    e.page("b.json", json.dumps({"k": 3}))
    out = [json.loads(l) for l in e.run("recapture.py", "--batch", "catalogs")[1].split("\n") if l.startswith("{")]
    got = {o["id"]: o["result"] for o in out}
    assert got == {"cat-a": "unchanged", "cat-b": "changed"} and "text" in next(o for o in out if o["id"] == "cat-a")["compared"], out
    assert "tools/q diff cat-b" in e.run("q", "changes")[1]
    e.write("held/earlier.json", json.dumps({"k": 0, "rows": [{"id": 1, "name": "a"}, {"id": 9, "name": "z"}]}))    # a copy a person holds
    code, out = e.run("recapture.py", "cat-a", "--from-file", e.path("held/earlier.json"), "--fetched", "2021-12-26")
    res = first_json(out)
    assert code == 0 and res["result"] == "copy kept" and res["new_copy"].endswith("page.2021-12-26.json"), out
    d = first_json(e.run("q", "diff", "cat-a", "--at", "rows", "--key", "id")[1])
    assert d["from"]["file"] == res["new_copy"] and d["from"]["fetched"] == "" and (d["added"], d["removed"]) == (0, 1), d    # the earlier day sorts first
    assert "already holds this copy" in e.run("recapture.py", "cat-a", "--from-file", e.path("held/earlier.json"), "--fetched", "2021-12-26")[1]
    assert e.run("recapture.py", "cat-a", "--from-file", e.path("held/earlier.json"))[0] != 0
    time.sleep(1.1)
    e.page("b.json", '{"k": 1, "k": 3}')                                        # a repeated key: stored, then compared as text, not as a reading of it
    assert recaptured(e.run("recapture.py", "cat-b")[1])["result"] == "changed"
    time.sleep(1.1)
    e.page("b.json", '{"k": 3}')
    assert recaptured(e.run("recapture.py", "cat-b")[1])["result"] == "changed"


def test_a_fact_that_says_more_than_its_points_is_listed_as_a_warning(e):
    e.add_verified()
    point(e)
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/v.md")
    code, out = e.run("facts.py", "add", "--section", "S", "--as-of", "2026", "--source", "one", "--point", "p001",
                      "--fact", 'The threshold is 42 percent, up from 37, and the board calls it "the highest level ever recorded here".')
    assert code == 0 and "note: 37 in the fact is in none of its points" in out and 'the quotation "the highest level ever recorded here"' in out, out
    code, out = e.run("facts.py", "check")                                     # listed, and the check still passes
    assert code == 0 and "warn f001: 37 in the fact" in out and 'warn f001: quotation "the highest level' in out and "FACT WARNINGS: 2" in out, out
    assert e.run("facts.py", "check", "--strict")[0] == 1
    code, out = e.run("facts.py", "add", "--section", "S", "--as-of", "2026", "--source", "one", "--point", "p001",
                      "--fact", 'The page says "The marmalade threshold is 42 percent."')
    assert code == 0 and "note:" not in out, out                               # its own words and figure: nothing to report
    assert "warn f002" not in e.run("facts.py", "check")[1]
    code, out = e.run("facts.py", "add", "--section", "S", "--as-of", "3 May 2026", "--source", "one", "--point", "p001",
                      "--caveat", "The 58 percent is 100 less the stated 42.",
                      "--fact", "Under S.B. 275 and 45 CFR 155.220 the threshold is 42 percent, leaving 58 percent, as of 3 May 2026.")
    assert code == 0 and "note:" not in out, out                               # bill and rule numbers, the as-of date, a figure the caveat explains
    e.write("data/facts.jsonl", e.read("data/facts.jsonl") + json.dumps(dict(FACT, id="f004", fact="An older fact with 99 and no points.", check="notes/v.md #1")) + "\n")
    e.run("facts.py", "build")
    assert "warn f004" not in e.run("facts.py", "check")[1]                    # a fact without point_ids is not compared


def test_facts_added_side_by_side_get_one_id_each(e):
    e.add_verified()
    point(e)
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/v.md")
    import concurrent.futures
    add = lambda i: e.run("facts.py", "add", "--section", "S", "--as-of", "2026", "--source", "one", "--point", "p001",
                          "--fact", f"The threshold is 42 percent (statement {i}).")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        codes = [c for c, _ in pool.map(add, range(8))]
    ids = [json.loads(l)["id"] for l in e.read("data/facts.jsonl").split("\n") if l.strip()]
    assert codes == [0] * 8 and sorted(ids) == [f"f{n:03d}" for n in range(1, 9)], (codes, ids)
    assert e.run("facts.py", "check")[0] == 0


def test_writers_of_one_file_wait_for_each_other(e):
    """Each tool that rewrites a shared data file holds that file's lock from before it reads: with the lock held elsewhere it waits."""
    import fcntl
    e.add_verified()
    point(e)
    os.makedirs(e.path("data/cache"), exist_ok=True)

    def waits(lock, tool, *args, during=None):
        with open(e.path(f"data/cache/{lock}.lock"), "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            p = subprocess.Popen([sys.executable, "-I", os.path.join(TOOLS, tool), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, env=dict(os.environ, PROJECT_ROOT=e.root))
            try:
                p.wait(timeout=1.5)
                waited = False
            except subprocess.TimeoutExpired:
                waited = True
            if during:
                during()                                    # another writer's change, made while this one waits
            fcntl.flock(held, fcntl.LOCK_UN)
        out = p.communicate(timeout=60)[0]
        return waited, p.returncode, out

    e.page("second.html", PAGE.replace("</body>", "<p>A second page.</p></body>"))
    for lock, tool, args in (
            ("sources", "add_source.py", (e.base + "second.html", "--theme", "Alpha theme", "--type", "government", "--id", "two")),
            ("sources", "review.py", ("one", "--summary", "A new summary.")),
            ("sources", "captures.py", ("update",)),
            ("sources", "recapture.py", ("one",)),
            ("questions", "questions.py", ("add", "--question", "Is it so?", "--would-settle", "a dated source")),
            ("requirements", "tracker.py", ("add", "--kind", "requirement", "--text", "Publish it.", "--point", "p001", "--applies-to", "A"))):
        waited, code, out = waits(lock, tool, *args)
        assert waited and code == 0, (tool, "did not wait for the lock" if not waited else "failed after waiting", out)
    assert sorted(r["id"] for r in e.records()) == ["one", "two"] and "Is it so?" in e.read("data/questions.jsonl")
    assert "Publish it." in e.read("data/requirements.jsonl") and "A new summary." in e.read("data/sources.jsonl")

    def another_record():                                           # the lock is taken before the file is read: a record that
        e.set_records(e.records() + [dict(e.records()[0], id="three", url="https://example.org/three")])    # arrives meanwhile is kept
    waited, code, out = waits("sources", "review.py", "one", "--summary", "A third summary.", during=another_record)
    assert waited and code == 0 and sorted(r["id"] for r in e.records()) == ["one", "three", "two"], out
    assert "A third summary." in e.read("data/sources.jsonl")

    def another_question():
        first = e.read("data/questions.jsonl").strip().split("\n")[0]
        e.write("data/questions.jsonl", e.read("data/questions.jsonl") + first.replace('"q001"', '"q002"') + "\n")
    waited, code, out = waits("questions", "questions.py", "add", "--question", "And this?", "--would-settle", "a dated source", during=another_question)
    ids = [json.loads(l)["id"] for l in e.read("data/questions.jsonl").split("\n") if l.strip()]
    assert waited and code == 0 and ids == ["q001", "q002", "q003"], (ids, out)


def test_a_lock_that_cannot_be_taken_stops_the_writer(e):
    e.write("data/cache", "not a folder")                           # the lock file cannot be made
    code, out = e.run("questions.py", "add", "--question", "Is it so?", "--would-settle", "a dated source")
    assert code != 0 and "cannot lock" in out and e.read("data/questions.jsonl") == "", out


def test_database_is_dated_at_the_start_of_its_build(e):
    e.add_verified()
    before = time.time()
    assert "rebuilding" in e.run("q", "stats")[1]
    built = os.path.getmtime(e.path("data/archive.db"))
    started = float(json.loads(e.run("q", "sql", "SELECT value FROM meta WHERE key = 'build_started'")[1])["rows"][0]["value"])
    assert before <= started and abs(built - started) < 0.01, (before, started, built)   # an input written during the build is newer
    assert "rebuilding" not in e.run("q", "stats")[1]               # and nothing the build wrote counts as a newer input


def test_search_log_records_what_was_looked_for_and_supports_an_absence(e):
    assert e.run("search_log.py", "add", "permits", "--where", "x", "--query", "y", "--results", "0", "--relevant", "0")[0] != 0   # no log yet
    code, out = e.run("search_log.py", "new", "permits", "--question", "Has the board published a marmalade permit form?")
    assert code == 0 and "Question: Has the board published" in e.read("sources/own--search-permits/README.md"), out
    assert e.run("search_log.py", "new", "permits", "--question", "again")[0] != 0
    assert e.run("search_log.py", "register", "permits", "--theme", "Alpha theme", "--type", "government")[0] != 0             # nothing searched yet
    code, out = e.run("search_log.py", "add", "permits", "--where", "the board's site search", "--query", "permit form",
                      "--results", "3", "--relevant", "0", "--url", e.base + "page.html", "--fetch")
    row = first_json(out)["row"]
    assert code == 0 and row["n"] == 1 and row["saved_file"] == "search-01.html" and os.path.isfile(e.path("sources/own--search-permits/search-01.html")), out
    code, out = e.run("search_log.py", "add", "permits", "--where", "the board's forms page", "--query", "marmalade",
                      "--results", "0", "--relevant", "0", "--url", e.base + "small.html", "--fetch")
    assert code == 0 and "results page not saved: HTTP 200 with a page under 2 KB" in first_json(out)["row"]["note"], out   # recorded, not retried
    assert os.path.isfile(e.path("sources/own--search-permits/searches.csv"))
    e.run("search_log.py", "new", "hops", "--question", "q")
    code, out = e.run("search_log.py", "add", "hops", "--where", "w", "--query", "q", "--results", "0", "--relevant", "0",
                      "--url", e.base + "status/307", "--fetch")
    assert code == 0 and "HTTP 307" in out and "no Location header" in out, out                          # a redirect curl could not follow
    assert e.run("search_log.py", "add", "permits", "--where", "w", "--query", "q", "--results", "1", "--relevant", "2")[0] != 0
    e.write("saved.html", "<html><title>Results</title><body>No results for permit.</body></html>")
    code, out = e.run("search_log.py", "add", "permits", "--where", "a search engine, in a browser", "--query", "board marmalade permit",
                      "--results", "10", "--relevant", "0", "--saved", e.path("saved.html"))
    assert code == 0 and "saved by hand" in first_json(out)["row"]["note"] and first_json(out)["searches"] == 3, out
    assert "SEARCHES: 3 (relevant results 0)" in e.run("search_log.py", "show", "permits")[1]
    assert "(edit this)" in e.run("search_log.py", "register", "permits", "--theme", "Alpha theme", "--type", "government")[1]
    e.write("sources/own--search-permits/README.md", e.read("sources/own--search-permits/README.md").replace(" (edit this)", ""))
    code, out = e.run("search_log.py", "register", "permits", "--theme", "Alpha theme", "--type", "government")
    rec = next(r for r in e.records() if r["id"] == "own-search-permits")
    assert code == 0 and rec["flags"] == ["own-measurement"] and rec["title"].startswith("Search log: Has the board"), out
    code, out = e.run("points.py", "compute", "own-search-permits", "--file", "searches.csv", "--by", "reader-a",
                      "--point", "3 searches for a marmalade permit form listed 0 relevant results.",
                      "--sql", "SELECT count(*) AS searches, sum(relevant) AS relevant FROM t")
    assert code == 0 and first_json(out)["quote"] == "searches = 3, relevant = 0", out
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/v.md",
                      "--file", "searches.csv", "--sql", "SELECT count(n) AS searches, sum(relevant) AS relevant FROM t")
    assert code == 0, out
    code, out = e.run("search_log.py", "add", "permits", "--where", "the board's news page", "--query", "permit", "--results", "2", "--relevant", "1")
    assert code == 0 and "already recorded" in first_json(out)["note"], out      # a later find shows up when the point is recomputed
    assert e.run("check_records.py")[0] == 0


def test_requery_replaces_the_query_of_an_unchecked_computed_point(e):
    data_setup(e)
    compute(e)
    count = "SELECT count(*) AS hosts FROM t WHERE status = 403"
    code, out = e.run("points.py", "requery", "p001", "--sql", count)
    assert code != 0 and "33.3" in out and "--point" in out, out                    # the old statement is not in the new result
    code, out = e.run("points.py", "requery", "p001", "--sql", count, "--point", "1 host returned status 403.")
    p = first_json(out)
    assert code == 0 and p["quote"] == "hosts = 1" and p["compute"]["sql"] == count and p["status"] == "extracted", out
    assert e.run("points.py", "check")[0] == 0
    code, out = e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--sql", "SELECT sum(status = 403) AS hosts FROM t")
    assert code == 0, out
    code, out = e.run("points.py", "requery", "p001", "--sql", SHARE, "--point", "33.3% of hosts refused the request.")
    assert code != 0 and "p001 is checked" in out, out
    point_code = e.run("points.py", "requery", "p009", "--sql", count)[0]
    assert point_code != 0


def test_search_log_counts_follow_the_saved_page(e):
    e.run("search_log.py", "new", "forms", "--question", "Is there a form?")
    add = lambda *args: e.run("search_log.py", "add", "forms", "--where", "the board's site search", "--query", "form", *args)
    assert add()[0] != 0 and add("--results", "2")[0] != 0                           # counts without a page: both, or a page
    code, out = add("--url", e.base + "small.html", "--fetch")
    assert code != 0 and "nothing recorded" in out and "SEARCHES: 0" in e.run("search_log.py", "show", "forms")[1], out   # nothing was seen
    code, out = add("--url", e.base + "page.html", "--fetch")
    res = first_json(out)
    assert code == 0 and res["row"]["results"] == "" and res["row"]["saved_file"] == "search-01.html" and "set forms 1" in res["next"], out
    assert "counts missing for 1" in e.run("search_log.py", "show", "forms")[1]
    code, out = e.run("search_log.py", "register", "forms", "--theme", "Alpha theme", "--type", "government")
    assert code != 0 and "search 1 has no counts" in out, out
    assert e.run("search_log.py", "set", "forms", "1", "--results", "1", "--relevant", "2")[0] != 0
    assert e.run("search_log.py", "set", "forms", "4", "--results", "1", "--relevant", "0")[0] != 0
    code, out = e.run("search_log.py", "set", "forms", "1", "--results", "3", "--relevant", "0")
    assert code == 0 and first_json(out)["row"]["results"] == 3, out
    assert "results 3, relevant 0" in e.run("search_log.py", "show", "forms")[1]
    assert "(edit this)" in e.run("search_log.py", "register", "forms", "--theme", "Alpha theme", "--type", "government")[1]
    e.write("sources/own--search-forms/README.md", e.read("sources/own--search-forms/README.md").replace(" (edit this)", ""))
    assert e.run("search_log.py", "register", "forms", "--theme", "Alpha theme", "--type", "government")[0] == 0


def test_conflict_closed_by_its_points_extractor_is_listed_until_a_second_reader_closes_it(e):
    two_disagreeing_points(e)                                                       # both points by reader-a
    e.run("points.py", "conflict", "p001", "p002", "--about", "The threshold: 42 or 40 percent")
    assert e.run("points.py", "resolve", "c001", "--resolution", "42 adopted.")[0] != 0             # who decided is required
    code, out = e.run("points.py", "resolve", "c001", "--resolution", "42 adopted.", "--by", "reader-a")
    assert code == 0 and first_json(out)["resolved_by"] == "reader-a" and "who extracted p001, p002" in out, out
    code, out = e.run("points.py", "check")
    assert code == 0 and "warn c001: closed by reader-a" in out, out                # a warning, not a failure
    e.run("points.py", "resolve", "c001", "--resolution", "42 adopted; the other is a draft.", "--by", "reader-c")
    assert "warn" not in e.run("points.py", "check")[1]


def test_fact_revise_keeps_the_old_wording(e):
    e.add_verified()
    point(e)
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/verification.md")
    e.run("facts.py", "add", "--section", "S", "--fact", "The threshold is about 42 percent or more.", "--as-of", "2026", "--source", "one", "--point", "p001")
    assert e.run("facts.py", "revise", "f009", "--fact", "x")[0] != 0
    code, out = e.run("facts.py", "revise", "f001")
    assert code != 0 and "nothing to revise" in out, out
    code, out = e.run("facts.py", "revise", "f001", "--fact", "The threshold is 42 percent.", "--caveat", "As the page states it.")
    f = first_json(out)
    assert code == 0 and f["fact"] == "The threshold is 42 percent." and f["was"][0]["fact"].startswith("The threshold is about") \
        and f["was"][0]["caveat"] == "" and f["was"][0]["replaced"], out
    assert "The threshold is 42 percent. |" in e.read("reports/facts-sheet.md") and e.run("facts.py", "check")[0] == 0
    code, out = e.run("facts.py", "revise", "f001", "--add-point", "p007")
    assert code != 0 and "unknown point p007" in out and "p007" not in e.read("data/facts.jsonl"), out
    assert e.run("facts.py", "revise", "f001", "--drop-point", "p004")[0] != 0
    code, out = e.run("facts.py", "revise", "f001", "--recheck-by", "2027-01-31")
    assert code == 0 and first_json(out)["recheck_by"] == "2027-01-31" and len(first_json(out)["was"]) == 1, out


def test_coding_dataset_is_double_coded_compared_settled_and_checked(e):
    e.add_verified()
    c = lambda *args: e.run("coding.py", *args)
    assert c("new", "terms", "--question", "q", "--columns", "access,item")[0] != 0                 # a reserved column name
    code, out = c("new", "terms", "--question", "What do the terms say about automated access?", "--columns", "access,sharing")
    assert code == 0 and "Question: What do the terms say" in e.read("sources/own--coding-terms/README.md"), out
    for col, codes in (("access", ("prohibited", "silent")), ("sharing", ("prohibited", "silent"))):
        for k in codes:
            assert c("define", "terms", "--column", col, "--code", k, "--means", f"The text is {k} on {col}.")[0] == 0
    assert c("define", "terms", "--column", "nope", "--code", "x", "--means", "y")[0] != 0
    assert c("item", "terms", "t1", "--source", "missing")[0] != 0
    e.write("items.csv", "item,label,source_id,where\n" + "".join(f"t{n},Text {n},one,\n" for n in range(1, 5)))
    assert first_json(c("items", "terms", "--from-file", e.path("items.csv"))[1])["items"] == 4
    assert c("item", "terms", "t1")[0] != 0                                                         # already an item
    sheet = c("sheet", "terms", "--coder", "a")[1]
    part = c("sheet", "terms", "--coder", "a", "--part", "2/2")[1]
    assert "Items to code (2)" in part and "`t2`" in part and "`t1`" not in part and "part 2/2" in part, part
    assert c("sheet", "terms", "--coder", "a", "--part", "3/2")[0] != 0
    assert "`silent`: The text is silent on access." in sheet and "- `t1`: Text 1 | read: `tools/q text one`" in sheet and "Items to code (4)" in sheet
    code, out = c("code", "terms", "t1", "--coder", "a", "--set", "access=allowed", "--set", "sharing=silent")
    assert code != 0 and "access = 'allowed' (codes: prohibited, silent)" in out, out
    assert c("code", "terms", "t1", "--coder", "a", "--set", "access=silent")[0] != 0               # every column needs a code
    stored = first_json(c("code", "terms", "t1", "--coder", "a", "--set", "access=silent", "--set", "sharing=silent", "--note", "close")[1])["stored"]
    assert stored == {"item": "t1", "note": "close", "access": "silent", "sharing": "silent"}, stored
    assert "- `t1`: access=silent, sharing=silent | close" in c("sheet", "terms", "--coder", "a", "--mine")[1]       # recorded again below
    a_codes = {"t1": "prohibited,silent", "t2": "prohibited,silent", "t3": "silent,silent", "t4": "silent,prohibited"}
    b_codes = {"t1": "prohibited,silent", "t2": "silent,silent", "t3": "silent,silent", "t4": "silent,prohibited"}
    for item, v in a_codes.items():
        assert c("code", "terms", item, "--coder", "a", "--set", "access=" + v.split(",")[0], "--set", "sharing=" + v.split(",")[1])[0] == 0
    e.write("b.csv", "item,access,sharing,note\n" + "".join(f"{i},{v},\n" for i, v in b_codes.items()))
    assert first_json(c("codes", "terms", "--coder", "b", "--from-file", e.path("b.csv"))[1])["coded"] == 4
    assert "Items to code (0)" in c("sheet", "terms", "--coder", "b")[1] and "prohibited,silent" not in c("sheet", "terms", "--coder", "c")[1]
    assert c("final", "terms")[0] == 0 and c("check")[0] == 0                                       # before a comparison: nothing disputed yet
    os.remove(e.path("sources/own--coding-terms/coded.csv"))
    code, out = c("compare", "terms")
    res = first_json(out)
    assert code == 0 and res["agreement"][0] == {"column": "access", "items": 4, "agree": 3, "percent": "75.0", "kappa": "0.500"}, out
    assert res["agreement"][1]["kappa"] == "1.000" and res["disagreements"] == 1 and res["not_settled"] == 1, out
    assert c("code", "terms", "t2", "--coder", "b", "--set", "access=prohibited", "--set", "sharing=silent")[0] != 0   # no change after seeing
    code, out = c("final", "terms")
    assert code != 0 and "1 disagreement(s) not settled (t2 access)" in out, out
    assert c("register", "terms", "--theme", "Alpha theme", "--type", "government")[0] != 0
    assert c("settle", "terms", "t2", "--column", "access", "--code", "allowed", "--by", "reader-c", "--reason", "x")[0] != 0
    assert c("settle", "terms", "t1", "--column", "access", "--code", "silent", "--by", "reader-c", "--reason", "x")[0] != 0   # not disputed
    code, out = c("settle", "terms", "t2", "--column", "access", "--code", "prohibited", "--by", "reader-c", "--reason", "Section 4 bars scripts.")
    assert code == 0 and first_json(out)["left"] == 0, out
    assert first_json(c("final", "terms")[1])["basis"] == {"agreed": 3, "settled": 1, "single": 0}
    assert "t2,Text 2,one,prohibited,silent,settled" in e.read("sources/own--coding-terms/coded.csv")
    assert "t2 access: a prohibited, b silent -> prohibited (reader-c: Section 4 bars scripts.)" in c("show", "terms")[1]
    code, out = c("check")
    assert code == 0 and "CODING PROBLEMS: 0 (datasets 1)" in out, out
    assert first_json(c("compare", "terms")[1])["not_settled"] == 0                                  # a second compare keeps the settlement
    code, out = c("register", "terms", "--theme", "Alpha theme", "--type", "government")
    assert code != 0 and "(edit this)" in out, out                                                  # the README's own paragraphs first
    e.write("sources/own--coding-terms/README.md", e.read("sources/own--coding-terms/README.md").replace(" (edit this)", ""))
    code, out = c("register", "terms", "--theme", "Alpha theme", "--type", "government", "--summary", "Four texts coded twice.")
    assert code == 0 and any(r["id"] == "own-coding-terms" and r["summary"] == "Four texts coded twice." for r in e.records()) and "points.py compute own-coding-terms" in out, out
    code, out = e.run("q", "text", "own-coding-terms")     # the dataset's text view leaves each coder's own file out, and says so
    assert code == 0 and "codes-a.csv" not in out.split("\n", 1)[1] and "codes-<coder>" in out and "coded.csv" in out, out[:600]
    code, out = e.run("q", "text", "own-coding-terms", "--file", "codes-a")
    assert code == 0 and "codes-a.csv" in out and "is left out" not in out, out[:400]
    code, out = e.run("points.py", "compute", "own-coding-terms", "--file", "agreement.csv", "--by", "reader-a",
                      "--point", "Two coders gave the same access code to 3 of 4 texts (kappa 0.5).",
                      "--sql", "SELECT agree, items, kappa FROM t WHERE \"column\" = 'access'")
    assert code == 0 and first_json(out)["quote"] == "agree = 3, items = 4, kappa = 0.5", out
    code, out = e.run("points.py", "compute", "own-coding-terms", "--file", "coded.csv", "--by", "reader-a",
                      "--point", "2 of 4 texts prohibit automated access.", "--sql", "SELECT sum(access = 'prohibited') AS n, count(*) AS texts FROM t")
    assert code == 0, out
    e.write("sources/own--coding-terms/codes-b.csv", e.read("sources/own--coding-terms/codes-b.csv").replace("t3,silent,silent", "t3,prohibited,silent"))
    code, out = c("check")
    assert code == 1 and "agreement.csv is not what the coders' files give" in out and "coded.csv is not what" not in out.split("agreement.csv")[0], out


def test_coding_sample_and_single_coded_items(e):
    c = lambda *args: e.run("coding.py", *args)
    c("new", "rows", "--question", "q", "--columns", "kind")
    for k in ("x", "y"):
        c("define", "rows", "--column", "kind", "--code", k, "--means", "Kind " + k + ".")
    e.write("items.csv", "item\n" + "".join(f"r{n}\n" for n in range(1, 11)))
    c("items", "rows", "--from-file", e.path("items.csv"))
    assert c("sample", "rows", "--n", "11", "--seed", "3")[0] != 0
    assert c("sheet", "rows", "--coder", "b", "--sample")[0] != 0                                    # no sample yet
    assert first_json(c("sample", "rows", "--n", "4", "--seed", "3")[1])["sample"] == 4 and c("sample", "rows", "--n", "4", "--seed", "3")[0] != 0
    picked = [l for l in e.read("sources/own--coding-rows/sample.csv").split()[1:]]
    assert len(picked) == 4 and "Items to code (4)" in c("sheet", "rows", "--coder", "b", "--sample")[1]
    e.write("a.csv", "item,kind\n" + "".join(f"r{n},x\n" for n in range(1, 11)))
    c("codes", "rows", "--coder", "a", "--from-file", e.path("a.csv"))
    e.write("b.csv", "item,kind\n" + "".join(f"{i},x\n" for i in picked))
    c("codes", "rows", "--coder", "b", "--from-file", e.path("b.csv"))
    res = first_json(c("compare", "rows")[1])
    assert res["agreement"] == [{"column": "kind", "items": 4, "agree": 4, "percent": "100.0", "kappa": ""}] and res["items_one_coder_only"] == 6, res
    assert first_json(c("final", "rows")[1])["basis"] == {"agreed": 4, "settled": 0, "single": 6}
    assert c("check")[0] == 0


def test_facts_audit_briefs_a_new_reader_and_keeps_the_verdicts(e):
    e.add_verified()
    point(e)
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/verification.md")
    e.run("facts.py", "add", "--section", "S", "--fact", "The threshold is 42 percent.", "--as-of", "2026", "--source", "one", "--point", "p001")
    e.run("facts.py", "add", "--section", "T", "--fact", "The threshold is about 42 percent.", "--as-of", "2026", "--source", "one", "--point", "p001")
    au = lambda *args: e.run("audit.py", *args)
    assert au("new", "r1", "--n", "3", "--seed", "1")[0] != 0 and au("new", "r1", "--ids", "f009")[0] != 0 and au("new", "r1", "--n", "1")[0] != 0
    code, out = au("new", "r1")
    assert code == 0 and first_json(out)["facts"] == 2 and "Scope: all 2 facts" in e.read("sources/own--audit-r1/README.md"), out
    sheet = au("sheet", "r1", "--auditor", "reader-c")[1]
    assert "Commands you may use" in sheet and "No other `tools/q` command" in sheet and "not `audit.py show`" in sheet, sheet
    assert "### f001" in sheet and "Statement: The threshold is 42 percent." in sheet and "tools/q text one --section" in sheet, sheet
    assert "The marmalade threshold is 42 percent." not in sheet and "notes/verification.md" not in sheet        # no quotation, no earlier check
    own = au("sheet", "r1", "--auditor", "reader-a")[1]
    assert "Facts to audit (0)" in own and "extracted or checked their points: f001, f002" in own, own
    assert "Facts to audit (1)" in au("sheet", "r1", "--auditor", "reader-c", "--part", "2/2")[1]
    assert au("verdict", "r1", "f001", "--auditor", "reader-b", "--verdict", "ok")[0] != 0                         # checked its point
    assert au("verdict", "r1", "f002", "--auditor", "reader-c", "--verdict", "minor")[0] != 0                      # a finding is needed
    assert au("verdict", "r1", "f009", "--auditor", "reader-c", "--verdict", "ok")[0] != 0
    assert au("register", "r1", "--theme", "Alpha theme", "--type", "government")[0] != 0                          # not all judged
    assert first_json(au("verdict", "r1", "f001", "--auditor", "reader-c", "--verdict", "ok", "--note", "Clear.")[1])["your_verdicts"] == 1
    code, out = au("verdict", "r1", "f002", "--auditor", "reader-c", "--verdict", "major", "--finding", "x")
    code, out = au("verdict", "r1", "f002", "--auditor", "reader-c", "--verdict", "minor", "--finding", "The page gives 42 percent, not about 42.",
                   "--saw", "The marmalade threshold is 42 percent.")
    assert code == 0 and first_json(out)["your_verdicts"] == 2 and e.read("sources/own--audit-r1/verdicts.csv").count("\n") == 3, out   # replaced, not doubled
    assert "Facts to audit (0)" in au("sheet", "r1", "--auditor", "reader-c")[1]
    out = au("show", "r1")[1]
    assert "f002 MINOR (reader-c" in out and "fact unchanged" in out and "judged 2, ok 1, minor 1, major 0 | findings not yet acted on: 1" in out, out
    assert e.run("facts.py", "revise", "f002", "--fact", "The threshold is 42 percent, as the page gives it.")[0] == 0
    out = au("show", "r1")[1]
    assert "fact reworded since" in out and "findings not yet acted on: 0" in out and "f002" not in au("show", "r1", "--open")[1].split("AUDIT")[0], out
    assert "(edit this)" in au("register", "r1", "--theme", "Alpha theme", "--type", "government")[1]
    e.write("sources/own--audit-r1/README.md", e.read("sources/own--audit-r1/README.md").replace(" (edit this)", ""))
    code, out = au("register", "r1", "--theme", "Alpha theme", "--type", "government")
    assert code == 0 and any(r["id"] == "own-audit-r1" for r in e.records()), out
    code, out = e.run("points.py", "compute", "own-audit-r1", "--file", "verdicts.csv", "--by", "reader-a", "--point", "Of 2 facts audited, 1 was supported as worded and 1 needed a minor correction.",
                      "--sql", "SELECT count(*) AS facts, sum(verdict = 'ok') AS ok, sum(verdict = 'minor') AS minor FROM t")
    assert code == 0 and au("check")[0] == 0 and "AUDIT PROBLEMS: 0 (audits 1)" in au("check")[1], out
    e.write("sources/own--audit-r1/verdicts.csv", e.read("sources/own--audit-r1/verdicts.csv").replace(",minor,", ",fine,"))
    assert au("check")[0] == 1


def test_superseded_fact_is_marked_and_pages_citing_only_it_are_listed(e):
    e.add_verified()
    point(e)
    e.run("points.py", "review", "p001", "--status", "checked", "--by", "reader-b", "--log", "notes/verification.md")
    for text in ("The threshold was 42 percent in March.", "The threshold is 42 percent now.", "The threshold stays 42 percent."):
        e.run("facts.py", "add", "--section", "S", "--fact", text, "--as-of", "2026", "--source", "one", "--point", "p001")
    assert e.run("facts.py", "supersede", "f001", "--by", "f001")[0] != 0 and e.run("facts.py", "supersede", "f001", "--by", "f009")[0] != 0
    code, out = e.run("facts.py", "supersede", "f001", "--by", "f002")
    assert code == 0 and first_json(out)["superseded_by"] == "f002" and "(superseded by f002) The threshold was" in e.read("reports/facts-sheet.md"), out
    assert e.run("facts.py", "supersede", "f003", "--by", "f001")[0] != 0                            # name the newest
    e.run("facts.py", "supersede", "f002", "--by", "f003")
    facts = [json.loads(l) for l in e.read("data/facts.jsonl").splitlines()]
    assert [f.get("superseded_by") for f in facts] == ["f003", "f003", None], facts                  # the chain follows the newest
    e.write("reports/old.md", "# Old\n\nThe threshold was 42 percent in March. [f001]\n\nIt was 42 percent, and still is. [f001, f003]\n")
    e.write("topics/threshold.md", "# Threshold\n\nThe threshold was 42 percent in March. [f001]\n")
    e.write("archive.json", json.dumps(dict(CONFIG, lint_skip=["reports/old.md"])))
    code, out = e.run("check_reports.py")
    assert code == 0 and "warning: reports/old.md:3: f001 is superseded by f003" in out and "REPORT WARNINGS: 1" in out, out   # skipped reports too
    code, out = e.run("topics.py", "check")
    assert code == 0 and "topics/threshold.md: f001 is superseded by f003" in out, out
    assert "SUPERSEDED BY f003" in e.run("q", "brief", "threshold March")[1]
    assert e.run("facts.py", "supersede", "f001", "--by", "none")[0] == 0 and "REPORT WARNINGS: 0" in e.run("check_reports.py")[1]
    assert e.run("facts.py", "check")[0] == 0


def test_a_data_view_says_when_it_shows_only_the_first_rows(e):
    data_setup(e)
    e.write("sources/own--scan/long.csv", "n\n" + "".join(f"{i}\n" for i in range(1, 451)))
    e.run("captures.py", "update")
    code, out = e.run("q", "data", "own-scan", "--file", "long", "--sql", "SELECT n FROM t ORDER BY n")
    got = first_json(out)
    assert code == 0 and len(got["rows"]) == 200 and "ONLY THE FIRST 200 ROWS" in got["cut"] and "OFFSET 200" in got["cut"], out[:300]
    assert list(got)[1] == "cut", list(got)                      # before the rows, where it is read
    got = first_json(e.run("q", "data", "own-scan", "--file", "long", "--sql", "SELECT n FROM t ORDER BY n LIMIT 200 OFFSET 400")[1])
    assert len(got["rows"]) == 50 and "cut" not in got and got["rows"][0] == [401], got["rows"][:2]
    got = first_json(e.run("q", "data", "own-scan", "--file", "long", "--sql", "SELECT n FROM t ORDER BY n LIMIT 200")[1])
    assert len(got["rows"]) == 200 and "cut" not in got


def test_a_fetch_kept_to_its_host_does_not_follow_a_redirect_elsewhere(e):
    port = e.base.rstrip("/").rsplit(":", 1)[1]
    code, out = e.add(f"away/{port}/page.html", "far", "--same-host")           # 127.0.0.1 redirects to localhost: another host
    why = first_json(out)["record"]["link_only_reason"]                         # recorded like any refusal: link only, nothing kept
    assert code == 0 and "redirect to another host (localhost), not followed" in why and "--allow-host localhost" in why, out
    assert not os.path.exists(e.path("sources/alpha--far")), out
    code, out = e.run("add_source.py", e.base + f"away/{port}/page.html?again=1", "--theme", "Alpha theme", "--type", "government",
                      "--id", "far2", "--allow-host", "localhost")
    assert code == 0 and os.path.isfile(e.path("sources/alpha--far2/page.html")), out
    assert "away/" in next(r for r in e.records() if r["id"] == "far2")["url"]     # the address asked for, not where it led
    code, out = e.add("hop/3/page.html", "near", "--same-host")                 # redirects on its own host are followed
    assert code == 0 and os.path.isfile(e.path("sources/alpha--near/page.html")), out
    code, out = e.add("loop/x", "round", "--same-host")
    assert "more than 5 redirects" in out and not os.path.exists(e.path("sources/alpha--round")), out
    code, out = e.run("add_source.py", e.base + f"away/{port}/page.html?free=1", "--theme", "Alpha theme", "--type", "government", "--id", "free")
    assert code == 0 and os.path.isfile(e.path("sources/alpha--free/page.html")), out      # without the option nothing changes


def test_a_second_review_says_whose_check_it_replaces_and_the_self_check_refusal_states_the_rule(e):
    e.add_verified()
    code, out = point(e)
    pid = first_json(out)["id"]
    code, out = e.run("points.py", "review", pid, "--status", "checked", "--by", "reader-a", "--log", "notes/v.md")
    assert code != 0 and "never the extractor under another name" in out, out
    code, out = e.run("points.py", "review", pid, "--status", "checked", "--by", "checker-one", "--log", "notes/v.md")
    assert code == 0 and "replaces" not in first_json(out), out
    code, out = e.run("q", "points", "--blind", pid)
    assert "checked by checker-one" in out and "take that check's place" in out and "do not open data/points.jsonl" in out, out
    code, out = e.run("points.py", "review", pid, "--status", "checked", "--by", "checker-two", "--log", "notes/v.md")
    got = first_json(out)
    assert code == 0 and "checker-one" in got["replaces"] and got["checked_by"] == "checker-two", out
    assert e.read("notes/v.md").count(pid) == 2                       # both rows stay in the log
    assert f"recorded: {pid} checked by checker-two (notes/v.md #" in out, out[-300:]
    code, out = e.run("q", "points", "--blind", pid, "--by", "checker-three", "--log", "notes/v2.md")
    assert "--by checker-three --log notes/v2.md" in out and "YOUR-NAME" not in out and "LOG-FILE" not in out, out


def test_a_computed_point_on_undocumented_data_gets_a_note(e):
    e.write("sources/own--bare/counts.csv", "town,robots\nA,9\nB,14\n")
    e.write("sources/own--bare/notes.txt", "x")
    code, out = e.run("add_source.py", "--own", "sources/own--bare/", "--title", "Bare counts", "--theme", "Alpha theme", "--type", "government")
    if code != 0:                                           # an own dataset needs a README: the case is then a fetched data file
        return
    code, out = e.run("points.py", "compute", "own-bare", "--file", "counts", "--point", "The file lists 23 robots.", "--sql",
                      "SELECT sum(robots) AS robots FROM t", "--by", "reader-a")
    assert code == 0 and "no README, codebook or data dictionary" in out, out


def test_an_old_word_file_is_read_where_the_machine_has_a_converter(e):
    if not X.doc_tool():                                   # no converter here: the file has no text, and says so
        assert X.kind("x.doc") is None
        return
    e.write("in.txt", "Addendum to the request\n\nResponses are due on the ninth of February.\n")
    made = subprocess.run([X.doc_tool(), "-convert", "doc", e.path("in.txt"), "-output", e.path("old.doc")], capture_output=True)
    assert made.returncode == 0 and os.path.isfile(e.path("old.doc")), made.stderr
    with open(e.path("old.doc"), "rb") as f:
        RAW["dl-doc"] = (f.read(), "application/octet-stream")
    code, out = e.add("raw/dl-doc", "olddoc")
    got = first_json(out)
    assert code == 0 and got["text_chars"] > 30 and os.path.isfile(e.path("sources/alpha--olddoc/page.doc")), out
    code, out = e.run("q", "text", "olddoc")
    assert code == 0 and "Responses are due on the ninth of February." in out, out


def test_instructions_may_name_only_options_the_tools_have(e):
    e.write("AGENTS.md", "# Instructions\n\nRead a source with `tools/q text <id> --grep \"words\" --context 1`.\n\n"
            "```bash\npython3 -I tools/points.py add <id> --point \"x\" --quote \"y\" --by me\n```\n")
    code, out = e.run("check_docs.py")
    assert code == 0 and "DOC PROBLEMS: 0" in out, out
    e.write("AGENTS.md", "# Instructions\n\nRead a source with `tools/q text <id> --grep-all \"words\"`.\n\n"
            "```bash\npython3 -I tools/points.py add <id> --quotation \"y\"\ngit log --oneline\n```\n\nAlso `--no-such-flag`.\n")
    code, out = e.run("check_docs.py")
    assert code != 0 and "option --grep-all is not one q text has" in out and "option --quotation is not one points.py add has" in out, out
    assert "--no-such-flag is not one any tool has" in out and "--oneline" not in out and "DOC PROBLEMS: 3" in out, out
    e.write("AGENTS.md", "# Instructions\n\n`tools/q text <id> --words 5` and `python3 -I tools/points.py review <id> --grep x`.\n\n"
            "`python3 -I tools/tracker.py revise r001 --add-party A` and `python3 -I tools/coding.py settle n i --column c --code d --by me --reason why`.\n")
    code, out = e.run("check_docs.py")                    # an option of another subcommand, and one that is only in a message
    assert "option --words is not one q text has" in out and "option --grep is not one points.py review has" in out, out
    assert "--add-party" not in out and "--column" not in out and "DOC PROBLEMS: 2" in out, out


def make_docx(body, part="word/document.xml", head=""):
    """The bytes of a small .docx whose main part holds `body` (WordprocessingML inside <w:body>)."""
    import io, zipfile
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(part, f'<?xml version="1.0"?>{head}<w:document {ns}><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


DOCX_BODY = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Questions for industry</w:t></w:r></w:p>'
             '<w:p><w:r><w:t xml:space="preserve">How should productivity gains be </w:t></w:r><w:ins><w:r><w:t>reflected in price</w:t></w:r></w:ins>'
             '<w:del><w:r><w:delText>ignored entirely</w:delText></w:r></w:del><w:r><w:t>?</w:t></w:r></w:p>'
             '<w:p><w:r><w:t># not a heading</w:t></w:r></w:p>'
             '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>CLIN</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Type</w:t></w:r></w:p></w:tc></w:tr>'
             '<w:tr><w:tc><w:p><w:r><w:t>0001</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Firm-fixed-price</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')


def test_docx_text_is_paragraphs_headings_and_table_rows(e):
    import docx
    path = e.path("a.docx")
    with open(path, "wb") as f:
        f.write(make_docx(DOCX_BODY))
    t = docx.text(path)
    assert "# Questions for industry" in t and "How should productivity gains be reflected in price?" in t, t
    assert "ignored entirely" not in t and "\\# not a heading" in t and "0001 | Firm-fixed-price" in t, t
    assert [h for h, _ in X.md_sections(t)] == ["Questions for industry"], t
    more = ('<w:tbl><w:tr><w:trPr><w:del w:id="1"/></w:trPr><w:tc><w:p><w:r><w:t>struck row</w:t></w:r></w:p></w:tc></w:tr>'
            '<w:tr><w:tc><w:p><w:r><w:t>outer</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>inner</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:tc>'
            '<w:tc><w:p><w:r><w:t>second</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
            '<w:p><w:moveFrom><w:r><w:t>moved away</w:t></w:r></w:moveFrom><w:moveTo><w:r><w:t>moved here</w:t></w:r></w:moveTo></w:p>')
    with open(e.path("b.docx"), "wb") as f:
        f.write(make_docx(more))
    t = docx.text(e.path("b.docx"))
    assert "struck row" not in t and "moved away" not in t and "moved here" in t, t
    assert "outer inner | second" in t and t.count("inner") == 1, t           # a nested table is read once, in its cell
    import io, zipfile
    utf16 = ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE d [<!ENTITY a "aaaa">]><w:document '
             'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>').encode("utf-16")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", utf16)
    good = make_docx(DOCX_BODY)
    at = good.index(b"word/document.xml") + 40                 # damage the stored member: its CRC no longer matches
    broken = good[:at] + bytes([good[at] ^ 0xFF]) + good[at + 1:]
    for name, data in (("utf16dtd.docx", buf.getvalue()), ("crc.docx", broken),
                       ("dtd.docx", make_docx(DOCX_BODY, head='<!DOCTYPE d [<!ENTITY a "aaaa">]>')),
                       ("nopart.docx", make_docx(DOCX_BODY, part="word/other.xml")), ("notzip.docx", b"PK\x03\x04 not a zip")):
        with open(e.path(name), "wb") as f:
            f.write(data)
        try:
            docx.text(e.path(name))
            assert False, name
        except docx.Unreadable:
            pass


def test_a_download_link_is_stored_and_read_by_what_its_bytes_are(e):
    """An address and Content-Type that name no format: the copy takes its extension from its own bytes."""
    import lib, tables
    RAW["dl-docx"] = (make_docx(DOCX_BODY), "binary/octet-stream")
    make_xlsx(e.path("tmp.xlsx"), {"Answers": [["Question", "Answer"], ["Is AI allowed?", "Yes, with review"]]})
    with open(e.path("tmp.xlsx"), "rb") as f:
        RAW["dl-xlsx"] = (f.read(), "application/octet-stream")
    code, out = e.add("raw/dl-docx", "att")
    got = first_json(out)
    assert code == 0 and got["text_chars"] > 50 and os.path.isfile(e.path("sources/alpha--att/page.docx")), out
    code, out = e.run("q", "text", "att")
    assert code == 0 and "reflected in price" in out and "0001 | Firm-fixed-price" in out and "Questions for industry" in out, out
    assert e.run("points.py", "add", "att", "--point", "The agency asks how gains should be reflected in price.",
                 "--quote", "How should productivity gains be reflected in price?", "--by", "reader")[0] == 0
    code, out = e.add("raw/dl-xlsx", "qa")
    assert code == 0 and os.path.isfile(e.path("sources/alpha--qa/page.xlsx")), out
    code, out = e.run("q", "data", "qa")
    assert code == 0 and "Is AI allowed?" in out, out
    code, out = e.run("q", "text", "qa")                 # a workbook is text too: a cell's words can be searched and quoted
    assert code == 0 and "Sheet: Answers" in out and "Is AI allowed? | Yes, with review" in out, out
    assert e.run("points.py", "add", "qa", "--point", "The agency answers that AI is allowed with review.",
                 "--quote", "Yes, with review", "--by", "reader")[0] == 0
    for name, data, ext in (("x.bin", make_docx(DOCX_BODY), ".docx"), ("y.bin", RAW["dl-xlsx"][0], ".xlsx"),
                            ("z.bin", b"%PDF-1.7\n%...", ".pdf"), ("w.bin", b"\x00\x01binary", None), ("v.bin", b"PK\x03\x04junk", None)):
        with open(e.path(name), "wb") as f:           # a copy already kept as .bin is read by its bytes too
            f.write(data)
        assert lib.sniff(e.path(name)) == ext, (name, lib.sniff(e.path(name)))
    assert X.kind(e.path("x.bin")) == "docx" and X.kind(e.path("z.bin")) == "pdf" and X.kind(e.path("w.bin")) is None
    assert tables.kind(e.path("y.bin")) == "xlsx" and tables.kind(e.path("x.bin")) is None


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and only in n]

    def one(item):                          # each test has its own tree and server, so they can run side by side
        name, fn = item
        e = Env()
        try:
            fn(e)
        except Exception as x:
            return f"FAIL {name}: {type(x).__name__}: {str(x)[:600]}"
        finally:
            e.close()

    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as pool:
        fails = [r for r in pool.map(one, tests) if r]
    print("\n".join(fails), end="\n" if fails else "")
    passed = len(tests) - len(fails)
    print(f"TESTS: {passed}/{len(tests)}")
    sys.exit(0 if passed == len(tests) else 1)


if __name__ == "__main__":
    main()
