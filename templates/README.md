# {{name}}

{{topic}}

Purpose and scope: `GOAL.md`. Method and file formats: `METHOD.md`. Instructions for AI agents: `AGENTS.md`.

## Read

```bash
tools/q brief "your question"
```

```bash
tools/q changes --since 2026-01-01
```

- A number to quote: `reports/facts-sheet.md`.
- What is not known, and where sources disagree: `index/open.md`.
- Sources by theme: `INDEX.md`. Syntheses: `topics/`. Timeline: `index/timeline.md`.
- A website of all of it: `python3 -I tools/build_site.py`, then open `dist/site/index.html`.

## Add

```bash
python3 -I tools/add_source.py <url> --theme "<theme name>" --type <type>
```

```bash
python3 -I tools/points.py add <source-id> --point "One statement." --quote "exact words from the copy"
```

```bash
tools/check.sh
```

The full sequence (review, key points, independent check, facts, topic pages, reports) is in `AGENTS.md` and `METHOD.md`.

## Requirements

Python 3.9 or later, `curl` and `git`; `pdftotext` or macOS Swift for PDF text.

Saved copies under `sources/` are git-ignored and stay under their owners' terms. Built from the research archive template.
