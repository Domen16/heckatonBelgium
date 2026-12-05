-- Migration 11: change detector + personal watches + feed.
--
--   approved data --(detector, once for everyone)--> changes
--   changes --(each user's watches: a saved filter)--> notifications (the user's feed)
--
-- The detector finds candidate changes with shared rules (change_rules). A watch never
-- fetches anything: it only chooses which changes reach its owner, from approved sources.

-- ---------------------------------------------------------------- rules (admin-tunable)
CREATE TABLE IF NOT EXISTS change_rules (
    name        text PRIMARY KEY,                 -- e.g. 'price_spike'
    enabled     boolean NOT NULL DEFAULT true,
    params      jsonb   NOT NULL DEFAULT '{}',    -- thresholds, e.g. {"major_above": 500}
    description text    NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);

INSERT INTO change_rules (name, params, description) VALUES
 ('price_spike',     '{"predicate":"imbalance_price","percentile":0.99,"major_above":500,"window_days":7,"min_days":2}',
                     'Quarter-hour imbalance price above the trailing-window 99th percentile (notable) or above 500 EUR/MWh (major). Consecutive quarter-hours form one event.'),
 ('negative_price',  '{"predicate":"imbalance_price","below":0,"major_at_or_below":-500}',
                     'Imbalance price below 0 (notable), at or below -500 EUR/MWh (major). Consecutive quarter-hours form one event.'),
 ('daily_move',      '{"predicate":"imbalance_price","pct":30}',
                     'Daily average imbalance price differs more than 30% from the previous day.'),
 ('imbalance_extreme','{"predicate":"system_imbalance","abs_above":300}',
                     'System imbalance beyond +/-300 MW. Consecutive quarter-hours form one event.'),
 ('new_document',    '{"max_age_days":30,"watch_words":["aFRR","mFRR","FCR","balancing","imbalance","tariff","network code","capacity"]}',
                     'A document published in the last 30 days appears (info); notable if its title or text names a watch word.'),
 ('document_version','{}',
                     'A known document URL is stored again with different text.'),
 ('revision',        '{}',
                     'A source publishes a different value for a quarter-hour it already published (major).'),
 ('validation',      '{}',
                     'A value''s quality status changes, e.g. NotValidated -> Validated (info).')
ON CONFLICT (name) DO NOTHING;

-- Flags less than an hour apart form one event (otherwise one afternoon = ten alerts).
UPDATE change_rules SET params = params || '{"merge_gap_minutes": 60}'
WHERE name IN ('price_spike', 'negative_price', 'imbalance_extreme') AND NOT params ? 'merge_gap_minutes';

-- ---------------------------------------------------------------- what the detector found
CREATE TABLE IF NOT EXISTS changes (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rule          text NOT NULL REFERENCES change_rules(name),
    severity      text NOT NULL CHECK (severity IN ('info', 'notable', 'major')),
    subject       text NOT NULL,                  -- 'BE imbalance', 'CREG', 'ACER'
    predicate     text,                           -- 'imbalance_price', 'published_document'
    happened_from timestamptz NOT NULL,           -- when it happened (event start / publication)
    happened_to   timestamptz,                    -- event end (for grouped quarter-hours)
    detected_at   timestamptz NOT NULL DEFAULT now(),
    old_value     numeric,
    new_value     numeric,                        -- peak / new value; watches filter on it
    unit          text,
    baseline      jsonb,                          -- what it was compared to
    summary       text NOT NULL,
    title         text,                           -- documents: title, for watch-word matching
    claim_ids     bigint[] NOT NULL DEFAULT '{}', -- citations
    source_ids    bigint[] NOT NULL DEFAULT '{}',
    products      text[]   NOT NULL DEFAULT '{}', -- tags used by watches
    regions       text[]   NOT NULL DEFAULT '{}',
    publisher     text,
    dedup_key     text NOT NULL UNIQUE            -- running detect twice never duplicates
);
CREATE INDEX IF NOT EXISTS changes_time ON changes (happened_from DESC);
-- Watch words decide notability from the TITLE by default (texts mention 'capacity' everywhere).
UPDATE change_rules SET params = params || '{"match_in": "title"}'
WHERE name = 'new_document' AND NOT params ? 'match_in';
DROP TRIGGER IF EXISTS changes_append_only ON changes;
CREATE TRIGGER changes_append_only BEFORE UPDATE OR DELETE ON changes
    FOR EACH ROW EXECUTE FUNCTION append_only();
DROP TRIGGER IF EXISTS changes_no_truncate ON changes;
CREATE TRIGGER changes_no_truncate BEFORE TRUNCATE ON changes
    FOR EACH STATEMENT EXECUTE FUNCTION append_only();

-- ---------------------------------------------------------------- watches = personal agents
-- Filter fields: an empty array means "any".
CREATE TABLE IF NOT EXISTS watch_templates (
    key          text PRIMARY KEY,
    name         text NOT NULL,
    description  text NOT NULL,
    topics       text[] NOT NULL DEFAULT '{}',
    publishers   text[] NOT NULL DEFAULT '{}',
    products     text[] NOT NULL DEFAULT '{}',
    regions      text[] NOT NULL DEFAULT '{}',
    rules        text[] NOT NULL DEFAULT '{}',
    overrides    jsonb  NOT NULL DEFAULT '{}',
    min_severity text   NOT NULL DEFAULT 'notable' CHECK (min_severity IN ('info', 'notable', 'major'))
);

CREATE TABLE IF NOT EXISTS watches (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner        text NOT NULL REFERENCES app_users(username),
    name         text NOT NULL,
    active       boolean NOT NULL DEFAULT true,
    template     text REFERENCES watch_templates(key),
    topics       text[] NOT NULL DEFAULT '{}',    -- words in document title/text
    publishers   text[] NOT NULL DEFAULT '{}',    -- e.g. {CREG,ACER}; must be approved sources
    products     text[] NOT NULL DEFAULT '{}',    -- e.g. {aFRR}
    regions      text[] NOT NULL DEFAULT '{}',    -- e.g. {BE}
    rules        text[] NOT NULL DEFAULT '{}',    -- which kinds of change, e.g. {price_spike,new_document}
    overrides    jsonb  NOT NULL DEFAULT '{}',    -- personal thresholds, e.g. {"price_above": 400}
    min_severity text   NOT NULL DEFAULT 'notable' CHECK (min_severity IN ('info', 'notable', 'major')),
    channel      text   NOT NULL DEFAULT 'feed'   CHECK (channel IN ('feed', 'email', 'teams')),
    timing       text   NOT NULL DEFAULT 'instant' CHECK (timing IN ('instant', 'daily', 'weekly')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- the feed
CREATE TABLE IF NOT EXISTS notifications (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    watch_id   bigint NOT NULL REFERENCES watches(id),
    change_id  bigint NOT NULL REFERENCES changes(id),
    owner      text   NOT NULL REFERENCES app_users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    read_at    timestamptz,
    UNIQUE (watch_id, change_id)
);

-- Email / Teams are stubbed for the demo: what WOULD be sent is written here.
CREATE TABLE IF NOT EXISTS delivery_log (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    channel    text NOT NULL,
    owner      text NOT NULL,
    watch_id   bigint NOT NULL REFERENCES watches(id),
    message    text NOT NULL
);

-- ---------------------------------------------------------------- templates
INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity) VALUES
 ('afrr-po', 'aFRR product owner default',
  'aFRR / balancing documents from regulators, and big imbalance price spikes in Belgium.',
  '{aFRR,balancing,tariff,"network code"}', '{CREG,ACER,Elia}', '{}', '{BE,EU}',
  '{price_spike,new_document,document_version}', '{"price_above":400}', 'notable'),
 ('bsp-am', 'BSP account manager default',
  'Negative or extreme prices, big imbalances and Elia revisions: what BSPs will call you about.',
  '{}', '{}', '{}', '{BE}',
  '{negative_price,imbalance_extreme,revision,daily_move}', '{}', 'notable'),
 ('analyst', 'Market analyst default',
  'Everything notable, all sources.',
  '{}', '{}', '{}', '{}', '{}', '{}', 'notable')
ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description, topics = EXCLUDED.topics,
    publishers = EXCLUDED.publishers, products = EXCLUDED.products, regions = EXCLUDED.regions,
    rules = EXCLUDED.rules, overrides = EXCLUDED.overrides, min_severity = EXCLUDED.min_severity;
