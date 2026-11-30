-- Sources added but not yet read, oldest first
SELECT id, added, batch, title, url FROM sources WHERE verification = 'unreviewed' ORDER BY added, id;
