-- 26: the Sources agent (1 of 4: Sources, Topics, Companies, Markets). It owns onboarding (10_onboarding)
-- and, from here, the health of every approved source: is it fresh for its schedule, does it fail, did its
-- structure drift (empty feed, selectors finding nothing), do robots.txt and the terms still allow it.
-- Plain code, no model ($0). Each check is one append-only row; the latest row per source is its status.

CREATE TABLE IF NOT EXISTS source_checks (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at               timestamptz NOT NULL DEFAULT now(),
    registry_id      bigint NOT NULL REFERENCES source_registry(id),
    status           text NOT NULL CHECK (status IN ('ok', 'stale', 'failing', 'blocked')),
    reasons          text[] NOT NULL DEFAULT '{}',      -- plain words, first one is the main reason
    schedule         text,
    last_run_at      timestamptz,
    last_run_status  text,
    last_ok_at       timestamptz,
    failures_in_row  int NOT NULL DEFAULT 0,
    runs_7d          int NOT NULL DEFAULT 0,
    new_items_7d     int NOT NULL DEFAULT 0,
    items_total      int NOT NULL DEFAULT 0,             -- documents or data points stored from it
    newest_item_at   timestamptz,                        -- newest published document / newest data point
    probe            jsonb,                              -- live look: http status, items found, type, error
    robots           text,                               -- allowed | disallowed | exempt (reason) | not checked
    terms_links      jsonb,                              -- weekly: legal / terms links on the site
    terms_changed    boolean,
    checked_by       text NOT NULL DEFAULT 'sources-agent'
);
CREATE INDEX IF NOT EXISTS source_checks_latest ON source_checks (registry_id, id DESC);
DROP TRIGGER IF EXISTS source_checks_no_change ON source_checks;
CREATE TRIGGER source_checks_no_change BEFORE UPDATE OR DELETE ON source_checks
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- The overview: every source with its latest check (sources never checked show status NULL).
CREATE OR REPLACE VIEW source_health AS
    SELECT r.id AS registry_id, r.name, r.publisher, r.type, r.status AS registry_status, r.schedule,
           r.start_url, r.owner, c.at AS checked_at, c.status, c.reasons, c.last_run_at, c.last_run_status,
           c.last_ok_at, c.failures_in_row, c.runs_7d, c.new_items_7d, c.items_total, c.newest_item_at, c.probe,
           c.robots, c.terms_links, c.terms_changed
    FROM source_registry r
    LEFT JOIN LATERAL (SELECT * FROM source_checks s WHERE s.registry_id = r.id ORDER BY s.id DESC LIMIT 1) c ON true;

-- Alerts: a source that turns stale / failing / blocked (or recovers) becomes a change. Only watches that list
-- the rule 'source_health' get it (it is about our plumbing, not the market): the approvers' "Source health".
INSERT INTO change_rules (name, params, description) VALUES
 ('source_health', '{"major":["blocked","failing"],"notable":["stale"],"info":["ok"]}',
  'An approved source changed health: stale (not refreshed for its schedule), failing (errors in a row), '
  'blocked (robots.txt or the site said no) or back to ok. Only for watches that list this rule.')
ON CONFLICT (name) DO NOTHING;

INSERT INTO watches (owner, name, rules, min_severity, channel, timing)
SELECT u.username, 'Source health', ARRAY['source_health'], 'notable', 'feed', 'instant'
FROM app_users u
WHERE user_can(u.username, 'approve')
  AND NOT EXISTS (SELECT 1 FROM watches w WHERE w.owner = u.username AND w.name = 'Source health');

GRANT SELECT ON source_checks, source_health TO market_agent, market_api;
