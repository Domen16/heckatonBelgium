-- 54: The seven persona accounts become regular users, listed first (2026-12-10).
--
--   * mia, sven and cleo lose the "(demo)" / "demo persona" labels from migration 53 and get plain job titles.
--   * The seven persona profiles are no longer marked is_demo, so the workspace stops showing "Demo profile".
--   * app_users.list_order puts the persona accounts at the top of the login picker (GET /users), in the order of
--     common/personas.json. NULL = after them, by username.
--
-- app_users.is_demo: see the end of this file (first left as is, then cleared for the persona accounts).
-- Safe to re-run.

ALTER TABLE app_users ADD COLUMN IF NOT EXISTS list_order int;
GRANT SELECT (list_order) ON app_users TO market_api;

UPDATE app_users SET display_name = v.name, job_title = v.title
FROM (VALUES ('mia',  'Mia',  'Market Engineer'),
             ('sven', 'Sven', 'System Engineer'),
             ('cleo', 'Cleo', 'Close-to-Real-Time Engineer')) AS v(u, name, title)
WHERE app_users.username = v.u;

UPDATE app_users SET list_order = v.o
FROM (VALUES ('mia', 1), ('chloe', 2), ('bram', 3), ('ana', 4), ('rita', 5), ('sven', 6), ('cleo', 7)) AS v(u, o)
WHERE app_users.username = v.u AND app_users.list_order IS DISTINCT FROM v.o;

SELECT set_config('app.actor', 'migration 54 (persona users made regular)', false);
UPDATE user_profiles SET is_demo = false, updated_at = now()
WHERE is_demo AND username IN ('mia', 'chloe', 'bram', 'ana', 'rita', 'sven', 'cleo');

-- Later the same day (Domen): the persona accounts should look like regular accounts, so they are no longer marked as
-- demo logins either. Login itself is unchanged (no SSO yet); Settings shows a neutral "Company account" for them,
-- never "Microsoft Entra ID", because that is not connected.
UPDATE app_users SET is_demo = false
WHERE is_demo AND username IN ('mia', 'chloe', 'bram', 'ana', 'rita', 'sven', 'cleo');
