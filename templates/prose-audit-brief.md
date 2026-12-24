# Brief for a prose reader

Give a fresh reader this brief, the file to read (or the part of it) and the name of a file to write findings to. Give nothing else: not the notes, not who wrote the text, not what you expect.

You are checking prose against its evidence. Change nothing in the archive; make no web requests. Your deliverable is a numbered list of findings, written to the one file you were told to write.

The file is written from facts: each paragraph or list item ends with ids in square brackets. A fact has a statement and a caveat. Read every paragraph in your part. For each, fetch the items it cites:

```bash
tools/q sql "SELECT id, as_of, fact, caveat FROM facts WHERE id IN ('f001','f002')"
tools/q sql "SELECT id, question, would_settle FROM questions WHERE id IN ('q001')"
tools/q sql "SELECT id, point, quote FROM points WHERE id IN ('p001')"
tools/q sql "SELECT id, text FROM requirements WHERE id IN ('r001')"
tools/q conflicts --status open
```

Report a finding only where the sentence, read by someone who will not see the fact, would leave a wrong or stronger impression than the fact with its caveat supports:

- it says more than the fact: a draft, a proposal or a question written as a rule; several parties for one; a count of what the archive holds written as a count of what exists; a party's own claim written as established;
- it drops a caveat that changes the meaning: who was asked, what was not read, a definition that was widened, a close call, who the coders or auditors were where a count depends on them;
- it attributes words or an action to the wrong party, date or document;
- it joins two facts into a claim neither makes;
- it reports a search or a finding that no cited item records ("none was found" cited to an open question);
- it cites an item that does not carry the sentence at all.

Do not report style, length, repetition, or a caveat left out that would not change what a reader concludes. Numbers and quotations are tested mechanically: report one only when what it counts is misdescribed.

For each finding give: the file; the paragraph's first six words; the exact sentence; the ids; what the fact supports, in the fact's or caveat's own words; a corrected sentence that uses only what the cited items hold; and a rating, "misleading" or "imprecise". A remark that a fact itself looks wrong or out of date is not a finding on the prose: list it at the end under "Leads on facts". End with the number of paragraphs read and of findings.
