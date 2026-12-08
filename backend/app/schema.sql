-- Grid Intel schema. Idempotent: safe to run on every start.

CREATE TABLE IF NOT EXISTS series (
    id          TEXT PRIMARY KEY,           -- e.g. be.imbalance.price
    name        TEXT NOT NULL,
    unit        TEXT NOT NULL,
    category    TEXT NOT NULL,
    source      TEXT NOT NULL,              -- human-readable source + dataset ids
    source_url  TEXT,
    license     TEXT,
    resolution  TEXT,                       -- PT1M, PT15M, PT60M, PT4H ...
    description TEXT,
    sort_order  INT NOT NULL DEFAULT 1000,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS observations (
    series_id  TEXT NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    ts         TIMESTAMPTZ NOT NULL,        -- start of the interval, UTC
    value      DOUBLE PRECISION,
    quality    TEXT,                        -- as published (Validated, NotValidated, DataIssue, ...)
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (series_id, ts)
);
CREATE INDEX IF NOT EXISTS observations_fetched_idx ON observations (fetched_at);

CREATE TABLE IF NOT EXISTS news_items (
    id           BIGSERIAL PRIMARY KEY,
    source       TEXT NOT NULL,
    guid         TEXT NOT NULL,
    url          TEXT,
    title        TEXT NOT NULL,
    summary      TEXT,
    language     TEXT,
    scope        TEXT,                      -- energy | regulator | tso | general
    published_at TIMESTAMPTZ,
    fetched_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source, guid)
);
CREATE INDEX IF NOT EXISTS news_items_published_idx ON news_items (published_at DESC);

CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL PRIMARY KEY,
    rule        TEXT NOT NULL,
    series_id   TEXT NOT NULL,
    severity    TEXT NOT NULL,              -- warning | serious | critical
    title       TEXT NOT NULL,
    detail      TEXT,
    ts_start    TIMESTAMPTZ NOT NULL,
    ts_end      TIMESTAMPTZ NOT NULL,
    peak_ts     TIMESTAMPTZ NOT NULL,
    peak_value  DOUBLE PRECISION,
    threshold   DOUBLE PRECISION,
    n_points    INT NOT NULL,
    peak_quality TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS events_start_idx ON events (ts_start DESC);
CREATE INDEX IF NOT EXISTS events_rule_idx ON events (rule, ts_start);

CREATE TABLE IF NOT EXISTS collector_runs (
    id          BIGSERIAL PRIMARY KEY,
    job         TEXT NOT NULL,
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    status      TEXT NOT NULL DEFAULT 'running', -- running | ok | error
    n_rows      INT,
    message     TEXT
);
CREATE INDEX IF NOT EXISTS collector_runs_job_idx ON collector_runs (job, started_at DESC);

-- Progress markers: backfill cursors and catch-up windows.
CREATE TABLE IF NOT EXISTS sync_state (
    key        TEXT PRIMARY KEY,
    oldest     TIMESTAMPTZ,                -- backfill: oldest timestamp covered so far
    target     TIMESTAMPTZ,                -- backfill: where it stops
    done       BOOLEAN NOT NULL DEFAULT false,
    info       TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------ AI layer

-- Labels per news item, one row per labeller: 'claude' (teacher), 'local' (fine-tuned classifier), 'human' (reviewer).
CREATE TABLE IF NOT EXISTS news_labels (
    news_id    BIGINT NOT NULL REFERENCES news_items(id) ON DELETE CASCADE,
    labeler    TEXT NOT NULL,              -- claude | local | human
    model      TEXT,
    importance TEXT NOT NULL,              -- high | medium | low | none
    products   TEXT[] NOT NULL DEFAULT '{}',
    item_type  TEXT,
    markets    TEXT[] NOT NULL DEFAULT '{}',
    companies  TEXT[] NOT NULL DEFAULT '{}',
    stance     TEXT,
    reason     TEXT,
    latency_ms INT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (news_id, labeler)
);
CREATE INDEX IF NOT EXISTS news_labels_labeler_idx ON news_labels (labeler, created_at DESC);

-- Thumbs up/down and comments from colleagues: on news relevance, briefings and chat answers.
CREATE TABLE IF NOT EXISTS feedback (
    id         BIGSERIAL PRIMARY KEY,
    kind       TEXT NOT NULL,              -- news | event_news | briefing | chat
    target_id  BIGINT NOT NULL,
    context_id BIGINT,                     -- e.g. the event id for event_news
    rating     SMALLINT NOT NULL,          -- +1 / -1
    comment    TEXT,
    role       TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS feedback_target_idx ON feedback (kind, target_id);

-- Event briefings: facts from the analysts, matched news, the writer's text and the verifier's checks.
CREATE TABLE IF NOT EXISTS briefings (
    id         BIGSERIAL PRIMARY KEY,
    event_id   BIGINT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    trigger    TEXT NOT NULL,              -- auto | manual
    provider   TEXT,                       -- gemini | anthropic | NULL (facts only)
    model      TEXT,
    facts      JSONB NOT NULL,
    news       JSONB NOT NULL,
    narrative  JSONB,
    checks     JSONB,
    error      TEXT,
    ms         INT
);
CREATE INDEX IF NOT EXISTS briefings_event_idx ON briefings (event_id, created_at DESC);

-- Chat history: question, answer, the sources it cited and the tool calls it made.
CREATE TABLE IF NOT EXISTS chat_logs (
    id         BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    question   TEXT NOT NULL,
    answer     TEXT,
    sources    JSONB,
    steps      JSONB,
    checks     JSONB,
    provider   TEXT,
    model      TEXT,
    ms         INT,
    error      TEXT
);

-- ---------------------------------------------------------------- personalisation
-- A profile is a role, not a person: a role title and the colleague's own description of their work.
-- No names, e-mail addresses or other personal data. The browser keeps the profile id.
CREATE TABLE IF NOT EXISTS profiles (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    label             TEXT NOT NULL,
    description       TEXT NOT NULL,
    summary           TEXT,
    keywords          TEXT[] NOT NULL DEFAULT '{}',
    min_importance    TEXT NOT NULL DEFAULT 'medium',   -- news alerts at or above this label (unlabelled: by similarity)
    news_alerts       BOOLEAN NOT NULL DEFAULT true,
    suggestion        JSONB,                            -- what was suggested at onboarding, for audit
    news_checked_to   TIMESTAMPTZ,
    events_checked_to TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- What a profile follows: graphs, news products, item types, markets, companies and anomaly rules.
CREATE TABLE IF NOT EXISTS profile_items (
    profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,     -- series | product | item_type | market | company | rule
    key        TEXT NOT NULL,
    state      TEXT NOT NULL,     -- track | maybe | off
    origin     TEXT NOT NULL,     -- llm | similarity | dependency | user
    reason     TEXT,
    score      REAL,              -- embedding similarity to the description
    PRIMARY KEY (profile_id, kind, key)
);

-- Personal thresholds on a graph (or on a graph minus its forecast).
CREATE TABLE IF NOT EXISTS watches (
    id           BIGSERIAL PRIMARY KEY,
    profile_id   UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    series_id    TEXT NOT NULL,
    minus_series TEXT,
    op           TEXT NOT NULL,   -- above | below | outside (beyond +-level)
    level        DOUBLE PRECISION NOT NULL,
    enabled      BOOLEAN NOT NULL DEFAULT true,
    origin       TEXT NOT NULL,   -- llm | user
    reason       TEXT,
    checked_to   TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS watches_profile_idx ON watches (profile_id);

-- The personal inbox: threshold crossings, matching news and anomaly events.
CREATE TABLE IF NOT EXISTS alerts (
    id          BIGSERIAL PRIMARY KEY,
    profile_id  UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,    -- watch | news | event
    watch_id    BIGINT REFERENCES watches(id) ON DELETE CASCADE,
    news_id     BIGINT REFERENCES news_items(id) ON DELETE CASCADE,
    event_id    BIGINT REFERENCES events(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    detail      TEXT,
    why         TEXT,
    ts_start    TIMESTAMPTZ,
    ts_end      TIMESTAMPTZ,
    peak_ts     TIMESTAMPTZ,
    peak_value  DOUBLE PRECISION,
    score       REAL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    read_at     TIMESTAMPTZ,
    rating      SMALLINT
);
CREATE INDEX IF NOT EXISTS alerts_profile_idx ON alerts (profile_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS alerts_news_uq ON alerts (profile_id, news_id) WHERE news_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS alerts_event_uq ON alerts (profile_id, event_id) WHERE event_id IS NOT NULL;

-- Text embeddings (news items, the options catalogue, profile descriptions).
CREATE TABLE IF NOT EXISTS embeddings (
    kind       TEXT NOT NULL,     -- news | option | profile
    key        TEXT NOT NULL,
    model      TEXT NOT NULL,
    text_hash  TEXT NOT NULL,
    vec        REAL[] NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (kind, key, model)
);

-- Graphs that move together: correlation of hourly changes after removing the usual daily pattern.
CREATE TABLE IF NOT EXISTS series_links (
    a           TEXT NOT NULL,
    b           TEXT NOT NULL,
    r           REAL NOT NULL,
    lag_hours   SMALLINT NOT NULL,  -- b follows a by this many hours (0 = same hour)
    n           INTEGER NOT NULL,
    days        INTEGER NOT NULL,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (a, b)
);

-- Chat conversations, kept per profile (deleted with it). Each turn is one chat_logs row.
CREATE TABLE IF NOT EXISTS conversations (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    pinned     BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversations_profile_idx ON conversations (profile_id, updated_at DESC);
ALTER TABLE chat_logs ADD COLUMN IF NOT EXISTS conversation_id UUID REFERENCES conversations(id) ON DELETE CASCADE;
ALTER TABLE chat_logs ADD COLUMN IF NOT EXISTS charts JSONB;
CREATE INDEX IF NOT EXISTS chat_logs_conversation_idx ON chat_logs (conversation_id, created_at);

-- Change detectors (app/ai/detectors.py): what changed in a graph over the past days, calibrated on its own history.
-- One finding per detector, signal and direction for a run of days; shared by every profile.
CREATE TABLE IF NOT EXISTS findings (
    id           BIGSERIAL PRIMARY KEY,
    detector     TEXT NOT NULL,       -- shift | volatility | trend | shape | record | decouple
    signal       TEXT NOT NULL,       -- series id; 'a-b' for a forecast error or price spread; 'a~b' for a pair
    signal_kind  TEXT NOT NULL,       -- series | error | spread | pair
    series_id    TEXT NOT NULL,
    other_series TEXT,
    category     TEXT,
    direction    SMALLINT NOT NULL,   -- 1 higher / wider / stronger, -1 lower / weaker
    day_from     DATE NOT NULL,       -- Brussels days the finding covers
    day_to       DATE NOT NULL,
    peak_day     DATE NOT NULL,       -- the rarest day; title and detail describe it
    value        DOUBLE PRECISION,
    baseline     DOUBLE PRECISION,
    every_days   REAL NOT NULL,       -- calibrated rarity: this happens about once every N days
    beyond       BOOLEAN NOT NULL DEFAULT false,   -- more extreme than all the history compared against
    history_days INT NOT NULL,
    title        TEXT NOT NULL,
    detail       TEXT NOT NULL,
    chart        JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS findings_key_idx ON findings (detector, signal, direction, day_to);
CREATE INDEX IF NOT EXISTS findings_updated_idx ON findings (updated_at);
CREATE INDEX IF NOT EXISTS findings_day_idx ON findings (day_to DESC);
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS finding_id BIGINT REFERENCES findings(id) ON DELETE CASCADE;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS context JSONB;   -- findings grouped into this alert, same-time changes, news
CREATE UNIQUE INDEX IF NOT EXISTS alerts_finding_uq ON alerts (profile_id, finding_id) WHERE finding_id IS NOT NULL;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS change_alerts BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS change_sensitivity TEXT NOT NULL DEFAULT 'normal';   -- rare | normal | more
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS muted_detectors TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS findings_checked_to TIMESTAMPTZ;

-- Power plant outages reported on the ENTSO-E Transparency Platform (REMIT unavailability, A80).
-- One row per report and generation unit; a newer revision of a report replaces the older one.
CREATE TABLE IF NOT EXISTS outages (
    mrid          TEXT NOT NULL,                 -- report id on the platform
    unit_id       TEXT NOT NULL,                 -- EIC code of the generation unit (or of the plant if none is given)
    revision      INT NOT NULL,
    status        TEXT NOT NULL,                 -- active | cancelled | withdrawn
    kind          TEXT NOT NULL,                 -- planned | forced
    zone          TEXT NOT NULL,                 -- BE | FR | NL | DE-LU
    unit_name     TEXT,
    plant_name    TEXT,
    location      TEXT,
    psr_type      TEXT,                          -- ENTSO-E production type (B14 nuclear, B04 gas, ...)
    fuel          TEXT NOT NULL,
    nominal_mw    REAL,
    unavailable_mw REAL NOT NULL,                -- largest gap between nominal and available capacity during the outage
    ts_start      TIMESTAMPTZ NOT NULL,
    ts_end        TIMESTAMPTZ NOT NULL,
    periods       JSONB NOT NULL,                -- [[start, end, available MW], ...]
    reason_code   TEXT,
    reason        TEXT,
    published_at  TIMESTAMPTZ,                   -- createdDateTime of this revision
    fetched_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (mrid, unit_id)
);
CREATE INDEX IF NOT EXISTS outages_zone_time_idx ON outages (zone, ts_start, ts_end);
CREATE INDEX IF NOT EXISTS outages_end_idx ON outages (ts_end);
CREATE INDEX IF NOT EXISTS outages_published_idx ON outages (published_at DESC);

-- Laya (app/ai/laya.py): the local model that triages each change story for each colleague: is it important, which
-- specialist agents should look at it, and which evidence (statistics and plots) each one gets.
CREATE TABLE IF NOT EXISTS laya_decisions (
    id              BIGSERIAL PRIMARY KEY,
    profile_id      UUID REFERENCES profiles(id) ON DELETE CASCADE,
    finding_id      BIGINT REFERENCES findings(id) ON DELETE CASCADE,   -- the story's lead change
    findings        BIGINT[] NOT NULL,
    card            TEXT NOT NULL,                   -- the template text Laya read
    prompt_version  TEXT NOT NULL,
    source          TEXT NOT NULL,                   -- laya | rules (Laya off, unreachable or unparseable)
    model           TEXT,
    mode            TEXT NOT NULL,                   -- rules | shadow | live | offline (built for labelling) | rerun (asked again by hand)
    rules_important BOOLEAN NOT NULL,                -- what the rarity rules said
    important       BOOLEAN NOT NULL,
    score           SMALLINT,
    reason          TEXT,
    agents          JSONB NOT NULL DEFAULT '[]',     -- [{id, evidence: [product], question}]
    raw             TEXT,
    error           TEXT,
    latency_ms      INT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS laya_decisions_profile_idx ON laya_decisions (profile_id, finding_id);
CREATE INDEX IF NOT EXISTS laya_decisions_created_idx ON laya_decisions (created_at DESC);
-- Labels that train Laya: Claude (teacher), colleagues on the admin page (human), and thumbs on alerts (thumb).
CREATE TABLE IF NOT EXISTS laya_labels (
    decision_id BIGINT NOT NULL REFERENCES laya_decisions(id) ON DELETE CASCADE,
    labeler     TEXT NOT NULL,       -- claude | human | thumb
    important   BOOLEAN NOT NULL,
    score       SMALLINT,
    agents      JSONB,               -- null: no opinion on routing (thumbs)
    reason      TEXT,
    model       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (decision_id, labeler)
);
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS decision_id BIGINT REFERENCES laya_decisions(id) ON DELETE SET NULL;

-- Specialist agents (app/ai/agents.py). Built-in ones are seeded; colleagues can add their own and switch any off.
-- They differ only in name and specialty (their role prompt).
CREATE TABLE IF NOT EXISTS agents (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    specialty  TEXT NOT NULL,
    focus      TEXT[] NOT NULL DEFAULT '{}',   -- graph categories it covers (used when Laya is off)
    builtin    BOOLEAN NOT NULL DEFAULT false,
    enabled    BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One investigation of an alert: the evidence Laya chose, each agent's interpretation, the lead agent's conclusion.
CREATE TABLE IF NOT EXISTS investigations (
    id          BIGSERIAL PRIMARY KEY,
    alert_id    BIGINT REFERENCES alerts(id) ON DELETE CASCADE,
    decision_id BIGINT REFERENCES laya_decisions(id) ON DELETE SET NULL,
    finding_id  BIGINT REFERENCES findings(id) ON DELETE CASCADE,
    target      JSONB NOT NULL,
    plan        JSONB NOT NULL,                  -- [{id, evidence, question}]
    status      TEXT NOT NULL DEFAULT 'queued',  -- queued | running | done | failed
    trigger     TEXT NOT NULL DEFAULT 'auto',    -- auto | manual
    evidence    JSONB,
    agents      JSONB,
    conclusion  JSONB,
    sources     JSONB,
    checks      JSONB,
    provider    TEXT,
    model       TEXT,
    error       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at  TIMESTAMPTZ,
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS investigations_alert_idx ON investigations (alert_id, created_at DESC);
CREATE INDEX IF NOT EXISTS investigations_status_idx ON investigations (status, created_at);

-- News through Laya (app/ai/news_laya.py): each new item is classified (about power at all? topic, timing,
-- importance, region, which data it could move), and Laya decides whether agents check the data and who is told.
CREATE TABLE IF NOT EXISTS news_decisions (
    id          BIGSERIAL PRIMARY KEY,
    news_id     BIGINT NOT NULL REFERENCES news_items(id) ON DELETE CASCADE,
    card        TEXT NOT NULL,                  -- what Laya read: the news item alone
    model       TEXT,
    mode        TEXT NOT NULL,                  -- shadow | live | rerun
    power       BOOLEAN NOT NULL,               -- about electricity or energy at all (the fast first question)
    p_power     REAL,
    topic       TEXT,                           -- the rest only when it is about power
    timing      TEXT,                           -- now | future | background
    importance  TEXT,                           -- none | low | medium | high (the news label scale)
    region      TEXT,                           -- BE | neighbours | EU | elsewhere
    categories  JSONB NOT NULL DEFAULT '{}',    -- data category -> probability the news moves it
    inspect     BOOLEAN NOT NULL DEFAULT false, -- agents check the data
    p_inspect   REAL,
    roles       JSONB NOT NULL DEFAULT '[]',    -- [{profile_id, label, p, notify}]
    agents      JSONB NOT NULL DEFAULT '[]',    -- the agents' plan [{id, evidence, question}]
    answers     JSONB,                          -- every answer with its probabilities
    error       TEXT,
    latency_ms  INT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS news_decisions_news_idx ON news_decisions (news_id, created_at DESC);
CREATE INDEX IF NOT EXISTS news_decisions_created_idx ON news_decisions (created_at DESC);
-- Labels for Laya's news questions, per item (the card is the item alone, so any item can be labelled and fitted on).
CREATE TABLE IF NOT EXISTS news_laya_labels (
    news_id     BIGINT NOT NULL REFERENCES news_items(id) ON DELETE CASCADE,
    labeler     TEXT NOT NULL,                  -- claude | human
    labels      JSONB NOT NULL,                 -- {power, topic, timing, importance, region, categories, inspect, roles}
    reason      TEXT,
    model       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (news_id, labeler)
);
ALTER TABLE investigations ADD COLUMN IF NOT EXISTS news_id BIGINT REFERENCES news_items(id) ON DELETE CASCADE;
ALTER TABLE investigations ADD COLUMN IF NOT EXISTS news_decision_id BIGINT REFERENCES news_decisions(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS investigations_news_idx ON investigations (news_decision_id);
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS news_decision_id BIGINT REFERENCES news_decisions(id) ON DELETE SET NULL;
