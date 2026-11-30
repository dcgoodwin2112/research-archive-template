-- Facts whose recheck date has been reached, or that were promoted from a point now gone from its page
SELECT id, recheck_by, fact, as_of FROM facts WHERE (recheck_by <> '' AND recheck_by <= :today)
 OR EXISTS (SELECT 1 FROM fact_points x JOIN points p ON p.id = x.point_id WHERE x.fact_id = facts.id AND p.stale = 1)
 ORDER BY recheck_by;
