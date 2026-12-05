-- Migration 14: evaluation runs, so the error rate can be tracked over time (per model, per day).
CREATE TABLE IF NOT EXISTS eval_runs (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at          timestamptz NOT NULL DEFAULT now(),
    model       text NOT NULL,
    questions   integer NOT NULL,
    passed      integer NOT NULL,
    error_rate  numeric(5, 4) NOT NULL,       -- failed / questions
    cost_usd    numeric(12, 8) NOT NULL DEFAULT 0,
    by_kind     jsonb NOT NULL DEFAULT '{}'   -- {"data": [7, 8], "document": [...], ...} = [passed, total]
);

CREATE TABLE IF NOT EXISTS eval_results (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      bigint NOT NULL REFERENCES eval_runs(id),
    qid         text NOT NULL,
    kind        text NOT NULL,
    question    text NOT NULL,
    answer      text,
    passed      boolean NOT NULL,
    reasons     text[] NOT NULL DEFAULT '{}', -- why it failed, e.g. 'missing 14:15'
    dropped     jsonb NOT NULL DEFAULT '[]',  -- sentences the citation checker removed
    cost_usd    numeric(12, 8) NOT NULL DEFAULT 0
);

GRANT SELECT, INSERT ON eval_runs, eval_results TO market_agent;
GRANT SELECT ON eval_runs, eval_results TO market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent;
