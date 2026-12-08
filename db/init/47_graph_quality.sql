-- Migration 47: graph quality monitoring and wiki page versions (Knowledge Graph agent, 2026-12-08).
--
-- graph_quality_runs   one row per run of `python -m agent graph check`: every deterministic check's count and up to
--                      25 example items. Comparing two rows gives the before / after of a cleanup. Append-only.
-- entity_wiki_versions one row each time an entity's verified facts change (`python -m agent graph wiki`): which
--                      facts it had, which ones are new. The page itself is built on read from verified data; this
--                      table is its history ("updated 3 times; new since last version: ..."). Append-only.

CREATE TABLE IF NOT EXISTS graph_quality_runs (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at        timestamptz NOT NULL DEFAULT now(),
    label     text,                      -- 'baseline', 'after cleanup', 'daily'
    metrics   jsonb NOT NULL,            -- {"duplicate_entities": 12, ...}
    checks    jsonb NOT NULL,            -- [{"key", "title", "severity", "count", "items": [...]}]
    totals    jsonb NOT NULL,            -- entities, lines, documents ... at the time
    rules_version int NOT NULL
);
DROP TRIGGER IF EXISTS graph_quality_runs_no_change ON graph_quality_runs;
CREATE TRIGGER graph_quality_runs_no_change BEFORE UPDATE OR DELETE ON graph_quality_runs
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE TABLE IF NOT EXISTS entity_wiki_versions (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at            timestamptz NOT NULL DEFAULT now(),
    entity_id     bigint NOT NULL REFERENCES entities(id),
    version       int NOT NULL,
    fingerprint   text NOT NULL,         -- hash of the fact ids, type and names: same hash = nothing new
    fact_ids      bigint[] NOT NULL,
    new_fact_ids  bigint[] NOT NULL,     -- facts not in the previous version
    type_key      text,
    canonical_key text,
    summary       text NOT NULL,         -- "3 new verified facts; type set to tso"
    UNIQUE (entity_id, version)
);
DROP TRIGGER IF EXISTS entity_wiki_versions_no_change ON entity_wiki_versions;
CREATE TRIGGER entity_wiki_versions_no_change BEFORE UPDATE OR DELETE ON entity_wiki_versions
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

GRANT SELECT, INSERT ON graph_quality_runs, entity_wiki_versions TO market_agent;
GRANT SELECT ON graph_quality_runs, entity_wiki_versions TO market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
