-- Smoke test for block 1. Runs inside a transaction and ROLLS BACK at the end,
-- so the database stays empty. (Rollback is not a DELETE, so the guard allows it.)
-- Values are made-up demo numbers, not real market data.
\set ON_ERROR_STOP on
\pset footer off
BEGIN;

-- 1) one source
INSERT INTO sources (url, publisher, content_hash, raw_text)
VALUES ('https://example.org/demo-press-release', 'DemoPublisher',
        encode(sha256('demo press release v1'::bytea), 'hex'),
        'Demo: Belgian offshore wind capacity reached 2,000 MW.');

-- 2) claims: an original fact, a later fact, and a correction of the first one.
--    learned_at is set by hand here only to simulate ingesting on different days.
INSERT INTO claims (subject, predicate, object_value, value_num, unit, source_id,
                    happened_at, published_at, learned_at)
SELECT s, p, v, n, u, (SELECT id FROM sources LIMIT 1), h::timestamptz, pub::timestamptz, l::timestamptz
FROM (VALUES
  ('BE offshore wind', 'installed_capacity', '2,000 MW', 2000, 'MW', '2024-01-01', '2024-01-05', '2024-01-06'),
  ('BE offshore wind', 'installed_capacity', '2,100 MW', 2100, 'MW', '2025-01-01', '2025-01-04', '2025-01-05'),
  ('BE offshore wind', 'installed_capacity', '1,990 MW', 1990, 'MW', '2024-01-01', '2024-03-01', '2024-03-02'), -- correction of row 1
  ('BE day-ahead',     'avg_price',          '85 EUR/MWh', 85, 'EUR/MWh', '2024-02-01', '2024-02-02', '2024-02-02')
) AS t(s, p, v, n, u, h, pub, l);

-- 3) one chunk with a fake 1024-dim embedding
INSERT INTO chunks (source_id, text, embedding, published_at)
SELECT id, raw_text,
       (SELECT array_agg(sin(i))::vector(1024) FROM generate_series(1, 1024) i),
       '2024-01-05'
FROM sources LIMIT 1;

\echo
\echo '== All claims (the full, never-edited history) =='
SELECT id, subject, predicate, object_value, happened_at::date, published_at::date, learned_at::date FROM claims ORDER BY id;

\echo '== Latest claim per subject AS OF 2024-02-15 (before the correction arrived) =='
SELECT subject, predicate, object_value, happened_at::date, learned_at::date FROM claims_as_of('2024-02-15');

\echo '== AS OF 2024-06-01 (correction known: 1,990 replaces 2,000) =='
SELECT subject, predicate, object_value, happened_at::date, learned_at::date FROM claims_as_of('2024-06-01');

\echo '== AS OF today =='
SELECT subject, predicate, object_value, happened_at::date, learned_at::date FROM claims_as_of(now());

\echo '== Nearest chunk to a query vector (cosine distance, uses <=>) =='
SELECT c.id, s.publisher, left(c.text, 50) AS text,
       round((c.embedding <=> (SELECT array_agg(sin(i) + 0.01)::vector(1024) FROM generate_series(1,1024) i))::numeric, 6) AS distance
FROM chunks c JOIN sources s ON s.id = c.source_id
ORDER BY distance LIMIT 1;

\echo '== Append-only guard: try UPDATE and DELETE =='
DO $$
BEGIN
  BEGIN UPDATE claims SET value_num = 0;
        RAISE EXCEPTION 'FAIL: UPDATE was allowed';
  EXCEPTION WHEN raise_exception THEN
        IF SQLERRM LIKE 'FAIL%' THEN RAISE; END IF;
        RAISE NOTICE 'OK, blocked -> %', SQLERRM;
  END;
  BEGIN DELETE FROM claims;
        RAISE EXCEPTION 'FAIL: DELETE was allowed';
  EXCEPTION WHEN raise_exception THEN
        IF SQLERRM LIKE 'FAIL%' THEN RAISE; END IF;
        RAISE NOTICE 'OK, blocked -> %', SQLERRM;
  END;
END $$;

\echo '== Indexes on chunks =='
SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'chunks';

ROLLBACK;
\echo 'SMOKE TEST PASSED (rolled back, database left clean)'
