-- 36: Grid Intel, the market data engine (../grid-intel), as one registry source (adapter 'grid_intel').
--   market_series gets the provider 'gridintel'; the adapter adds the configured series when it first runs
--   (it runs only once the source is approved).
--   change rule 'gridintel_event': Grid Intel's own anomaly events (serious -> notable, critical -> major).
--   Watches that already follow live price events also get the new rule.

ALTER TABLE market_series DROP CONSTRAINT IF EXISTS market_series_provider_check;
ALTER TABLE market_series ADD CONSTRAINT market_series_provider_check
    CHECK (provider IN ('elia', 'entsoe', 'worldbank', 'gridintel'));

INSERT INTO change_rules (name, params, description) VALUES
 ('gridintel_event', '{"min_severity":"notable","max_age_days":30}',
  'An anomaly event found by Grid Intel''s rules (day-ahead price, imbalance, forecast misses, forced outages); '
  'serious events are notable, critical events major.')
ON CONFLICT (name) DO NOTHING;

UPDATE watches SET rules = array_append(rules, 'gridintel_event')
WHERE rules && ARRAY['price_spike', 'imbalance_extreme'] AND NOT 'gridintel_event' = ANY(rules);

-- Grid Intel also has hourly series (outages per zone, neighbours' generation) and 4-hour blocks (FCR auctions).
ALTER TABLE market_series DROP CONSTRAINT IF EXISTS market_series_frequency_check;
ALTER TABLE market_series ADD CONSTRAINT market_series_frequency_check
    CHECK (frequency IN ('quarter_hour', 'half_hour', 'hour', 'four_hour', 'day', 'month'));

-- Same view as in 31; only "complete" now depends on the series' frequency (96, 24 or 6 values a day).
CREATE OR REPLACE VIEW market_daily_stats AS
    WITH latest AS (
        SELECT DISTINCT ON (c.predicate, c.happened_at) c.id, c.predicate, c.happened_at, c.value_num, c.source_id
        FROM approved_claims c
        WHERE c.predicate IN (SELECT predicate FROM market_series WHERE status = 'active' AND frequency <> 'month')
          AND c.value_num IS NOT NULL
        ORDER BY c.predicate, c.happened_at, c.learned_at DESC, c.id DESC)
    SELECT m.key AS series, (l.happened_at AT TIME ZONE 'UTC')::date AS day, m.unit, count(*) AS points,
           min(l.value_num) AS min, max(l.value_num) AS max, round(avg(l.value_num), 2) AS mean,
           round(stddev_samp(l.value_num), 2) AS stddev,
           round(percentile_cont(0.05) WITHIN GROUP (ORDER BY l.value_num)::numeric, 2) AS p05,
           round(percentile_cont(0.25) WITHIN GROUP (ORDER BY l.value_num)::numeric, 2) AS p25,
           round(percentile_cont(0.50) WITHIN GROUP (ORDER BY l.value_num)::numeric, 2) AS p50,
           round(percentile_cont(0.75) WITHIN GROUP (ORDER BY l.value_num)::numeric, 2) AS p75,
           round(percentile_cont(0.95) WITHIN GROUP (ORDER BY l.value_num)::numeric, 2) AS p95,
           (array_agg(l.id ORDER BY l.value_num ASC, l.happened_at))[1] AS min_claim_id,
           (array_agg(l.happened_at ORDER BY l.value_num ASC, l.happened_at))[1] AS min_at,
           (array_agg(l.id ORDER BY l.value_num DESC, l.happened_at))[1] AS max_claim_id,
           (array_agg(l.happened_at ORDER BY l.value_num DESC, l.happened_at))[1] AS max_at,
           array_agg(DISTINCT l.source_id) AS source_ids,
           count(*) >= CASE m.frequency WHEN 'half_hour' THEN 48 WHEN 'hour' THEN 24 WHEN 'four_hour' THEN 6 ELSE 96 END AS complete
    FROM latest l JOIN market_series m ON m.predicate = l.predicate
    GROUP BY m.key, (l.happened_at AT TIME ZONE 'UTC')::date, m.unit, m.frequency;

GRANT SELECT ON market_daily_stats TO market_agent, market_api;
