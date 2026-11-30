-- Key points whose quotation is gone from the newest copy of the page, not yet settled
SELECT id, source_id, gone_on, gone_from, point, quote FROM points WHERE stale = 1 ORDER BY gone_on, id;
