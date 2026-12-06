-- 29: the Markets agent (4 of 4: Sources, Topics, Companies, Markets). Plain code, no model, $0.
--   market_series        which series we track, where each comes from, and whether its source is live yet
--   market_daily_stats   per series and UTC day: count, min, max, mean, spread, percentiles (computed from
--                        approved claims, so it is always current and every number has its claims and sources)
--   market_flags         per series and day: anomaly and regime flags (append-only; a re-computation that
--                        changes a flag adds a row that supersedes the old one). The change detector turns new
--                        flags into alerts. Same-day topic events and documents are stored with a flag as
--                        CONTEXT, never as a cause.

CREATE TABLE IF NOT EXISTS market_series (
    key          text PRIMARY KEY,
    name         text NOT NULL,
    description  text NOT NULL,
    provider     text NOT NULL CHECK (provider IN ('elia', 'entsoe')),
    dataset      text,                              -- e.g. ods134; for ENTSO-E the document type
    predicate    text,                              -- the claims predicate it reads (NULL while not collected)
    unit         text,
    registry_id  bigint REFERENCES source_registry(id),
    status       text NOT NULL CHECK (status IN ('active', 'needs_source', 'waiting_for_token')),
    status_note  text,
    products     text[] NOT NULL DEFAULT '{}',
    topic_key    text REFERENCES topics(key)
);

INSERT INTO market_series (key, name, description, provider, dataset, predicate, unit, registry_id, status,
                           status_note, products, topic_key) VALUES
 ('imbalance_price', 'Imbalance price', 'Belgian imbalance price per quarter-hour', 'elia', 'ods134',
  'imbalance_price', 'EUR/MWh', 5, 'active', NULL, ARRAY['imbalance'], 'balancing'),
 ('system_imbalance', 'System imbalance', 'Belgian system imbalance per quarter-hour (positive = long / surplus)',
  'elia', 'ods134', 'system_imbalance', 'MW', 5, 'active', NULL, ARRAY['imbalance'], 'balancing'),
 ('marginal_incremental_price', 'Marginal upward activation price',
  'Price of the last activated upward balancing energy (aFRR/mFRR) per quarter-hour', 'elia', 'ods134',
  'marginal_incremental_price', 'EUR/MWh', 5, 'active', NULL, ARRAY['aFRR', 'mFRR'], 'balancing'),
 ('marginal_decremental_price', 'Marginal downward activation price',
  'Price of the last activated downward balancing energy (aFRR/mFRR) per quarter-hour', 'elia', 'ods134',
  'marginal_decremental_price', 'EUR/MWh', 5, 'active', NULL, ARRAY['aFRR', 'mFRR'], 'balancing'),
 ('afrr_activated_volume', 'aFRR activated volume', 'Activated aFRR energy per quarter-hour (up and down)', 'elia',
  NULL, NULL, 'MW', NULL, 'needs_source',
  'Not in an approved dataset yet: an Elia Open Data dataset with activated aFRR volumes must be onboarded and approved (four-eyes).',
  ARRAY['aFRR'], 'afrr'),
 ('mfrr_activated_volume', 'mFRR activated volume', 'Activated mFRR energy per quarter-hour (up and down)', 'elia',
  NULL, NULL, 'MW', NULL, 'needs_source',
  'Not in an approved dataset yet: an Elia Open Data dataset with activated mFRR volumes must be onboarded and approved (four-eyes).',
  ARRAY['mFRR'], 'mfrr'),
 ('entsoe_be_day_ahead_price', 'Day-ahead price (ENTSO-E, BE)', 'Belgian day-ahead price per hour from the ENTSO-E Transparency Platform',
  'entsoe', 'A44 (day-ahead prices)', NULL, 'EUR/MWh', NULL, 'waiting_for_token',
  'Slot ready: needs the ENTSO-E API token in the key vault and an approved api_json/XML source.', '{}', NULL),
 ('entsoe_be_imbalance_volume', 'Imbalance volume (ENTSO-E, BE)', 'Belgian total imbalance volume from ENTSO-E',
  'entsoe', 'A86 (imbalance volumes)', NULL, 'MW', NULL, 'waiting_for_token',
  'Slot ready: needs the ENTSO-E API token in the key vault and an approved api_json/XML source.', '{}', 'balancing')
ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
    dataset = EXCLUDED.dataset, unit = EXCLUDED.unit, products = EXCLUDED.products, topic_key = EXCLUDED.topic_key,
    status_note = CASE WHEN market_series.status = EXCLUDED.status THEN EXCLUDED.status_note ELSE market_series.status_note END;
-- (status, predicate and registry_id are left as they are on a re-run: once a source goes live, it stays live)

-- Daily statistics per active series and UTC day, from the latest version of each approved quarter-hour value.
CREATE OR REPLACE VIEW market_daily_stats AS
    WITH latest AS (
        SELECT DISTINCT ON (c.predicate, c.happened_at) c.id, c.predicate, c.happened_at, c.value_num, c.source_id
        FROM approved_claims c
        WHERE c.predicate IN (SELECT predicate FROM market_series WHERE status = 'active') AND c.value_num IS NOT NULL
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

CREATE TABLE IF NOT EXISTS market_flags (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at                timestamptz NOT NULL DEFAULT now(),
    series            text NOT NULL REFERENCES market_series(key),
    day               date NOT NULL,
    flag              text NOT NULL CHECK (flag IN ('high_anomaly', 'low_anomaly', 'volatile', 'calm', 'long', 'short')),
    severity          text NOT NULL CHECK (severity IN ('info', 'notable', 'major')),
    value             numeric,
    baseline          jsonb NOT NULL DEFAULT '{}',   -- the trailing window, method and thresholds used
    reason            text NOT NULL,                 -- plain words
    claim_ids         bigint[] NOT NULL DEFAULT '{}',
    source_ids        bigint[] NOT NULL DEFAULT '{}',
    context           jsonb NOT NULL DEFAULT '[]',   -- same-day topic events / documents: context, NOT cause
    dedup_key         text NOT NULL UNIQUE,
    supersedes        bigint UNIQUE REFERENCES market_flags(id),
    correction_reason text,
    CHECK ((supersedes IS NULL) = (correction_reason IS NULL))
);
DROP TRIGGER IF EXISTS market_flags_no_change ON market_flags;
CREATE TRIGGER market_flags_no_change BEFORE UPDATE OR DELETE ON market_flags
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE OR REPLACE VIEW current_market_flags AS
    SELECT f.* FROM market_flags f WHERE NOT EXISTS (SELECT 1 FROM market_flags n WHERE n.supersedes = f.id);

INSERT INTO change_rules (name, params, description) VALUES
 ('market_anomaly', '{"max_age_days":30}',
  'A day whose highest or lowest value is far outside the series'' recent days (Markets agent; notable, major when extreme).'),
 ('market_regime', '{"max_age_days":30}',
  'A series switches to a volatile or calm regime compared with its recent days (Markets agent; info).')
ON CONFLICT (name) DO NOTHING;

GRANT SELECT ON market_series, market_daily_stats, market_flags, current_market_flags TO market_agent, market_api;
