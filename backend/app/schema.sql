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
