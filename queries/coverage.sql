-- Sources per primary theme and verification level
SELECT primary_theme AS theme, verification, count(*) AS sources FROM sources GROUP BY 1, 2 ORDER BY 1, 3 DESC;
