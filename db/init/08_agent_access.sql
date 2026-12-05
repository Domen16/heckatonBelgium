-- Migration 08 (platform step 3): the agent sees ONLY data from approved sources.
--
-- Two layers:
--   1. Views that filter on the registry: a row is visible only while its source's
--      registry entry is 'approved'. Disable a source -> its data disappears from the
--      views at once (nothing is deleted; history stays in the tables).
--   2. A separate database login for the agent, `market_agent`, that may read ONLY these
--      views (plus write its own cost log). Even a bug or a manipulated prompt cannot
--      read unapproved data: Postgres itself refuses.
-- The password is set outside this file (scripts\set_agent_password.ps1), never in git.

CREATE OR REPLACE VIEW approved_sources AS
    SELECT s.* FROM sources s
    JOIN source_registry r ON r.id = s.registry_id
    WHERE r.status = 'approved';

CREATE OR REPLACE VIEW approved_claims AS
    SELECT c.* FROM claims c
    WHERE c.source_id IN (SELECT id FROM approved_sources);

CREATE OR REPLACE VIEW approved_chunks AS
    SELECT ch.* FROM chunks ch
    WHERE ch.source_id IN (SELECT id FROM approved_sources);

-- Same as claims_as_of(), but over approved data only.
CREATE OR REPLACE FUNCTION claims_as_of_approved(as_of timestamptz)
RETURNS SETOF claims LANGUAGE sql STABLE AS $$
    SELECT DISTINCT ON (subject, predicate) *
    FROM approved_claims
    WHERE happened_at <= as_of AND learned_at <= as_of
    ORDER BY subject, predicate, happened_at DESC, learned_at DESC;
$$;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'market_agent') THEN
        CREATE ROLE market_agent NOLOGIN;   -- LOGIN + password are added by the script
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO market_agent;
GRANT SELECT ON approved_sources, approved_claims, approved_chunks TO market_agent;
GRANT SELECT (username, display_name, role, job_title, products, regions, active) ON app_users TO market_agent;
GRANT SELECT, INSERT ON llm_usage TO market_agent;
-- Note: no grant on sources, claims, chunks or source_registry. Those stay invisible.
