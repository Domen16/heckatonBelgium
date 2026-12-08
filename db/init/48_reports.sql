-- 48: the Reporting & Recommendation agent (the last agent of the 14-agent spec).
-- It writes no new facts and calls no model. It turns what the other agents already verified into:
--   * reports        numbered editions (weekly or monthly), frozen as they were built: what changed in each area,
--                    what is coming up, the top risks and opportunities (Strategic Impact), the open
--                    recommendations, and the blind spots (sources that failed, are stale or still wait for
--                    approval). Stored as JSON (for the app) and Markdown (to export / send). Append-only.
--   * recommendations   a register of the checked "what to look into" actions of the Strategic Impact agent, with a
--                    stable key, so one action keeps its identity across runs and editions.
--   * recommendation_events   what people did with each one (accepted, in progress, done, dismissed + a note),
--                    append-only, with who and when. The current status is the latest event.
-- A recommendation the latest strategy run no longer supports is shown as "no longer supported", never deleted.

CREATE TABLE IF NOT EXISTS reports (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    edition       integer NOT NULL,              -- 1, 2, 3 ... per period kind
    period        text NOT NULL CHECK (period IN ('week', 'month')),
    period_start  timestamptz NOT NULL,
    period_end    timestamptz NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    created_by    text NOT NULL DEFAULT 'agent',
    title         text NOT NULL,
    content       jsonb NOT NULL,                -- sections, each card frozen with its sources
    markdown      text NOT NULL,
    card_ids      text[] NOT NULL DEFAULT '{}',  -- every card shown, for "new since the last edition"
    stats         jsonb NOT NULL DEFAULT '{}',
    strategy_run  bigint REFERENCES strategy_runs(id),
    UNIQUE (period, edition)
);
DROP TRIGGER IF EXISTS reports_no_change ON reports;
CREATE TRIGGER reports_no_change BEFORE UPDATE OR DELETE ON reports
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE TABLE IF NOT EXISTS recommendations (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    key             text NOT NULL UNIQUE,          -- md5 of department + normalised action
    created_at      timestamptz NOT NULL DEFAULT now(),
    department      text NOT NULL,                 -- a generic TSO function (assumption), not Elia's org chart
    action          text NOT NULL,                 -- checked model text from strategy_narratives.consider
    item_title      text NOT NULL,                 -- the strategy item it came from (first seen)
    item_kind       text NOT NULL,
    card_ids        text[] NOT NULL DEFAULT '{}',  -- the verified cards it cites
    narrative_key   text REFERENCES strategy_narratives(key),
    first_run       bigint REFERENCES strategy_runs(id)
);
DROP TRIGGER IF EXISTS recommendations_no_change ON recommendations;
CREATE TRIGGER recommendations_no_change BEFORE UPDATE OR DELETE ON recommendations
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE TABLE IF NOT EXISTS recommendation_events (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recommendation_id bigint NOT NULL REFERENCES recommendations(id),
    at                timestamptz NOT NULL DEFAULT now(),
    actor             text NOT NULL,
    status            text NOT NULL CHECK (status IN ('open', 'accepted', 'in_progress', 'done', 'dismissed')),
    note              text
);
CREATE INDEX IF NOT EXISTS recommendation_events_rec ON recommendation_events (recommendation_id, at DESC);
DROP TRIGGER IF EXISTS recommendation_events_no_change ON recommendation_events;
CREATE TRIGGER recommendation_events_no_change BEFORE UPDATE OR DELETE ON recommendation_events
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Each recommendation with its current status (latest event, else open) and whether the latest strategy run still
-- holds it (supported = the same action text is in a checked narrative of a current item).
CREATE OR REPLACE VIEW recommendation_status AS
    SELECT r.*,
           coalesce(e.status, 'open') AS status, e.actor AS status_by, e.at AS status_at, e.note AS status_note,
           EXISTS (SELECT 1 FROM current_strategy_items i, jsonb_array_elements(coalesce(i.consider, '[]')) c
                   WHERE md5(lower(c->>'department') || '|' ||
                             regexp_replace(lower(c->>'action'), '[^a-z0-9]+', ' ', 'g')) = r.key) AS supported,
           (SELECT count(*) FROM reports p WHERE r.key = ANY (SELECT jsonb_array_elements_text(p.stats->'rec_keys')))
               AS editions
    FROM recommendations r
    LEFT JOIN LATERAL (SELECT status, actor, at, note FROM recommendation_events x
                       WHERE x.recommendation_id = r.id ORDER BY x.at DESC, x.id DESC LIMIT 1) e ON true;

GRANT SELECT, INSERT ON reports, recommendations, recommendation_events TO market_agent;
GRANT SELECT ON reports, recommendations, recommendation_events, recommendation_status TO market_api, market_agent;
GRANT INSERT ON recommendation_events TO market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
