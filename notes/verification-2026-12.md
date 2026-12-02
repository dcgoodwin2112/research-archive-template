# Verification log

Independent checks: each claim was reread in the saved copy by a reader who did not write it. Format: `METHOD.md`.

| # | Claim | Source id | What the saved copy says | Result |
|---|---|---|---|---|
| 1 | The Federal Register's search found 649 documents whose text matches the phrase "plain writing act" on 2026-12-02. | federal-register-plain-writing-search | "computed: documents = 649; the checker's own query gave the same: SELECT count AS documents, total_pages, description FROM t" | confirmed (point p011, checked by verifier (independent pass)) |
| 2 | The 20 earliest Federal Register documents matching "plain writing act" are 9 rules, 9 proposed rules and 2 notices, published between 2011-03-21 and 2012-02-17. | federal-register-plain-writing-search | "computed: documents = 20, rules = 9, proposed_rules = 9, notices = 2, earliest = 2011-03-21, latest = 2012-02-17; the checker's own query gave the same: SELECT count(*) AS documents, count(DISTINCT document_number) AS distinct_docs, sum(CASE WHEN type = 'Rule' THEN 1 ELSE 0 END) AS rules, sum(CASE WHEN type = 'Proposed Rule' THEN 1 ELSE 0 END) AS proposed_rules, sum(CASE WHEN type = 'Notice' THEN 1 ELSE 0 END) AS notices, sum(CASE WHEN type NOT IN ('Rule','Proposed Rule','Notice') THEN 1 ELSE 0 END) AS other_types, min(publication_date) AS earliest, max(publication_date) AS latest FROM t" | confirmed (point p012, checked by verifier (independent pass)) |
