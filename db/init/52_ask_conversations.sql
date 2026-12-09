-- 52: Saved Ask conversations, like a normal chat app (Domen, 2026-12-09).
--   ask_conversations  one per chat: owner, title (first question, can be renamed), pinned
--   ask_turns          each question with the full checked answer the user saw (sentences, removed, verifier)
--   A follow-up ("and on 4 December?") is first rewritten into a standalone question (asked_as), which then goes
--   through the normal Ask path: tools on approved data, citation check, verifier. Only the owner sees a conversation.
-- Safe to re-run.

CREATE TABLE IF NOT EXISTS ask_conversations (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner       text NOT NULL REFERENCES app_users(username),
    title       text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
    pinned      boolean NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ask_conversations_owner_idx ON ask_conversations (owner, pinned DESC, updated_at DESC);

CREATE TABLE IF NOT EXISTS ask_turns (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id bigint NOT NULL REFERENCES ask_conversations(id) ON DELETE CASCADE,
    question        text NOT NULL,           -- as typed
    asked_as        text NOT NULL,           -- the standalone question the agent answered
    run_id          uuid,
    result          jsonb NOT NULL,          -- the /ask result as shown
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ask_turns_conv_idx ON ask_turns (conversation_id, id);

GRANT SELECT, INSERT, UPDATE, DELETE ON ask_conversations, ask_turns TO market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_api;
