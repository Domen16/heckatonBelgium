-- Migration 06 (platform step 1): roles, permissions and demo users.
--
-- One map, in one place: role -> permissions. Everything else asks "may this user do X?".
-- At the hackathon: company AD/Entra groups map onto these roles (auth_group column),
-- and users come from the login instead of the demo rows below. The rules stay the same.

CREATE TABLE IF NOT EXISTS roles (
    name        text PRIMARY KEY,                 -- viewer | proposer | approver | admin
    description text NOT NULL,
    auth_group  text                              -- later: the AD/Entra group that grants this role
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role        text NOT NULL REFERENCES roles(name),
    permission  text NOT NULL CHECK (permission IN
                ('read', 'ask', 'propose', 'onboard', 'approve', 'manage_users', 'manage_keys')),
    PRIMARY KEY (role, permission)
);

CREATE TABLE IF NOT EXISTS app_users (
    username     text PRIMARY KEY,                -- what you type with --as (demo) / login id (later)
    display_name text NOT NULL,
    role         text NOT NULL REFERENCES roles(name),
    active       boolean NOT NULL DEFAULT true,
    -- the profile drives RELEVANCE later: what this person cares about
    job_title    text,
    products     text[] NOT NULL DEFAULT '{}',    -- e.g. {aFRR, mFRR, imbalance, day-ahead}
    regions      text[] NOT NULL DEFAULT '{}',    -- e.g. {BE, EU}
    is_demo      boolean NOT NULL DEFAULT true     -- demo accounts: identity is NOT verified
);

-- "May this user do X?" — the single question every rule asks.
CREATE OR REPLACE FUNCTION user_can(p_user text, p_permission text) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM app_users u JOIN role_permissions rp ON rp.role = u.role
        WHERE u.username = lower(p_user) AND u.active AND rp.permission = p_permission)
$$;

INSERT INTO roles (name, description) VALUES
    ('viewer',   'Reads data and asks the agent questions'),
    ('proposer', 'Also proposes new sources and runs the onboarding agent'),
    ('approver', 'Also approves, rejects and disables sources'),
    ('admin',    'Everything, plus users and API keys')
ON CONFLICT (name) DO NOTHING;

INSERT INTO role_permissions (role, permission) VALUES
    ('viewer', 'read'), ('viewer', 'ask'),
    ('proposer', 'read'), ('proposer', 'ask'), ('proposer', 'propose'), ('proposer', 'onboard'),
    ('approver', 'read'), ('approver', 'ask'), ('approver', 'propose'), ('approver', 'onboard'),
    ('approver', 'approve'),
    ('admin', 'read'), ('admin', 'ask'), ('admin', 'propose'), ('admin', 'onboard'),
    ('admin', 'approve'), ('admin', 'manage_users'), ('admin', 'manage_keys')
ON CONFLICT DO NOTHING;

INSERT INTO app_users (username, display_name, role, job_title, products, regions) VALUES
    ('ana',   'Ana',   'approver', 'aFRR product owner',     '{aFRR,imbalance}',            '{BE}'),
    ('bram',  'Bram',  'proposer', 'BSP account manager',    '{aFRR,mFRR,imbalance}',       '{BE}'),
    ('chloe', 'Chloé', 'viewer',   'Market analyst',         '{imbalance,day-ahead}',       '{BE,EU}'),
    ('admin', 'Admin', 'admin',    'Platform administrator', '{}',                          '{}'),
    ('domen', 'Domen', 'admin',    'Project lead',           '{aFRR,mFRR,imbalance,day-ahead}', '{BE,EU}'),
    -- not a person: the setup script that entered the first sources today (proposer only)
    ('claude-setup', 'Setup script (Claude)', 'proposer', 'automation', '{}', '{}')
ON CONFLICT (username) DO NOTHING;
