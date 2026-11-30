-- Sources with no saved copy, and why
SELECT id, title, link_only_reason, url FROM sources WHERE archived = 0 ORDER BY id;
