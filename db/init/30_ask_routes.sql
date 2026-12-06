-- 30: Ask routing. Before answering, code (or, when unsure, the small model) picks the question's intents; each
-- intent maps to 2-3 tools, and the answer model only sees those (plus search_documents as a fallback).
-- One row per answer: which route was taken and why, so a wrong answer can be traced to a wrong route.
CREATE TABLE IF NOT EXISTS ask_routes (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at        timestamptz NOT NULL DEFAULT now(),
    run_id    uuid NOT NULL,
    question  text NOT NULL,
    intents   text[] NOT NULL,
    tools     text[] NOT NULL,
    method    text NOT NULL CHECK (method IN ('rules', 'model', 'fallback')),
    evidence  jsonb NOT NULL DEFAULT '{}',      -- which words matched which intent; notes given to the model
    fixes     jsonb NOT NULL DEFAULT '[]'       -- code corrections after the answer (wrong extremes, citations)
);
DROP TRIGGER IF EXISTS ask_routes_no_change ON ask_routes;
CREATE TRIGGER ask_routes_no_change BEFORE UPDATE OR DELETE ON ask_routes
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

GRANT SELECT, INSERT ON ask_routes TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
