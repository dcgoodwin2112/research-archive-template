-- Key points waiting for an independent check
SELECT id, source_id, extracted_by, point, quote FROM points WHERE status = 'extracted' ORDER BY source_id, id;
