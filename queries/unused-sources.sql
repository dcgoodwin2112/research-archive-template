-- Verified sources that no fact cites yet
SELECT s.id, s.date, s.title FROM sources s WHERE s.verification = 'verified'
 AND NOT EXISTS (SELECT 1 FROM fact_sources x WHERE x.source_id = s.id) ORDER BY s.sort_date DESC;
