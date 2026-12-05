-- Migration 12: the briefer (one-page digest per watch).
--
-- The briefer runs as the restricted `market_agent` login. It may read:
--   - approved_changes: changes whose every cited source is approved RIGHT NOW
--     (disable a source -> its changes vanish from digests, like from answers)
--   - watches and notifications (what each person asked to track)
-- and write digests + delivery_log (stubbed email/Teams).

CREATE OR REPLACE VIEW approved_changes AS
    SELECT c.* FROM changes c
    WHERE NOT EXISTS (SELECT 1 FROM unnest(c.source_ids) s(id)
                      WHERE s.id NOT IN (SELECT id FROM approved_sources));

CREATE TABLE IF NOT EXISTS digests (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    watch_id     bigint NOT NULL REFERENCES watches(id),
    owner        text   NOT NULL REFERENCES app_users(username),
    period_from  timestamptz NOT NULL,
    period_to    timestamptz NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    markdown     text   NOT NULL,                 -- the page, as shown
    change_ids   bigint[] NOT NULL DEFAULT '{}',  -- what it was built from
    dropped      jsonb  NOT NULL DEFAULT '[]',    -- sentences the checker removed, with reasons
    model        text,
    tokens_in    integer NOT NULL DEFAULT 0,
    tokens_out   integer NOT NULL DEFAULT 0,
    cost_usd     numeric(12, 8) NOT NULL DEFAULT 0
);

GRANT SELECT ON approved_changes TO market_agent;
GRANT SELECT ON watches, notifications TO market_agent;
GRANT SELECT, INSERT ON digests TO market_agent;
GRANT INSERT ON delivery_log TO market_agent;
