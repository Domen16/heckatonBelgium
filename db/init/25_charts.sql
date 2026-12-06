-- 25: charts the Q&A agent makes. The model only picks WHAT to draw (series, period, aggregation, chart type);
-- code fetches the points from the approved views, and every point keeps its claim id, source and dates.
-- The app draws the chart from this data (Domen, 2026-12-06: "chart data plus spec, app draws it").
CREATE TABLE IF NOT EXISTS charts (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at  timestamptz NOT NULL DEFAULT now(),
    run_id      uuid,                       -- the /ask run that made it (= llm_usage.run_id)
    question    text,
    spec        jsonb NOT NULL,             -- {chart_type, series[], start, end, aggregation, title, axes}
    data        jsonb NOT NULL,             -- points, each with claim_id / source_id / dates
    markers     jsonb NOT NULL DEFAULT '[]',-- alerts (spikes, revisions) and documents on the same timeline
    sources     jsonb NOT NULL DEFAULT '[]',
    summary     jsonb NOT NULL DEFAULT '{}' -- min / max / average per series, with their citations
);
DROP TRIGGER IF EXISTS charts_no_change ON charts;
CREATE TRIGGER charts_no_change BEFORE UPDATE OR DELETE ON charts
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

GRANT SELECT, INSERT ON charts TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
