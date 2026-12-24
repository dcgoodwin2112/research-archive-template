# Method

How research is done in this archive and what each file holds. Tooling: `README.md`. Agent rules: `AGENTS.md`.

## Research rounds

Work proceeds in rounds. Each round has one question, one batch name and one or more notes files.

1. **Scope.** Pick the round's question, usually from the open questions (`tools/q questions --status open`), and write what is out of scope in `GOAL.md` or at the top of the round's note.
2. **Collect.** Add each source with `tools/add_source.py --batch <round>`. A page that refuses the request becomes a link-only record with the reason; see "Refused pages".
3. **Read and record.** Read each saved copy (`tools/q text <id>`). Update its record with `tools/review.py`: a summary of what it says, a credibility note (who wrote it, why it can or cannot be trusted, what was not read), dates, and `verification`.
4. **Extract key points.** For each source the round relies on, record what it says with `tools/points.py add`: one statement per point, each with the exact supporting words from the copy.
5. **Note.** Write `notes/<round>-<subject>.md` (skeleton: `templates/round-note.md`): numbered findings, each naming its source or point ids. Record gaps as questions (`tools/questions.py add`) and disagreements between sources as conflicts (`tools/points.py conflict`).
6. **Verify.** A different reader, human or agent, without the note author's context, rereads each point and claim in the saved copy and marks points `checked` or `rejected`, or returns one whose wording says more than its evidence (`review --status returned`). An agent working alone hands this step to a person or to a fresh agent that is given only the point ids and the tools; checking its own points under a second name is not a check. A returned point is reworded by its extractor, never by the checker (`tools/points.py reword`), and checked again. `tools/points.py review <id> --status checked --by <name> --log notes/verification-<round>.md` records the verdict and writes the verification-log row.
7. **Promote.** Checked points that a report will rely on become facts, with caveats: `tools/facts.py add --section ... --fact ... --as-of ... --source <id> --point <id>`. The check reference comes from the point's logged check, or from `--check "notes/<log>.md #<n>"`. Claims that fail go to the sheet's "Do not quote" list when they are tempting.
8. **Synthesise.** When a theme has enough checked points and facts, write or revise its topic page in `topics/`: prose in which every paragraph cites the ids it rests on.
9. **Write.** Reports in `reports/` (skeleton: `templates/report.md`) take numbers, dates and quotations only from the facts sheet; `tools/check_reports.py` enforces it.
10. **Maintain.** Recapture pages that matter (`tools/recapture.py`) and settle the stale points it reports. Recheck facts listed by `tools/q facts --stale`: those past their date and those promoted from a stale point.

Step 6 is the step most often skipped and the one that catches the most errors: wrong dates, paraphrases presented as quotations, and claims taken from a search snippet.

## Verification levels

| Level | Meaning | Supports a fact |
|---|---|---|
| `verified` | The saved copy, or the primary page when no copy could be saved, was read and the record matches it | Yes |
| `secondary` | Known only through another source's account of it | No |
| `snippet` | Seen only as a search-result snippet or title | No |
| `unreviewed` | Added, not yet read | No |

`verified` describes the record, not the source: it says the record matches the copy, not that the source is right. Reliability is carried by `type` and the credibility note. The shipped types: `government` (an agency, legislature or court speaking for itself, including bills, statutes and official data), `academic` (peer-reviewed or scholarly work), `industry` (analysts, trade bodies, standards groups), `practitioner` (people or vendors writing about their own work), `press` (journalism and commentary, blogs included) and `reference` (encyclopedias, tutorials, aggregators and feeds of other people's items). Types listed in `archive.json` `weak_types` (by default `reference`, for encyclopedias and similar) are useful for leads but cannot be a fact's only verified support. Use a weak type for sources that summarise others (encyclopedias, tutorials, community-edited documentation); a vendor's documentation of its own product is a primary source for what that product does and takes an ordinary type.

## Refused pages

Many sites refuse automated requests. The tools make one request and stop; they do not change User-Agent, retry or use another route. For a source that matters:

1. A person opens the page in their own browser and saves it (HTML or PDF).
2. `python3 -I tools/review.py <id> --attach <file>` stores it for a link-only record; `add_source.py <url> --from-file <file>` creates the record and stores it in one step.
3. The capture is marked "saved by hand", so readers know the tool did not fetch it. An archive may also let an agent save such a page from a browser it drives, when a person asks and approves each download; that copy is stored with `--agent-browser` and marked "saved from a browser an agent drove". The agent stops at a CAPTCHA, challenge or login page.

## Source records (`data/sources.jsonl`)

One JSON object per line. `tools/check_records.py` validates against `archive.json`. Edit with `tools/review.py` or by hand.

| Field | Required | Content |
|---|---|---|
| `id` | yes | Lower-case letters, digits, dots, hyphens; never reused. Generated from the URL unless `--id` is given |
| `title`, `url`, `publisher` | yes | As the source states them. For an own dataset, `url` is its folder, `sources/own--<name>/` |
| `date` | yes | Free text, for example `2026-03-04` or `undated; retrieved 2026-11-30`. For a feed or a status file that changes, the day it was retrieved; for an edition of a code or handbook, the edition's year |
| `sort_date` | yes | `YYYY-MM-DD`, `00` for an unknown month or day, or empty |
| `type` | yes | One of `archive.json` `types` |
| `verification` | yes | A level from the table above |
| `themes` | yes | Names from `archive.json` `themes`; the first is primary |
| `added` | yes | Date the record was created |
| `credibility_note`, `summary` | yes | Written after reading |
| `local` | one of these two | List of `{"path": "sources/<dir>/<file>"}`; a path ending `/` covers a directory |
| `link_only_reason` | one of these two | Why no copy was saved |
| `other_urls`, `flags`, `batch`, `checked`, `modified`, `captures` | no | Extra links; flags from `archive.json`; round name; last verified; page's last-change date; dated copies with hashes |
| `same_url` | no | Why this record shares its address with another (a different query to one API endpoint, a different date). Without it two records may not share a URL |

## Key points (`data/points.jsonl`)

The layer between a source's full text and the facts sheet. A summary says what a source is; its points say what it states. `tools/q brief` assembles facts, points and summaries into one context pack, so a reader or agent rarely needs the full text.

| Field | Content |
|---|---|
| `id` | `p001`, `p002`, ... assigned by `tools/points.py add` |
| `source_id` | One record with a saved copy |
| `point` | One statement in your words |
| `quote` | For a computed point (below), the query's result as text, written by the tool. Otherwise 12 to 600 characters copied from the saved copy; checked word for word on every `tools/check.sh` (spacing, line breaks, table-cell bars, hyphens within a word or at a line end, invisible joiners, and the style of quotation mark aside) |
| `kind` | `finding`, `number`, `date`, `definition`, `quotation`, `recommendation`, `limitation` |
| `date` | Optional: when the thing described happened (`YYYY`, `YYYY-MM` or `YYYY-MM-DD`), not when the source was published. Feeds `tools/q timeline` and `index/timeline.md` |
| `status` | `extracted`, `checked` or `rejected` (a checker's `returned` is not a status: the point stays `extracted` and carries the log row in `returned`) |
| `extracted_by`, `checked_by` | Who wrote it and who checked it; they must differ |
| `check`, `path`, `where`, `added` | Verification-log row; the file the quote was found in; its section heading or `Page N`; date |
| `returned` | Log row of a checker's `review --status returned`, until the point is reworded or reviewed again; `tools/q changes` lists these |
| `gone_from`, `gone_on`, `historical` | Set by `recheck` when the newest copy lacks the quote; the reason a point is kept regardless |

What the quote check does and does not show: the words are in the copy, so the point cannot cite a source that never said them, and a copy that later changes is flagged. It does not show the point reads the words correctly; that is what `checked` means.

Extract for the sources a round's findings rest on, not for every source in the archive.

Choose a quote that carries the whole claim. A list item or table cell often depends on a lead-in sentence ("X is not cached when:"); quote the lead-in as a second point, or pick a passage that states the claim in full. Before wording a point, look for an exception or limit stated elsewhere in the source (a later section of exceptions, a definitions clause): a point that leaves it out will be returned. `points.py add` notes any figure in the point that its quote lacks.

### Stale points

Pages change. `tools/recapture.py` keeps a new copy when a page's text differs from the newest copy held, then tests each of the source's points against it (`tools/points.py recheck` does the same without fetching). A point whose quotation is gone is stale: `gone_from` names the copy, `gone_on` the date. Stale points do not fail `tools/check.sh`, because the earlier copy still holds the quote; the summary line counts them, briefs flag them, and `tools/q facts --stale` lists facts promoted from them.

| Situation | Command | Effect |
|---|---|---|
| The page says it in other words | `points.py requote <id> --quote "..."` | New quote, tested against the newest copy; status returns to `extracted` |
| A computed point's query was wrong (a checker returned it) | `points.py requery <id> --sql "..." [--point "..."]` | New query and result; only while unchecked and with no fact resting on it |
| A computed point's query gives another result on the newer copy | `points.py recompute <id> [--point "..."]` | New result; status returns to `extracted` |
| The page dropped it; the point records what it used to say | `points.py keep <id> --reason "..."` | Marked `historical`; no longer counted as stale |
| It is no longer true or useful | `points.py review <id> --status rejected --by <name>` | Leaves briefs and search |

### Computed points

A figure worked out from a saved data file is a point whose evidence is a query (`tools/points.py compute`; explore first with `tools/q data <id>`). It carries a `compute` field and, when stale, `now`.

| `compute` key | Content |
|---|---|
| `inputs` | The files queried: table name, path, SHA-256 and row count when recorded, `at` (the dot path to the rows in a JSON file, or the sheet of a workbook) and `header_row` (a workbook's row of column names, when not the first) |
| `sql` | One `SELECT` over those tables |
| `columns`, `result` | What it returned; `quote` holds the same as text, such as `share = 44.7` |
| `check_sql` | The checker's own query, added by `review --status checked --sql` |

- **Loading (`tools/tables.py`):** CSV, TSV, JSON (an array of objects, or one object as one row), JSONL and XLSX (one sheet, named with `--at`; `--header-row` when the column names are not on row 1; values are what the file stores, so a date is Excel's serial number, a percentage its fraction and a formula its last saved result; `.xls`, `.xlsb` and protected workbooks are not read). A CSV cell is a number only when written as a plain number with no leading zero; `075`, `1,200` and `12%` stay text and an empty cell is NULL. JSON values keep their types; nested values are JSON text for `json_extract` and `json_each`. Column names have every character other than letters, digits and `_` replaced by `_` (`tools/q data` prints them), and one that starts with a digit is written in double quotes (`SELECT "2023" FROM t`); an empty cell, a JSON null and a missing key are all NULL. A CSV cell written `250.00` is the number 250; a file that is not valid UTF-8 is read as Windows-1252 and the listing says so; a JSON object that repeats a key is refused. Tables are cached in `data/cache/tables/` by file hash.
- **Another source's file:** `--table name=@other-source-id/<file>` adds a file of another source to the query, for a measurement repeated into separate datasets. The point belongs to the source it is recorded on, and at least one table must be that source's own. The other file is named by its path and hash: the check fails if it changes, and it does not move to a later copy when that source is fetched again. Say in the statement which runs are compared.
- **Queries:** read-only, over the source's own files (and any named with `@`), with arithmetic, text, aggregate, window and JSON functions. No clock, no random numbers; stopped after a fixed amount of work (a count of SQLite's steps, so the same on every run), with memory capped. A query cannot read a single value longer than 10 MB: when that value is a list inside a JSON file, load its rows with `--at`. `round(x, -3)` does not round to thousands in SQLite: write `round(x / 1000.0) * 1000`. A result has at most 20 rows, 8 columns and 600 characters, at least one row and no NULL; more than one row needs `ORDER BY`.
- **Statement:** it says what each figure is a count or share of, as the data defines it (a total in a file may leave rows out: a top-20 list, a filtered report). Every number in it must be in the result, in what the query filters on (`status = 403`, `2019 <= year`, an `IN` list, `BETWEEN`, a quoted string or date), in a quoted column name (`"2023"`), be a year in the data file's name (`NST-EST2024-POP.xlsx`) or be the point's date. A date the query filters on or `--date` gives may be written out (19 November 2026). The day an input copy was fetched may be given as a whole date, never as a bare year or month, and not for a copy a person attached by hand. A number the query only calculates with (`100.0 * x`, `round(x, 1)`, `LIMIT 20`) is not evidence. Ordinals, words that mix letters and digits (an award id) and references such as Section 508 are not tested. Every result column needs a name (`AS share`).
- **Check (fails):** `tools/check.sh` re-runs the query, and the checker's, on the files as they are; a result that differs from the record fails. A computed point marked `checked` without a second query fails. A result that v0.3.0 recorded at nine significant digits still reproduces while its file is the one it was recorded from.
- **Independent check:** the checker's query must return every figure the point records, in the same number of rows, and may not be the same text. `tools/q points --blind <id>` and the database hide the query until the point is checked; `data/points.jsonl` does not, so a checking agent is told not to open it.
- **Stale:** when the source has a later copy of the file, `recheck` runs the query on it; a different result is recorded in `now`. Settle with `points.py recompute <id> [--point "..."]` (adopts the result; status returns to `extracted`), `keep` or `review --status rejected`. Own datasets are not refetched by `recapture.py`, and a source with several saved files is refetched one named file at a time (`--file`; the new copy's capture names that file in `of`, and only points that read it are tested) unless an address is remembered for a file, in which case a plain or batch run fetches it too and its points can go stale; a measurement repeated into a new dataset is recorded as a new point with `compute <new-id> --like <point-id>`, which runs the earlier point's query on the new file (without `--point` it prints the result and records nothing). Two saved copies of one source's file may be queried together (`--table a=<older> --table b=<newer>`), which is how a change between captures is recorded (`tools/q diff` prints the query); two runs held as separate sources are compared with `--table b=@other-source-id/<file>`. A fact resting on such a point names both sources, and the other source cannot be removed while the point reads its file.
- **Changes between copies:** `tools/q diff <id> --key COL` matches rows of two copies by key and counts rows only in the later copy, only in the earlier, and in both with a compared column different. It refuses a key that is empty or repeated. A row is changed when the text of a cell differs, so a number rewritten as text, or a nested value written in another order, counts unless `--compare` leaves that column out. A point that compares two copies does not go stale when a third arrives: it states what happened between those two. A file that carries its own time of generation is stored again at every recapture.
- **What it does not show:** that the query measures what the statement says. Two queries can share a wrong filter or a wrong reading of a column, and a query can return a constant that is in no row. The checker judges that; the tools cannot.

## Topic pages (`topics/<slug>.md`)

The most consolidated layer: what the sources add up to on one subject, in prose. Read order for a person or agent: topic page, then facts, then key points, then source text.

- **Citations:** ids in square brackets after the sentence or paragraph they support: `[f003]`, `[p012]`, `[f003, p012]`; `[q004]` and `[c002]` for gaps and disagreements, `[r001]` for a requirement or commitment. Sources are never cited directly: record a key point and cite that.
- **Check (fails):** a paragraph or list item without a citation; an id that does not exist; a rejected point. Headings, tables, code blocks and HTML comments are exempt, and so is a paragraph containing `<!-- nocite -->`.
- **Warnings (do not fail):** a cited point that is unchecked, stale or in an open conflict; a cited fact that rests on a stale point or is past its recheck date. These say the prose may no longer match the evidence.
- **Why this shape:** a synthesis written from other syntheses drifts from its sources. Here each paragraph points at an item that is itself tied to a quotation in a saved copy, so drift shows up as a warning on the page.

The check proves a paragraph names its evidence, not that the paragraph says what the evidence says. `tools/topics.py show <slug>` prints the page with the cited text for a reader to compare.

## Keeping up with an archive

- `tools/q changes --since YYYY-MM-DD` prints what moved since a date: sources added, pages that changed, points added or gone stale, facts added, questions and conflicts opened and closed, requirements added, marked and due within 30 days, and facts due a recheck. It reads the dates the records carry, so it works on any clone.
- `tools/q edits <id>` compares the extracted text of two saved copies of a page (the two newest, or `--from` and `--to`): paragraphs reworded, with the words that left `[-so-]` and came `{+so+}`, paragraphs removed and added, and a count of each word or phrase replaced. It shows what the text says, not why it changed; a date stamp or a rotating list of headlines shows as a change like any other.
- `tools/q timeline` and `index/timeline.md` list dated key points in order; `--sources` adds publication dates.

## Settings for an archive with its own tools (`archive.json`)

| Key | Effect |
|---|---|
| `extra_fields` | Record keys beyond the standard ones that `check_records.py` accepts; the tools keep them when rewriting a record |
| `index` set to `"custom"` | `build_index.py` writes only `index/open.md`, `index/requirements.md` and `index/timeline.md`; the archive builds `INDEX.md`, its theme pages and `data/sources.csv` itself |
| `facts_sheet` | Path of the generated facts sheet (default `reports/facts-sheet.md`) |
| `parties`, `party_groups` | The parties a requirement may apply to (`[{"code": "A", "name": "Agency A"}]`) and named sets of them (`{"all": ["A", "B"]}`) that `tracker.py add --applies-to` expands. Without `parties`, any name without a comma is accepted. A group may not share a name with a party |
| `synonyms` | Lists of words or phrases the archive's sources use for the same thing, such as `["site", "host", "website"]`. A search or brief for one also matches the others; results are still ordered by the words the question itself used. Add a group when a brief misses a fact you know is there |
| `site_skip`, `lint_skip`, `docs_skip`, `tables` | Pages left out of the site; files left out of the report check; files left out of the link check; CSVs loaded as tables |
| `data_max_mb`, `data_max_rows` | Largest data file `tools/tables.py` loads for `tools/q data` and computed points (defaults 50 and 1,000,000) |

- `templates/facts-sheet.md` may place a section's table under its own prose with a `{{facts:Section name}}` line; sections without one go where `{{facts}}` is.
- A fact's optional `source_text` replaces its generated Source cell, for a link more exact than the record's address.
- A fact that only reports what a source says, where no source is `verified`, needs a `secondary` field giving the reason and a caveat. The sheet and briefs mark it; use it sparingly.
- `tools/check-local.sh`, when present and executable, is run by `tools/check.sh` and must exit 0. `tools/update.py` never replaces it.

## Publishing the site

`python3 -I tools/build_site.py` writes `dist/site/`: the index, reports, topic pages, notes, facts, key points and one page per source, never the saved copies. Notes are published by default; when they are working papers, add `"site_skip": ["notes/*"]` to `archive.json`. Any glob of Markdown files works. The site follows the reader's light or dark setting and fits a phone screen.

## Reading the archive without the tools

- **MCP server.** `python3 -I tools/mcp_server.py` is a read-only server over stdio for agents and apps that cannot run commands. Its tools mirror `tools/q`. It serves both the per-request protocol (revision 2026-07-28) and the earlier handshake (2024-11-05 to 2025-11-25). Register it in an MCP client with the command `python3` and the arguments `-I` and the full path to `tools/mcp_server.py`.
- **Static site.** `python3 -I tools/build_site.py` writes `dist/site/`: the index, facts, key points, topic pages, reports, notes and one page per source, with citations as links. Plain HTML, no JavaScript. Saved copies are left out, so the folder can be published with any static host; a source page shows the record and the short quotations held in key points, and links to the original address. Before publishing, check that the notes and reports hold nothing private (`tools/privacy_scan.py` counts the terms you list).

## Reports and the report check

Reports in `reports/` are written for readers outside the archive. `tools/check_reports.py` reads every report and topic page and fails when a figure or a quotation is not in the facts:

| Checked | Rule |
|---|---|
| Numbers | Two or more digits, any percentage, any decimal. Commas, `%` and ordinal endings are ignored; `2026-11-30` is compared whole |
| Quotations | Double-quoted text of four words and 15 characters or more |
| Where it must appear | In the facts or points the paragraph cites; for an uncited report paragraph, in any fact (statement, caveat, date, or the quotation of a point the fact was promoted from) |
| Exempt | Headings, code, link addresses, ids, document numbers with letters (`M-11-15`), paragraphs containing `<!-- nolint -->`, files matching `archive.json` `lint_skip` |

Limits: a single digit is not checked; a correct number attached to the wrong claim passes; a paraphrased figure ("about half") is not seen. The check removes the easy failures (a number typed from memory, a quotation tidied up) so that review can concentrate on meaning.

## Open questions (`data/questions.jsonl`)

What the archive does not know. Generated view: `index/open.md`.

| Field | Content |
|---|---|
| `id` | `q001`, ... assigned by `tools/questions.py add` |
| `question`, `why` | The question; why it matters to the goal |
| `would_settle` | The evidence that would answer it; required while open |
| `theme`, `source_ids` | Optional theme; records that are leads, not answers |
| `status` | `open`, `answered` or `dropped` |
| `answer`, `fact_ids`, `point_ids` | The answer and what it rests on (a fact or a checked point is required); for a dropped question, the reason |

## Requirements and commitments (`data/requirements.jsonl`)

Who must do what by when, and what the evidence shows each party has done. Generated view: `index/requirements.md`; by party: `tools/q grid`.

| Field | Content |
|---|---|
| `id` | `r001`, ... assigned by `tools/tracker.py add` |
| `kind` | `requirement` (set on others) or `commitment` (one party's own promise: one party, which is also `set_by`) |
| `text`, `point_ids` | The duty in one sentence; the key points that state it |
| `applies_to`, `set_by` | Party codes, from `archive.json` `parties` when the archive lists them; who set it (optional for a requirement) |
| `due`, `due_basis`, `due_note` | `YYYY`, `YYYY-MM` or `YYYY-MM-DD`; `stated` in the source or `computed` from it, with the working |
| `marks` | One per party at most: `party`, `state`, `point_id` (or `searched` for `not-found`), `as_of`, `note` |
| `history`, `was` | Marks that were replaced or removed, and earlier texts (`tracker.py revise`), with the day; both show in `tools/q changes` |
| `status`, `closed_reason` | `open` or `closed` (superseded, withdrawn, finished) |

| State | Means | Rests on |
|---|---|---|
| `met` | The thing itself is held or was measured: the published plan, the file at the required address | A key point from that thing or measurement |
| `claimed` | The party says it has done it | A key point quoting the party |
| `not-met` | Evidence that it has not: the old version is still served, the party says it will be late | A key point |
| `not-found` | Someone looked on `as_of` and did not find it | `searched`: where they looked. Not evidence of absence |
| no evidence | No mark. Worked out, not stored | |

- A mark whose point is not yet checked is a lead and is shown with `?`.
- `due_basis` is `stated` unless `--due-basis computed` is given.
- Parties in `archive.json`: `"parties": [{"code": "EPA", "name": "Environmental Protection Agency"}, {"code": "GSA"}], "party_groups": {"both": ["EPA", "GSA"]}`. Once the list exists, every party of every record must be on it: add the names already in use when you add the list.
- A topic page or report that cites `[r001]` may give the figures and dates in the record's text, its due date, the points that state it and the points behind its marks.
- Overdue is worked out on the day it is read: the record is open, the last day `due` covers has passed, and the party's mark is neither `met` nor `claimed`. A late `claimed` is not shown as overdue; replace it with `met` or `not-met` when evidence arrives.
- Record a commitment only when the party's own words say it will or intends to do the thing. A budget request, a proposal or an option under study is not one. Word `text` no more strongly than the quotation ("says it intends to").
- A requirement that was replaced is closed with the reason and the new one recorded apart; the points of both can be linked as a conflict (see "A rule that changed between versions").

## Conflicts (`data/conflicts.jsonl`)

Two or more key points that cannot all be right, or that give different figures for the same thing.

| Field | Content |
|---|---|
| `id` | `c001`, ... assigned by `tools/points.py conflict` |
| `point_ids`, `about` | The points; what they disagree on |
| `status` | `open`, `resolved`, or `not-a-conflict` (the points differ only in date, scope, definition or wording) |
| `resolution` | Which reading holds and why; required once closed |
| `resolved_by` | Who decided (`resolve --by`). `points.py check` lists as a warning a conflict closed by the extractor of one of its points, until a second reader closes it again |

While a conflict is open, briefs mark its points `DISPUTED` and no fact may be promoted from them. Look for conflicts whenever two sources give a number, date or definition for the same thing.

**A rule that changed between versions** (a revised standard, an amended law) is recorded the same way: one dated point per version, linked as a conflict, then closed as `resolved` with a resolution that says which version is in force and from when ("Revision 4 replaces revision 3 from 2025-08-01"). Use `--not-a-conflict` when the two never disagreed: the difference is only one of dates, scope, definitions or wording.

## Facts (`data/facts.jsonl`)

| Field | Content |
|---|---|
| `id` | `f001`, `f002`, ... |
| `section` | Heading on the facts sheet |
| `fact` | One checkable statement, quotations exact |
| `as_of` | The date or version the statement holds for |
| `source_ids` | Record ids; at least one must be `verified` and not of a weak type |
| `caveat` | What the fact does not show |
| `check` | Verification-log row, as `notes/<file>.md #<n>` |
| `added` | Date recorded; set by `tools/facts.py add`. Feeds `tools/q changes` |
| `point_ids` | Optional: the checked points this fact was promoted from; none may be in an open conflict |
| `superseded_by` | The fact that gives the later state of the same thing; set by `tools/facts.py supersede`. The fact still holds for its date. Pages that cite it without the newer fact are listed as warnings |
| `was` | Earlier wordings (`fact`, `caveat`, `as_of` as they were) with the day each was `replaced`; set by `tools/facts.py revise` |
| `fast_changing`, `recheck_by` | `true` and a date for facts that go stale |

## Verification logs (`notes/verification-<round>.md`)

One table; the first column is the row number that `check` cites. `tools/points.py review --log` appends rows in this format, in the order points are reviewed; the fourth column is the point's quote, in quotation marks, unless the checker gives what they read with `--saw "..."`, which is written as given. A row for a point that was returned earlier names that row. Rows for claims that are not points are written by hand.

```markdown
| # | Claim | Source id | What the saved copy says | Result |
|---|---|---|---|---|
| 1 | The claim as the note states it | source-id | The words or figure found in the copy | confirmed |
```

Results: `confirmed`, `corrected` (say how), `not supported`, and `returned for rewording: <why>` (written by `review --status returned`; the recheck after the rewording is a later row for the same point). For a computed point the fourth column holds the result and the checker's query.

## Coded datasets

A count of readings ("12 of 40 texts prohibit X") rests on someone's reading of each text. A coded dataset (`tools/coding.py`; `sources/own--coding-<name>/`) makes the readings checkable:

| File | Content |
|---|---|
| `codebook.csv` | `column`, `code`, `definition`: every code a coder may give, written before coding; a definition is fixed once coding begins, though a new code may still be added |
| `items.csv` | `item`, `label`, `source_id`, `where`: what is coded and how a coder reads it |
| `codes-<coder>.csv` | One coder's code for each item and column, with a `note`; fixed once the coders are compared |
| `sample.csv` | The items drawn for the second coder, when not all are coded twice |
| `agreement.csv` | Per column: `items` both coded, `agree`, `percent`, `kappa` (Cohen's; empty when both coders gave one code throughout) |
| `disagreements.csv` | Each difference, with `settled`, `settled_by` and `reason` |
| `coded.csv` | The result: one row per item, with `basis` `agreed`, `settled` or `single` |

Each coder works from `coding.py sheet` alone. `coding.py check` (part of `tools/check.sh`) fails when a code is not in the codebook, or when `agreement.csv`, `disagreements.csv` or `coded.csv` is not what the coders' files give. Counts and agreement figures enter the archive as computed points over these files. Two agents of the same model are two coders only in a weak sense: say who coded in the README, and report the agreement beside any count.

## Facts audits

An audit (`tools/audit.py`; `sources/own--audit-<name>/`) rereads facts against the saved copies. `facts.csv` holds each audited fact as worded that day; `verdicts.csv` holds one row per fact and auditor: `verdict` (`ok`, `minor`, `major`), `finding`, `saw`, `note`, `date`. An auditor may not be the extractor or checker of a point the fact rests on, and works from `audit.py sheet`, which withholds the points' wording and the earlier checks. A finding is a lead until the fact's author confirms it against the copy. Counts from `verdicts.csv` are computed points. `audit.py check` is part of `tools/check.sh`.

## Absences

"None found" is evidence only of a search. A search log (`tools/search_log.py`; `sources/own--search-<name>/`) holds one row per search: `date`, `where`, `query`, `url`, `results` (hits listed), `relevant` (hits that were what the question asks for), `saved_file` (the results page, fetched once or saved by hand) and `note`. The counts are what a reader saw: for a fetched or saved page they are filled in after reading it (`search_log.py set`), and a log with counts missing cannot be recorded. A fetch that was refused writes no row unless the counts were seen another way, since a page nobody saw is not a search that found nothing. Recorded as an own dataset, it supports a computed point such as "3 searches listed 0 relevant results", which a second reader checks with their own query. The point names the places and words; it never says the thing does not exist. A requirement's `not-found` mark (`searched`) is the same idea for one party and one duty.

## Text extraction and search

- **HTML:** scripts, navigation, sidebars, buttons, headers and footers outside the main content, and elements with well-known furniture class names (banners, breadcrumbs, skip links, wiki menus) are dropped. When a page has a `<main>` or `<article>` with real content, only that is kept. Headings become section headings; a table row stays on one line with ` | ` between cells. A page that comes out nearly empty keeps everything.
- **Page metadata and page data:** two sections may follow a page's text. `Page metadata` holds the dates in its `<meta>` tags and JSON-LD (published, modified) and the JSON-LD author and publisher when the text lacks them: a date there is the publisher's own statement, quotable like any other words on the page. `Page data` appears only on a page with under 3,000 characters of text whose inline scripts hold 150 or more text values of six words or more (a table or article drawn by script from data in the page): each quoted `key: value` pair or `x.key = "value"` assignment that reads as text, is a short code holding a digit or is a date, in the order written; a `new Date(milliseconds)` value is given as its UTC date, and a list of strings as one line. A blank line parts records: where the variable assigned to changes, or, in data written without assignments, where a key comes round again. Numbers written without quotes, and the nesting of the data, are not kept. A metadata date is the page's own statement and can be the time the page was generated, or a creation date years older than the content: read it against the visible text before using it; read `tools/q text <id> --section "Page data" --grep "..."`.
- **Character sets:** a page is decoded by its byte-order mark, the charset in its saved response headers or `<meta>` tag, then UTF-8, then Windows-1252.
- **Long files:** search and `tools/q text` see the first 4,000,000 characters of a file; quotes are checked against all of it. `tools/add_source.py` warns when a copy is longer.
- **Other text formats:** `.txt`, `.md`, `.rst`, `.csv`, `.tsv`, `.yaml`, `.yml`, `.toml`, `.ini`, `.log`, `.patch` and `.diff` are indexed as they are, and `.json` is laid out one value per line first, so a quote from it is found whatever its spacing (`.jsonl` is loaded as a table by `tools/q data` but is not searched as text; an `.xlsx` workbook is both a table and text, a heading per sheet and a line per row, and a `.docx` is read as paragraphs, headings and table rows; an old-format `.doc` has text only where the machine has a converter, macOS `textutil`); `.xml` has its tags removed, and a feed (RSS or Atom) is split into one section per item, under the item's title.
- **Check the result.** `tools/add_source.py` reports `text_chars` and warns when a large page yields almost no text; `tools/q stats` counts such files (`saved_files_little_text`). Both also report a page whose extracted text leaves out 1,000 or more characters of long paragraphs (`saved_files_text_left_out`, listed in `text_left_out_files`): usually a comment thread or an "about" box, sometimes the article itself. Pages drawn by scripts need a copy saved from a browser.
- **PDF:** each page is a section named `Page N`, counting the pages of the file; the number printed on a page is often different. Words hyphenated across a line stay as printed, and are also indexed joined. A short line that opens or closes most pages (a running header, a page number) is dropped. A page's own text gives a table's cells in the order the file stores them, often column by column or interleaved; when `pdftotext` gives word positions, a section `Page N tables, row by row` after the page holds each table row on one line with ` | ` between cells (`tools/pdf_tables.py`), and either section can be quoted. Only tables of three rows or more whose rows can be told apart are given, each page on its own; without such a section (also with the Swift extractor, and for scanned pages), check the pairing of a label with its value in the PDF.
- **Saved files:** each fetched copy is `page.<ext>` plus `page.hdr`, the response headers with cookies removed; both are counted in the capture manifest.
- **Index:** text is split by section, and every chunk is indexed with its source's title, publisher, date and summary, so a search can match what a passage is from as well as what it says.
- **Measure before changing.** `queries/eval.jsonl` holds questions with the ids that should come back (`{"q": "...", "expect": ["source-id"], "kind": "source-copy"}`; an empty `expect` means nothing should match). `python3 -I tools/eval_search.py` prints the misses and a score; `tools/check.sh` shows the score. Raise `VERSION` in `tools/extract_text.py` when extraction changes, so cached text is rebuilt.
- A quote in `data/points.jsonl` is tested against the extracted text, so a change to extraction can orphan a point; `tools/check.sh` reports it.

## Own measurements

Data the archive produces itself (a scan, a count, an API pull):

- Put the files in `sources/own--<name>/` with a `README.md` stating the method, date, client or User-Agent sent, and limits. These directories are kept in git. Another folder name directly under `sources/` works too (a dated scan filed under its theme, say); `add_source.py` then names the `.gitignore` line that keeps it in git.
- Record it: `python3 -I tools/add_source.py --own sources/own--<name>/ --title "..." --theme "<theme name>" --type <type>`. The record's address is the folder, its flag is `own-measurement` and its origin is `own`.
- To query a CSV as a table in the database, add `{"name": "table_name", "glob": "sources/own--*/results.csv"}` to `archive.json` `tables`. A figure a report will cite is recorded as a computed point instead (above), so the check re-runs it.

## Origins

An origin in `archive.json` may list `except_suffixes`: hosts under its suffixes that publish other people's documents (a comment docket, a paper index), which then count as third-party.


`archive.json` `origins` labels a source by host suffix (for example `government` for `.gov`). Everything else is `third-party`; own measurements are `own`. Use `--origin` in searches to limit results to text you are free to quote at length.
