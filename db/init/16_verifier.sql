-- Migration 16: the verifier agent's verdicts (Domen, 2026-12-05: "implement verifier agent").
--
-- The citation checker (code) proves that a sentence's NUMBER belongs to the item it cites.
-- The verifier (a second model) judges whether the sentence's MEANING follows from that item:
-- "lowest" vs "highest", the right day, the right unit, no invented cause.
-- One row per judged sentence, append-only, so every removal can be explained later.
CREATE TABLE IF NOT EXISTS verifier_log (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    call_id     uuid        NOT NULL,          -- one verifier call judges several sentences; = llm_usage.run_id
    at          timestamptz NOT NULL DEFAULT now(),
    kind        text        NOT NULL CHECK (kind IN ('ask', 'digest', 'trap')),
    ref         text,                          -- ask run_id, digest watch/owner, or trap id
    n           integer     NOT NULL,          -- sentence number within the call
    sentence    text        NOT NULL,
    cited       text[]      NOT NULL DEFAULT '{}',   -- e.g. {claim:617,source:3}
    verdict     text        NOT NULL CHECK (verdict IN ('supported', 'partly', 'not_supported', 'not_verified')),
    reason      text,
    model       text        NOT NULL,
    latency_ms  integer
);
CREATE INDEX IF NOT EXISTS verifier_log_at ON verifier_log (at);

CREATE OR REPLACE FUNCTION verifier_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'verifier_log is append-only';
END $$;
DROP TRIGGER IF EXISTS verifier_log_no_change ON verifier_log;
CREATE TRIGGER verifier_log_no_change BEFORE UPDATE OR DELETE ON verifier_log
    FOR EACH ROW EXECUTE FUNCTION verifier_log_append_only();

GRANT SELECT, INSERT ON verifier_log TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
