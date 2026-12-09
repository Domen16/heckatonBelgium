-- 53: Persona management and personalised workspaces (2026-12-09).
--
--   user_profiles      what ONE person chose at onboarding: persona, markets, countries, products, followed companies,
--                      technologies and topics, briefing frequency and their own widget layout. One row per user;
--                      the user changes it later in Settings.
--   user_profile_log   append-only history of every change (who, when, what it was before)
--
-- The persona definitions themselves are NOT in the database: they live in common/personas.json (one reviewed file,
-- validated by common/personas.py), so adding or changing a persona is a config change, not a migration.
--
-- Personalisation is separate from access control. A profile never grants a permission: what a user may do is still
-- app_users.role + user_can() (migration 06). The API writes a profile only for the logged-in user themselves.
-- Safe to re-run.

CREATE TABLE IF NOT EXISTS user_profiles (
    username            text PRIMARY KEY REFERENCES app_users(username),
    persona             text NOT NULL CHECK (persona ~ '^[a-z][a-z0-9_]{1,40}$'),   -- a key of common/personas.json
    markets             text[] NOT NULL DEFAULT '{}',
    countries           text[] NOT NULL DEFAULT '{}',
    products            text[] NOT NULL DEFAULT '{}',
    companies           bigint[] NOT NULL DEFAULT '{}',     -- company ids (GET /companies)
    technologies        text[] NOT NULL DEFAULT '{}',       -- topic keys under 'technology' (GET /technology)
    topics              text[] NOT NULL DEFAULT '{}',       -- topic keys (GET /topics)
    briefing_frequency  text NOT NULL DEFAULT 'daily' CHECK (briefing_frequency IN ('shift', 'daily', 'weekly', 'off')),
    widgets             jsonb,                              -- NULL = the persona's layout; else [{"type", "title", "params", "hidden"}]
    onboarded_at        timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    is_demo             boolean NOT NULL DEFAULT false      -- seeded synthetic demo profile, not a real person's choice
);

CREATE TABLE IF NOT EXISTS user_profile_log (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at        timestamptz NOT NULL DEFAULT now(),
    username  text NOT NULL,
    by_user   text NOT NULL,
    action    text NOT NULL CHECK (action IN ('onboarded', 'updated', 'layout', 'reset_layout')),
    before    jsonb,
    after     jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS user_profile_log_user_idx ON user_profile_log (username, id DESC);

-- append-only history, like the other logs
DROP TRIGGER IF EXISTS user_profile_log_no_change ON user_profile_log;
CREATE TRIGGER user_profile_log_no_change BEFORE UPDATE OR DELETE ON user_profile_log
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Every insert or change of a profile is logged by the database, so no code path can skip the history.
CREATE OR REPLACE FUNCTION user_profiles_log() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    actor text := coalesce(nullif(current_setting('app.actor', true), ''), NEW.username);
    act text;
BEGIN
    IF TG_OP = 'INSERT' THEN
        act := 'onboarded';
    ELSIF OLD.widgets IS DISTINCT FROM NEW.widgets
          AND (to_jsonb(OLD) - 'widgets' - 'updated_at') = (to_jsonb(NEW) - 'widgets' - 'updated_at') THEN
        act := CASE WHEN NEW.widgets IS NULL THEN 'reset_layout' ELSE 'layout' END;
    ELSE
        act := 'updated';
    END IF;
    INSERT INTO user_profile_log (username, by_user, action, before, after)
    VALUES (NEW.username, actor, act, CASE WHEN TG_OP = 'UPDATE' THEN to_jsonb(OLD) END, to_jsonb(NEW));
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS user_profiles_logged ON user_profiles;
CREATE TRIGGER user_profiles_logged AFTER INSERT OR UPDATE ON user_profiles
    FOR EACH ROW EXECUTE FUNCTION user_profiles_log();

GRANT SELECT, INSERT, UPDATE ON user_profiles TO market_api;     -- no DELETE: a profile is changed, never removed
GRANT SELECT, INSERT ON user_profile_log TO market_api;
GRANT SELECT ON user_profiles TO market_agent;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_api;

-- ---------------------------------------------------------------- synthetic demo accounts and profiles
-- Demo accounts only (app_users.is_demo = true, identity not verified) so every persona can be shown. Their
-- profiles are labelled is_demo. Real users choose their own profile at first login (/onboarding).
INSERT INTO app_users (username, display_name, role, job_title, products, regions) VALUES
    ('mia',  'Mia (demo)',  'viewer', 'Market Engineer (demo persona)',            '{imbalance,aFRR,mFRR}', '{BE}'),
    ('sven', 'Sven (demo)', 'viewer', 'System Engineer (demo persona)',            '{}',                    '{BE}'),
    ('cleo', 'Cleo (demo)', 'viewer', 'Close-to-Real-Time Engineer (demo persona)', '{day-ahead}',          '{BE}')
ON CONFLICT (username) DO NOTHING;

SELECT set_config('app.actor', 'demo-seed (migration 53)', false);   -- the log names the seed, not the user
INSERT INTO user_profiles (username, persona, markets, countries, products, companies, technologies, topics,
                           briefing_frequency, is_demo)
SELECT v.u, v.p, v.m, v.c, v.pr,
       coalesce((SELECT array_agg(id) FROM (SELECT DISTINCT ON (lower(name)) id FROM companies WHERE name = ANY(v.co)
                                            ORDER BY lower(name), facts DESC NULLS LAST, id) one_per_name), '{}'),
       v.t, v.tp, v.f, true
FROM (VALUES
    ('mia',   'market_engineer',        '{balancing_energy,imbalance_settlement,balancing_capacity}'::text[], '{BE,NL,FR,DE}'::text[],
              '{imbalance,aFRR,mFRR,FCR}'::text[], '{Elia,TenneT}'::text[], '{storage}'::text[],
              '{balancing,afrr,mfrr,outages}'::text[], 'shift'),
    ('chloe', 'market_analyst',         '{balancing_energy,imbalance_settlement,day_ahead,cross_border_capacity}', '{BE,NL,FR,DE,EU}',
              '{imbalance,day-ahead,aFRR,mFRR}', '{Elia,CREG,ACER}', '{storage,offshore_hvdc,solar}',
              '{balancing,generation,demand,network_codes}', 'daily'),
    ('bram',  'stakeholder_manager',    '{balancing_capacity,balancing_energy}', '{BE,EU}',
              '{aFRR,mFRR,FCR}', '{Elia,CREG,"Fluxys Belgium",smartEn,WindEurope,ENTSO-E}', '{storage,electrification}',
              '{network_codes,flexibility,balancing}', 'weekly'),
    ('ana',   'market_product_manager', '{balancing_capacity,balancing_energy}', '{BE,NL,FR,DE,AT}',
              '{aFRR}', '{CREG,ACER}', '{storage}', '{afrr,network_codes}', 'daily'),
    ('rita',  'regulatory_expert',      '{balancing_energy,capacity_mechanism}', '{BE,EU}',
              '{aFRR,mFRR,imbalance}', '{CREG,ACER,"European Commission"}', '{}', '{network_codes,remit,tariffs,crm}', 'weekly'),
    ('sven',  'system_engineer',        '{cross_border_capacity}', '{BE,NL,FR,DE,GB}',
              '{}', '{Elia,Coreso}', '{grid_tech,offshore_hvdc}', '{outages,congestion,generation}', 'shift'),
    ('cleo',  'c2rt_engineer',          '{day_ahead,cross_border_capacity}', '{BE,NL,FR,DE}',
              '{day-ahead,imbalance}', '{Elia}', '{solar,offshore_hvdc}', '{outages,generation,demand}', 'shift')
) AS v(u, p, m, c, pr, co, t, tp, f)
WHERE EXISTS (SELECT 1 FROM app_users a WHERE a.username = v.u)
ON CONFLICT (username) DO NOTHING;
