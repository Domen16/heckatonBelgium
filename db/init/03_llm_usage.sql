-- Migration 03 (block 3): the EXPENSES layer. One row per model call.
-- run_id groups the calls that answered one question.
CREATE TABLE IF NOT EXISTS llm_usage (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      uuid        NOT NULL,
    at          timestamptz NOT NULL DEFAULT now(),
    model       text        NOT NULL,
    step        int         NOT NULL,          -- 1 = first call of the run
    question    text,
    tokens_in   int         NOT NULL,
    tokens_out  int         NOT NULL,          -- includes hidden reasoning tokens
    cost_usd    numeric(12, 8) NOT NULL         -- computed from prices in .env
);
CREATE INDEX IF NOT EXISTS llm_usage_at ON llm_usage (at);
