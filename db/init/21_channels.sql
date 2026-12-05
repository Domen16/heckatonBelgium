-- 21: delivery channels (feed, log, email, Teams, WhatsApp) and chat identity.
--
-- One "messenger" shape (common/channels.py): watches and digests say WHO and WHICH channel;
-- the channel does the rest. Secrets (Teams webhook URLs, WhatsApp tokens) are NEVER stored here:
-- they live in .env, and rows only name which one was used ("teams:default", "teams:ana").

-- More channels a watch may use. 'log' = write what would be sent, send nothing (tests, demos).
ALTER TABLE watches DROP CONSTRAINT IF EXISTS watches_channel_check;
ALTER TABLE watches ADD CONSTRAINT watches_channel_check
    CHECK (channel IN ('feed', 'log', 'email', 'teams', 'whatsapp'));

-- What happened to each delivery (older rows: status NULL = the stub era).
ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS status    text;      -- sent / failed / simulated / stub / skipped
ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS target    text;      -- which webhook/number, by NAME only
ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS detail    text;      -- HTTP status, error, reason
ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS kind      text;      -- alert / digest / answer
ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS change_id bigint;
ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS digest_id bigint;
ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS payload   jsonb;     -- the card / message as sent (no secrets)
ALTER TABLE delivery_log ALTER COLUMN watch_id DROP NOT NULL;          -- chat answers have no watch

-- Who is who in a chat app: a Teams user id or a WhatsApp number belongs to ONE app user.
-- Unknown senders get nothing but "ask your admin to link your account".
CREATE TABLE IF NOT EXISTS user_channels (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username    text NOT NULL REFERENCES app_users(username),
    channel     text NOT NULL CHECK (channel IN ('teams', 'whatsapp', 'email')),
    external_id text NOT NULL,                 -- Teams AAD object id / WhatsApp number (E.164) / email address
    active      boolean NOT NULL DEFAULT true,
    linked_by   text NOT NULL,                 -- the admin who linked it
    linked_at   timestamptz NOT NULL DEFAULT now(),
    note        text
);
CREATE UNIQUE INDEX IF NOT EXISTS user_channels_one_owner ON user_channels (channel, external_id) WHERE active;

-- Every chat question and what we answered (or refused), for audit and cost.
CREATE TABLE IF NOT EXISTS chat_messages (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at          timestamptz NOT NULL DEFAULT now(),
    channel     text NOT NULL,
    sender      text NOT NULL,                 -- as the chat app gave it
    username    text,                          -- NULL = unknown sender
    question    text NOT NULL,
    reply       text NOT NULL,
    status      text NOT NULL CHECK (status IN ('answered', 'unknown_sender', 'no_permission', 'refused', 'error')),
    run_id      text,
    cost_usd    numeric NOT NULL DEFAULT 0
);

GRANT SELECT, INSERT ON delivery_log TO market_agent, market_api;
GRANT SELECT ON user_channels TO market_agent;
GRANT SELECT, INSERT, UPDATE (active) ON user_channels TO market_api;
GRANT SELECT, INSERT ON chat_messages TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;

-- Demo links (fake numbers/ids, clearly marked): Ana on WhatsApp and Teams, Bram on WhatsApp.
INSERT INTO user_channels (username, channel, external_id, linked_by, note)
SELECT u, c, x, 'admin', 'demo link (fake id)' FROM (VALUES
    ('ana',  'whatsapp', '+32470000001'),
    ('ana',  'teams',    'demo-aad-ana'),
    ('bram', 'whatsapp', '+32470000002')) AS v(u, c, x)
WHERE EXISTS (SELECT 1 FROM app_users WHERE username = v.u)
  AND NOT EXISTS (SELECT 1 FROM user_channels WHERE channel = v.c AND external_id = v.x);
