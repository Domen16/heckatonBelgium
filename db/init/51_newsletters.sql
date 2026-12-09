-- 51: Newsletters built from prompts (agent/agent/newsletter.py).
--   A newsletter belongs to one user and has sections; each section is a prompt in the user's own words
--   ("Tell me about CREG decisions on tariffs"). Each issue runs every section's prompt through the Ask agent for
--   the issue's period (same tools on approved data, citation check and verifier), and is sent by email.
--   newsletters          the settings: title, intro, how often, when, where to send
--   newsletter_sections  the prompts, in order
--   newsletter_issues    what was written and sent: per section the checked sentences, what was removed, the sources
-- Safe to re-run.

CREATE TABLE IF NOT EXISTS newsletters (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner       text NOT NULL REFERENCES app_users(username),
    title       text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
    intro       text CHECK (intro IS NULL OR length(intro) <= 600),
    cadence     text NOT NULL DEFAULT 'weekly' CHECK (cadence IN ('daily', 'weekly', 'manual')),
    send_hour   smallint NOT NULL DEFAULT 7 CHECK (send_hour BETWEEN 0 AND 23),    -- Brussels time
    weekday     smallint NOT NULL DEFAULT 1 CHECK (weekday BETWEEN 1 AND 7),       -- weekly: 1 = Monday
    channel     text NOT NULL DEFAULT 'email' CHECK (channel IN ('email', 'teams', 'log')),
    email       text CHECK (email IS NULL OR email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'), -- empty: the user's linked address
    active      boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS newsletters_owner_idx ON newsletters (owner);

CREATE TABLE IF NOT EXISTS newsletter_sections (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    newsletter_id bigint NOT NULL REFERENCES newsletters(id) ON DELETE CASCADE,
    position      smallint NOT NULL,
    title         text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
    prompt        text NOT NULL CHECK (length(prompt) BETWEEN 3 AND 600)
);
CREATE INDEX IF NOT EXISTS newsletter_sections_nl_idx ON newsletter_sections (newsletter_id, position);

CREATE TABLE IF NOT EXISTS newsletter_issues (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    newsletter_id bigint NOT NULL REFERENCES newsletters(id) ON DELETE CASCADE,
    owner         text NOT NULL,
    period_from   timestamptz NOT NULL,
    period_to     timestamptz NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    trigger       text NOT NULL DEFAULT 'manual' CHECK (trigger IN ('manual', 'schedule')),
    title         text NOT NULL,
    sections      jsonb NOT NULL,          -- [{title, prompt, question, sentences, removed, sources, empty, verified, cost_usd}]
    html          text NOT NULL,           -- the email as sent
    text_body     text NOT NULL,
    cost_usd      numeric(12, 8) NOT NULL DEFAULT 0,
    sent_at       timestamptz,
    delivery      jsonb                    -- {status, target, detail} from common/channels.py
);
CREATE INDEX IF NOT EXISTS newsletter_issues_nl_idx ON newsletter_issues (newsletter_id, created_at DESC);

ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS newsletter_issue_id bigint;

-- The API edits newsletters for their owner; the agent (scheduled runs) reads them and writes issues.
GRANT SELECT, INSERT, UPDATE, DELETE ON newsletters, newsletter_sections TO market_api;
GRANT SELECT, INSERT, UPDATE ON newsletter_issues TO market_api;
GRANT SELECT ON newsletters, newsletter_sections TO market_agent;
GRANT SELECT, INSERT, UPDATE ON newsletter_issues TO market_agent;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
