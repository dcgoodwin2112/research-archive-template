-- Sources per publication month, newest first (undated sources excluded)
SELECT substr(sort_date, 1, 7) AS month, count(*) AS sources FROM sources WHERE sort_date <> '' GROUP BY 1 ORDER BY 1 DESC;
