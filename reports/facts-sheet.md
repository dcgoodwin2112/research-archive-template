# Verified facts sheet: Plain language in US government (example)

Every number, date and quotation used in a report must be on this sheet, with its caveat. Each fact was checked
against a saved copy by a reader who did not write the claim; the Check column names the row of the verification
log that records the check. Facts marked ⟳ change quickly: recheck them by the date shown before quoting.
Generated from `data/facts.jsonl` by `tools/facts.py`; edit the records, not this page.

## The law

| Fact | As of | Source | Caveat | Check | Recheck by |
|---|---|---|---|---|---|
| The Plain Writing Act of 2010 is Public Law 111-274, approved on 13 October 2010. | Enacted text | [Plain Writing Act of 2010 (Public Law 111-274)](https://www.govinfo.gov/content/pkg/PLAW-111publ274/html/PLAW-111publ274.htm) |  | notes/verification-2026-11.md #1 |  |
| The Act defines plain writing as writing that is "clear, concise, well-organized, and follows other best practices appropriate to the subject or field and intended audience". | Enacted text | [Plain Writing Act of 2010 (Public Law 111-274)](https://www.govinfo.gov/content/pkg/PLAW-111publ274/html/PLAW-111publ274.htm) | The OMB memo paraphrases this as "consistent with other best practices"; quote the Act | notes/verification-2026-11.md #2 |  |
| A covered document does not include a regulation, and the Act allows no judicial review of compliance. | Enacted text | [Plain Writing Act of 2010 (Public Law 111-274)](https://www.govinfo.gov/content/pkg/PLAW-111publ274/html/PLAW-111publ274.htm) | Sections 3(2)(C) and 6(a); other laws or orders may still require clear regulations | notes/verification-2026-11.md #3 |  |

## Implementation

| Fact | As of | Source | Caveat | Check | Recheck by |
|---|---|---|---|---|---|
| OMB set 13 October 2011 as the date from which agencies must write all new or substantially revised covered documents in plain writing. | 13 April 2011 | [M-11-15: Final Guidance on Implementing the Plain Writing Act of 2010](https://obamawhitehouse.archives.gov/sites/default/files/omb/memoranda/2011/m11-15.pdf); [Plain Writing Act of 2010 (Public Law 111-274)](https://www.govinfo.gov/content/pkg/PLAW-111publ274/html/PLAW-111publ274.htm) | The Act states the deadline as one year after enactment; the calendar date is OMB's | notes/verification-2026-11.md #4 |  |
| ⟳ Digital.gov publishes a four-part plain language guide series adapted from PlainLanguage.gov. | 30 November 2026 | [Plain language guide series](https://digital.gov/guides/plain-language) | Landing page only; a web page can change, so recheck before quoting | notes/verification-2026-11.md #5 | 2027-05-30 |

## Do not quote

Claims that look supported but are not, one bullet each. `tools/q sql "SELECT text FROM do_not_quote"` lists them.

- "The Plain Writing Act applies to regulations." The Act's definition of a covered document excludes regulations (fact f003).
- Any statement about what the PlainLanguage.gov repository contains. It was not opened; the record is `secondary`.
