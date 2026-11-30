# Verified facts sheet: {{name}}

Every number, date and quotation used in a report must be on this sheet, with its caveat. Each fact was checked
against a saved copy by a reader who did not write the claim; the Check column names the row of the verification
log that records the check. Facts marked ⟳ change quickly: recheck them by the date shown before quoting.
Generated from `data/facts.jsonl` by `tools/facts.py`; edit the records, not this page.

{{facts}}

## Do not quote

Claims that look supported but are not, one bullet each. `tools/q sql "SELECT text FROM do_not_quote"` lists them.

- "The Plain Writing Act applies to regulations." The Act's definition of a covered document excludes regulations (fact f003).
- Any statement about what the PlainLanguage.gov repository contains. It was not opened; the record is `secondary`.
