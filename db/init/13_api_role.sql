-- Migration 13: the REST API's own database login, `market_api` (least privilege).
--
-- What it may do is exactly what the platform's users may do through the API:
--   - read approved data only (the approved_* views), never raw claims/chunks/sources
--   - propose and change registry rows (the triggers still check roles + four-eyes,
--     with the API user set as app.actor) and read the approval history
--   - manage watches, mark notifications read, write digests and its LLM cost log
-- It may DELETE nothing. Its password is set by scripts\set_api_password.ps1.

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'market_api') THEN
        CREATE ROLE market_api NOLOGIN;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO market_api;

-- identity / permissions (user_can reads these)
GRANT SELECT ON roles, role_permissions TO market_api;
GRANT SELECT (username, display_name, role, job_title, products, regions, active, is_demo) ON app_users TO market_api;

-- approved data only
GRANT SELECT ON approved_sources, approved_claims, approved_chunks, approved_changes TO market_api;

-- registry: propose / approve / reject / disable / reopen (rules live in the triggers)
GRANT SELECT, INSERT, UPDATE ON source_registry TO market_api;
GRANT SELECT, INSERT ON source_approval_log TO market_api;   -- the log trigger writes here
GRANT SELECT ON collector_runs TO market_api;

-- change detector output + rules (read), watches + feed + digests
GRANT SELECT ON changes, change_rules, watch_templates TO market_api;
GRANT SELECT, INSERT, UPDATE ON watches TO market_api;
GRANT SELECT, INSERT ON notifications TO market_api;
GRANT UPDATE (read_at) ON notifications TO market_api;
GRANT SELECT, INSERT ON digests, delivery_log, llm_usage TO market_api;

-- identity columns need their sequences
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_api;
