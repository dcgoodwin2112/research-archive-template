# Method

How research is done in this archive and what each file holds. Tooling: `README.md`. Agent rules: `AGENTS.md`.

## Research rounds

Work proceeds in rounds. Each round has one question, one batch name and one or more notes files.

1. **Scope.** Write the question and what is out of scope in `GOAL.md` or at the top of the round's note.
2. **Collect.** Add each source with `tools/add_source.py --batch <round>`. A page that refuses the request becomes a link-only record with the reason; see "Refused pages".
3. **Read and record.** Read each saved copy (`tools/q text <id>`). Update its record with `tools/review.py`: a summary of what it says, a credibility note (who wrote it, why it can or cannot be trusted, what was not read), dates, and `verification`.
4. **Note.** Write `notes/<round>-<subject>.md`: numbered findings, each naming its source ids, then gaps.
5. **Verify.** A different reader, human or agent, without the note author's context, rereads each claim in the saved copy and writes a verification log.
6. **Promote.** Claims that pass become facts in `data/facts.jsonl`, with caveats. Claims that fail go to the sheet's "Do not quote" list when they are tempting.
7. **Write.** Reports in `reports/` take numbers, dates and quotations only from the facts sheet.
8. **Maintain.** Recheck fast-changing facts by their date (`tools/q facts --stale`); recapture pages that matter (`tools/recapture.py`).

Step 5 is the step most often skipped and the one that catches the most errors: wrong dates, paraphrases presented as quotations, and claims taken from a search snippet.

## Verification levels

| Level | Meaning | Supports a fact |
|---|---|---|
| `verified` | The saved copy, or the primary page when no copy could be saved, was read and the record matches it | Yes |
| `secondary` | Known only through another source's account of it | No |
| `snippet` | Seen only as a search-result snippet or title | No |
| `unreviewed` | Added, not yet read | No |

`verified` describes the record, not the source: it says the record matches the copy, not that the source is right. Reliability is carried by `type` and the credibility note. Types listed in `archive.json` `weak_types` (by default `reference`, for encyclopedias and similar) are useful for leads but cannot be a fact's only verified support.

## Refused pages

Many sites refuse automated requests. The tools make one request and stop; they do not change User-Agent, retry or use another route. For a source that matters:

1. A person opens the page in their own browser and saves it (HTML or PDF).
2. `python3 -I tools/review.py <id> --attach <file>` stores it for a link-only record; `add_source.py <url> --from-file <file>` creates the record and stores it in one step.
3. The capture is marked "saved by hand", so readers know the tool did not fetch it.

## Source records (`data/sources.jsonl`)

One JSON object per line. `tools/check_records.py` validates against `archive.json`. Edit with `tools/review.py` or by hand.

| Field | Required | Content |
|---|---|---|
| `id` | yes | Lower-case letters, digits, dots, hyphens; never reused. Generated from the URL unless `--id` is given |
| `title`, `url`, `publisher` | yes | As the source states them |
| `date` | yes | Free text, for example `2026-03-04` or `undated; retrieved 2026-11-30` |
| `sort_date` | yes | `YYYY-MM-DD`, `00` for an unknown month or day, or empty |
| `type` | yes | One of `archive.json` `types` |
| `verification` | yes | A level from the table above |
| `themes` | yes | Names from `archive.json` `themes`; the first is primary |
| `added` | yes | Date the record was created |
| `credibility_note`, `summary` | yes | Written after reading |
| `local` | one of these two | List of `{"path": "sources/<dir>/<file>"}`; a path ending `/` covers a directory |
| `link_only_reason` | one of these two | Why no copy was saved |
| `other_urls`, `flags`, `batch`, `checked`, `modified`, `captures` | no | Extra links; flags from `archive.json`; round name; last verified; page's last-change date; dated copies with hashes |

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
| `fast_changing`, `recheck_by` | `true` and a date for facts that go stale |

## Verification logs (`notes/verification-<date>.md`)

One table; the first column is the row number that `check` cites.

```markdown
| # | Claim | Source id | What the saved copy says | Result |
|---|---|---|---|---|
| 1 | The claim as the note states it | source-id | The words or figure found in the copy | confirmed |
```

Results: `confirmed`, `corrected` (say how), `not supported`.

## Own measurements

Data the archive produces itself (a scan, a count, an API pull):

- Put the files in `sources/own--<name>/` with a `README.md` stating the method, date, client or User-Agent sent, and limits. These directories are kept in git.
- Add a record by hand with `"flags": ["own-measurement"]`, `local` pointing at the directory and `url` set to what was measured.
- To query a CSV as a table, add `{"name": "table_name", "glob": "sources/own--*/results.csv"}` to `archive.json` `tables`.

## Origins

`archive.json` `origins` labels a source by host suffix (for example `government` for `.gov`). Everything else is `third-party`; own measurements are `own`. Use `--origin` in searches to limit results to text you are free to quote at length.
