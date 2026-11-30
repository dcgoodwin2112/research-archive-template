-- Verified sources with a saved copy and no key points yet, newest first
SELECT s.id, s.date, s.title FROM sources s WHERE s.verification = 'verified' AND s.archived = 1
 AND NOT EXISTS (SELECT 1 FROM points p WHERE p.source_id = s.id) ORDER BY s.sort_date DESC;
