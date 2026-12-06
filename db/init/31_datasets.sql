-- 31: monthly market series from published data tables (first: the World Bank "Pink Sheet"). Plain code, $0.
--   market_series gets a provider 'worldbank', a frequency, and the status 'waiting_for_approval' (the source is
--   proposed; Domen approves it). Monthly values are claims like any other, so citations and corrections work.
--   market_monthly_stats  per series and month: value, change vs the month before and vs a year before,
--                         and the 12-month range
--   market_flags          gets monthly flags: high_anomaly / low_anomaly (vs the 24 months before) and big_move
--                         (a large change vs the month before). `day` is the first day of the month.

ALTER TABLE market_series ADD COLUMN IF NOT EXISTS frequency text NOT NULL DEFAULT 'quarter_hour';
ALTER TABLE market_series DROP CONSTRAINT IF EXISTS market_series_frequency_check;
ALTER TABLE market_series ADD CONSTRAINT market_series_frequency_check
    CHECK (frequency IN ('quarter_hour', 'hour', 'day', 'month'));
ALTER TABLE market_series DROP CONSTRAINT IF EXISTS market_series_provider_check;
ALTER TABLE market_series ADD CONSTRAINT market_series_provider_check
    CHECK (provider IN ('elia', 'entsoe', 'worldbank'));
ALTER TABLE market_series DROP CONSTRAINT IF EXISTS market_series_status_check;
ALTER TABLE market_series ADD CONSTRAINT market_series_status_check
    CHECK (status IN ('active', 'needs_source', 'waiting_for_token', 'waiting_for_approval'));

ALTER TABLE market_flags DROP CONSTRAINT IF EXISTS market_flags_flag_check;
ALTER TABLE market_flags ADD CONSTRAINT market_flags_flag_check
    CHECK (flag IN ('high_anomaly', 'low_anomaly', 'volatile', 'calm', 'long', 'short', 'big_move'));

INSERT INTO market_series (key, name, description, provider, dataset, predicate, unit, status, status_note,
                           products, topic_key, frequency) VALUES
 ('wb_natural_gas_europe', 'Natural gas, Europe (World Bank)',
  'Monthly average European natural gas price (TTF), World Bank Pink Sheet', 'worldbank', 'CMO monthly prices',
  'wb_natural_gas_europe', 'USD/mmbtu', 'waiting_for_approval',
  'The World Bank Pink Sheet source is proposed; it is collected once Domen approves it.', '{}', NULL, 'month'),
 ('wb_lng_japan', 'LNG, Japan (World Bank)', 'Monthly average liquefied natural gas import price, Japan',
  'worldbank', 'CMO monthly prices', 'wb_lng_japan', 'USD/mmbtu', 'waiting_for_approval',
  'The World Bank Pink Sheet source is proposed; it is collected once Domen approves it.', '{}', NULL, 'month'),
 ('wb_natural_gas_us', 'Natural gas, US (World Bank)', 'Monthly average US natural gas price (Henry Hub)',
  'worldbank', 'CMO monthly prices', 'wb_natural_gas_us', 'USD/mmbtu', 'waiting_for_approval',
  'The World Bank Pink Sheet source is proposed; it is collected once Domen approves it.', '{}', NULL, 'month'),
 ('wb_coal_australia', 'Coal, Australian (World Bank)', 'Monthly average thermal coal price, Australia (Newcastle)',
  'worldbank', 'CMO monthly prices', 'wb_coal_australia', 'USD/t', 'waiting_for_approval',
  'The World Bank Pink Sheet source is proposed; it is collected once Domen approves it.', '{}', NULL, 'month'),
 ('wb_coal_south_africa', 'Coal, South African (World Bank)', 'Monthly average thermal coal price, South Africa',
  'worldbank', 'CMO monthly prices', 'wb_coal_south_africa', 'USD/t', 'waiting_for_approval',
  'The World Bank Pink Sheet source is proposed; it is collected once Domen approves it.', '{}', NULL, 'month'),
 ('wb_crude_brent', 'Crude oil, Brent (World Bank)', 'Monthly average Brent crude oil price',
  'worldbank', 'CMO monthly prices', 'wb_crude_brent', 'USD/bbl', 'waiting_for_approval',
  'The World Bank Pink Sheet source is proposed; it is collected once Domen approves it.', '{}', NULL, 'month')
ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description, unit = EXCLUDED.unit,
    frequency = EXCLUDED.frequency,
    status_note = CASE WHEN market_series.status = EXCLUDED.status THEN EXCLUDED.status_note
                       ELSE market_series.status_note END;
-- link the series to the registry entry once it exists (scripts/propose_showcase_sources.sql)
UPDATE market_series m SET registry_id = r.id FROM source_registry r
WHERE m.provider = 'worldbank' AND m.registry_id IS NULL AND r.config->>'adapter' = 'dataset_table'
  AND r.publisher = 'World Bank';

-- Daily statistics are for intraday series only (same columns as in 29; monthly series have their own view).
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
           count(*) = 96 AS complete
    FROM latest l JOIN market_series m ON m.predicate = l.predicate
    GROUP BY m.key, (l.happened_at AT TIME ZONE 'UTC')::date, m.unit;

-- Monthly series: one value per month (the latest approved version), with the change vs the month before and
-- vs the same month a year before, and the 12-month range ending at that month.
CREATE OR REPLACE VIEW market_monthly_stats AS
    WITH latest AS (
        SELECT DISTINCT ON (c.predicate, c.happened_at) c.id, c.predicate, c.happened_at, c.value_num, c.source_id
        FROM approved_claims c
        WHERE c.predicate IN (SELECT predicate FROM market_series WHERE status = 'active' AND frequency = 'month')
          AND c.value_num IS NOT NULL
        ORDER BY c.predicate, c.happened_at, c.learned_at DESC, c.id DESC),
    m AS (
        SELECT s.key AS series, s.unit, (l.happened_at AT TIME ZONE 'UTC')::date AS month, l.value_num AS value,
               l.id AS claim_id, l.source_id
        FROM latest l JOIN market_series s ON s.predicate = l.predicate)
    SELECT series, month, unit, value, claim_id, source_id,
           lag(value) OVER w AS prev_value,
           round(100 * (value - lag(value) OVER w) / nullif(abs(lag(value) OVER w), 0), 1) AS change_pct,
           lag(value, 12) OVER w AS year_ago_value,
           round(100 * (value - lag(value, 12) OVER w) / nullif(abs(lag(value, 12) OVER w), 0), 1) AS yoy_pct,
           min(value) OVER (PARTITION BY series ORDER BY month ROWS BETWEEN 11 PRECEDING AND CURRENT ROW) AS min_12m,
           max(value) OVER (PARTITION BY series ORDER BY month ROWS BETWEEN 11 PRECEDING AND CURRENT ROW) AS max_12m,
           round(avg(value) OVER (PARTITION BY series ORDER BY month ROWS BETWEEN 11 PRECEDING AND CURRENT ROW), 2)
               AS avg_12m
    FROM m WINDOW w AS (PARTITION BY series ORDER BY month);

GRANT SELECT ON market_series, market_daily_stats, market_monthly_stats TO market_agent, market_api;
