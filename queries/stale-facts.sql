-- Facts whose recheck date has been reached
SELECT id, recheck_by, fact, as_of FROM facts WHERE recheck_by <> '' AND recheck_by <= :today ORDER BY recheck_by;
