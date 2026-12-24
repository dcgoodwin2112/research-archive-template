# Research archive template

A template for a long-running research archive that people and AI agents maintain together: saved copies of sources, one record per source, a facts sheet where every claim cites a verified source and a verification-log row, and a full-text database rebuilt from plain files. Standard-library Python and `curl`; nothing to install.

It ships with a small working example (plain writing in US federal agencies) so every command below runs on a fresh clone.

## Requirements

- Python 3.9 or later with SQLite FTS5, `curl`, `git`.
- PDF text: `pdftotext` (Poppler) on any system, or Swift on macOS (built in). Without either, PDFs are saved but not searchable.

## Try the example

```bash
tools/check.sh
```

```bash
tools/q brief "plain writing deadline"
```

```bash
tools/q search "plain writing deadline" --md
```

```bash
tools/q facts regulation
```

```bash
tools/q data federal-register-plain-writing-search --at results --sql "SELECT type, count(*) AS n FROM t GROUP BY type ORDER BY n DESC"
```

## Start your own archive

```bash
python3 -I tools/init.py --name "My topic" --topic "One sentence on what the archive covers" --theme "First theme" --theme "Second theme"
```

This removes the example, writes `archive.json`, `GOAL.md` and a new `README.md`, and leaves the tools in place. `--type` (repeatable) replaces the default source types. Then:

1. Fill in `GOAL.md`; `tools/check.sh` fails while its placeholder lines remain.
2. Edit `archive.json` if the default origin rule (`.gov` and `.mil` hosts count as government) does not suit the topic.
3. Point git at your own repository: `git remote set-url origin <your repository>`, or `git remote remove origin` to keep it local.
4. Read [METHOD.md](METHOD.md).

`tools/check.sh` takes from 10 seconds to a few minutes, depending on the machine and the size of the archive; most of that is the regression tests, so give it more than a two-minute limit. `.github/workflows/check.yml` runs it on GitHub for every push, on Python 3.9 and the newest release.

## Update an archive to a newer template

From a current checkout of this template, name the archive:

```bash
python3 -I tools/update.py /path/to/my-archive --dry-run
```

Without `--dry-run` it replaces the archive's `tools/`, shipped queries, skeletons and method documents (a method document the archive has rewritten is kept and listed; `--docs` replaces it too), leaves its records, notes, reports, `GOAL.md`, `README.md` and `archive.json` alone, runs the archive's check and commits nothing. Details: `tools/update.py --help`.

## How it works

| Layer | Files | Rule |
|---|---|---|
| Saved copies | `sources/<theme>--<id>/` | Fetched once, never edited, git-ignored, hashed in `data/captures.jsonl` |
| Records | `data/sources.jsonl`, `data/points.jsonl`, `data/facts.jsonl`, `data/questions.jsonl`, `data/conflicts.jsonl`, `data/requirements.jsonl` | The source of truth, one line each: what exists, what each source says (with an exact quotation), what may be quoted, what is not known, where sources disagree, and who must do what by when |
| Topic pages | `topics/` | Written syntheses; every paragraph cites the facts and key points it rests on |
| Notes | `notes/` | Research notes and verification logs, one file per round |
| Generated | `INDEX.md`, `index/` (themes, open questions and conflicts, requirements), `data/sources.csv`, `reports/facts-sheet.md`, `data/archive.db` | Rebuilt from the layers above; never edited |
| Instructions | [AGENTS.md](AGENTS.md), `GOAL.md`, [METHOD.md](METHOD.md), `archive.json` | What agents may do, what the archive is for, how research rounds run, allowed values |

## Commands

| Command | Does |
|---|---|
| `python3 -I tools/add_source.py <url> --theme "..." --type ...` | One request, saves the copy, appends an `unreviewed` record; `--from-file` takes a copy you saved by hand |
| `python3 -I tools/add_source.py --own sources/own--<name>/ --title "..." --theme "..." --type ...` | Records a dataset the archive produced itself |
| `python3 -I tools/review.py <id> --verification verified --summary "..."` | Edits a record; `--attach` stores a hand-saved copy for a link-only record; `--remove` takes out a source added by mistake |
| `python3 -I tools/points.py add <id> --point "..." --quote "..."` | Records one key point; refuses a quote that is not in the saved copy |
| `python3 -I tools/points.py review <point-id> --status checked --by <name> --log notes/<file>.md` | A second reader's verdict, logged (`--status returned` sends a point back for rewording with `points.py reword`) |
| `tools/q data <id>`, then `python3 -I tools/points.py compute <id> --point "..." --sql "SELECT ..."` | A figure worked out from a saved CSV, JSON or XLSX file: the query is re-run on every check, and a second reader confirms it with a query of their own |
| `python3 -I tools/recapture.py <id>`, then `tools/q diff <id> --key COL` | What changed between two saved copies of a data file: rows added, removed and changed, each recordable as a checked figure |
| `python3 -I tools/questions.py add --question "..." --would-settle "..."` | Records an open question; `answer` needs a fact or checked point |
| `python3 -I tools/search_log.py new <name> --question "..."`, then `add`, `register` | Records what was searched, where and with what words, so that "none found" can be a checked point |
| `python3 -I tools/coding.py new <name> --question "..." --columns ...`, then `define`, `item`, `sheet`, `compare`, `settle`, `final`, `register` | A coded dataset: a codebook, two coders who do not see each other's codes, and their agreement (percent and kappa) kept in the data |
| `python3 -I tools/points.py conflict p003 p010 --about "..."` | Links points that disagree; `resolve` closes it |
| `python3 -I tools/tracker.py add --kind requirement --text "..." --point p012 --applies-to A,B --due 2027-03-31`, then `mark r001 A --state met --point p040` | Records a requirement or commitment and what the evidence shows for each party; `tools/q grid --md` is the requirement-by-party table, `tools/q requirements --overdue` what is late |
| `python3 -I tools/topics.py draft <slug> --title "..."` | Starts a topic page from the available evidence; `check` enforces citations, `show` prints the cited text |
| `tools/q changes --since 2026-11-01` | Digest of what was added, changed, closed or went stale since a date |
| `tools/q timeline` | Dated key points in order (also `index/timeline.md`) |
| `tools/q brief "question" --budget 1500` | Context pack: facts, key points, source summaries, within a token budget |
| `python3 -I tools/recapture.py <id>`, then `tools/q edits <id>` | Fetches again, keeps a new copy if the text changed, and marks key points whose quotation is gone; `edits` shows the paragraphs reworded, removed and added, and the words replaced |
| `tools/q search\|source\|text\|data\|edits\|points\|facts\|questions\|conflicts\|requirements\|grid\|sql\|saved\|schema\|stats` | Queries the database (rebuilt automatically) |
| `python3 -I tools/facts.py add --section ... --fact ... --as-of ... --source <id> --point <point-id>` | Appends a fact if it meets the rules and rebuilds the facts sheet (`build` rebuilds only) |
| `python3 -I tools/link_check.py` | Checks source URLs; on request only |
| `python3 -I tools/check_reports.py` | Fails when a number or quotation in a report or topic page is not in the facts it cites |
| `python3 -I tools/eval_search.py` | Scores search against the known-answer questions in `queries/eval.jsonl` |
| `python3 -I tools/build_site.py` | Writes a static website to `dist/site/` (no saved copies, no JavaScript) |
| `python3 -I tools/mcp_server.py` | Read-only MCP server over stdio, for agents without a shell |
| `python3 -I tools/update.py /path/to/archive` | From a newer template checkout: replaces an archive's tools and method documents, leaves its content |
| `python3 -I tools/audit.py new <name>`, then `sheet`, `verdict`, `show`, `register` | Audits facts against the saved copies with a reader new to them; verdicts are kept as data |
| `python3 -I tools/facts.py revise <id> ...`, `supersede <id> --by <newer>` | Corrects a fact, keeping the old wording; marks a fact a newer one has overtaken |
| `tools/check.sh` | Runs every check; commit only on `check.sh: OK` |

## Use it from an MCP client

```json
{"mcpServers": {"research-archive": {"command": "python3", "args": ["-I", "/full/path/to/archive/tools/mcp_server.py"]}}}
```

The server is read-only: eleven tools that mirror `tools/q` (`brief`, `search`, `source`, `text`, `facts`, `points`, `questions`, `conflicts`, `requirements`, `changes`, `timeline`).

## Design decisions

- **Files are the truth; the database is disposable.** `data/archive.db` is rebuilt from text files and is never edited.
- **Saved copies are untrusted data.** Tools parse them and never run them; Python that reads `sources/` runs with `-I`; agents are told to treat their text as quotation, not instruction.
- **Polite fetching.** One request per page with curl's own User-Agent; cookies are not kept. A refusal (403, block page, login wall) is recorded as link only and not worked around. Many sites refuse, so a person can save the page in their own browser and attach it.
- **Four levels of consolidation.** A summary per source, key points anchored to exact quotations, facts that passed an independent check, and topic pages whose every paragraph cites those. `tools/q brief` returns them most consolidated first, so an agent loads a few hundred tokens instead of whole documents.
- **Gaps and disagreements are records.** Open questions say what would settle them; conflicts link the points that disagree. Briefs show both, so an agent sees where the evidence stops instead of filling the gap.
- **Reports are held to the facts.** Every figure and quotation in `reports/` and `topics/` must appear in a fact, and in the fact cited for it.
- **A fact needs a verified source and a logged check.** `tools/facts.py check` enforces both (the one exception, a fact that only reports what an unverified source says, is in METHOD.md under `secondary`), and rejects a fact supported only by a weak source type such as an encyclopedia.
- **Clean, sectioned text.** Menus, sidebars and footers are stripped from HTML; headings and PDF pages become sections that search hits and key points cite.
- **Copies stay local.** Git holds records, hashes, notes and your own datasets (`sources/own--*/`), not other people's pages. Back up `sources/` yourself.

## Sharing an archive

Saved copies remain under their owners' terms; do not publish them unless the licence allows it. The example's four copies are works of the US federal government (17 U.S.C. 105). Before publishing a repository, put names and other private terms in `private/terms.txt` and read the `personal hits` count from `tools/check.sh`.

## Related work

The layout follows the raw sources / maintained pages / schema pattern described in Andrej Karpathy's "LLM Wiki" note (April 2026). This template adds structured records, an integrity manifest, and a facts sheet with enforced verification.

## Licence

MIT: [LICENSE](LICENSE).
