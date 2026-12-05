-- What landed from Elia. Run: .\scripts\show_elia.ps1
\pset footer off

\echo '== Sources: one row per fetched day =='
SELECT id, publisher, fetched_at::timestamp(0), left(content_hash, 12) AS hash_prefix,
       length(raw_text) AS raw_bytes, substring(url from '(\d{4}-\d{2}-\d{2})T00') AS day
FROM sources ORDER BY id;

\echo '== claims_as_of(now()): the latest value we know for each fact =='
SELECT predicate, object_value, happened_at, published_at::timestamp(0),
       learned_at::timestamp(0), qualifiers->>'quality_status' AS quality
FROM claims_as_of(now()) ORDER BY predicate;

\echo '== Same question, as of yesterday: we had not ingested anything yet =='
SELECT count(*) AS facts_known FROM claims_as_of(now() - interval '1 day');

\echo '== Daily imbalance price summary, from claims (EUR/MWh) =='
SELECT happened_at::date AS day, count(*) AS quarter_hours,
       round(avg(value_num), 1) AS avg, min(value_num) AS min, max(value_num) AS max
FROM claims WHERE predicate = 'imbalance_price'
GROUP BY 1 ORDER BY 1;

\echo '== Quality status mix =='
SELECT qualifiers->>'quality_status' AS quality, count(*) / 4 AS quarter_hours
FROM claims GROUP BY 1 ORDER BY 2 DESC;
