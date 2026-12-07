-- 40: the Financial agent. Company financial facts (results, guidance, investment plans, capital increases, bonds,
-- dividends, ratings, deals), each with an exact quote. Companies only, never people.
-- Code checks: the quote is in the document, the value with its currency and scale is written in the quote, the
-- period's year(s) are written in the quote or document title, the company is named there. The verifier (gpt-5-mini)
-- then checks the meaning, including the metric (revenue is not EBITDA) and whether it is reported or guidance.

CREATE TABLE IF NOT EXISTS fin_facts (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at                timestamptz NOT NULL DEFAULT now(),
    source_id         bigint NOT NULL REFERENCES sources(id),
    chunk_id          bigint,
    company           text NOT NULL,             -- as written in the document
    company_id        bigint,                    -- a tracked company (companies view), when the name matches one
    metric            text NOT NULL CHECK (metric IN ('revenue', 'ebitda', 'ebit', 'net_profit', 'capex',
                          'investment_programme', 'rab', 'net_debt', 'dividend', 'capital_increase', 'bond_issue',
                          'loan', 'credit_rating', 'acquisition', 'regulated_return')),
    status            text NOT NULL CHECK (status IN ('reported', 'guidance', 'plan', 'transaction')),
    value             numeric,                   -- exactly as written (1.625 for "€1.625 billion"), or NULL
    unit              text,                      -- 'EUR billion', 'EUR million', '%', 'EUR per share' ...
    value_text        text,                      -- a rating ('A-', 'BBB+') or a range as written ('490-540')
    period            text NOT NULL,             -- as the document says it: 'FY2025', 'Q3 2026', 'H1 2026', '2027-2031'
    title             text NOT NULL,
    quote             text NOT NULL,
    verdict           text NOT NULL CHECK (verdict IN ('supported', 'partly', 'not_supported', 'quote_not_found',
                          'number_not_in_quote', 'period_not_written', 'company_not_named', 'not_verified')),
    verdict_reason    text,
    extractor_model   text,
    verifier_model    text,
    run_id            uuid,
    agent_version     int,
    dedup_key         text NOT NULL UNIQUE,
    supersedes        bigint UNIQUE REFERENCES fin_facts(id),
    correction_reason text,
    CHECK ((supersedes IS NULL) = (correction_reason IS NULL))
);
DROP TRIGGER IF EXISTS fin_facts_no_change ON fin_facts;
CREATE TRIGGER fin_facts_no_change BEFORE UPDATE OR DELETE ON fin_facts
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Visible facts: verified, latest version, from an approved and current document, from the latest reading of that
-- document by the latest agent version (nothing is deleted; a new version's reading replaces the earlier one).
CREATE OR REPLACE VIEW approved_fin_facts AS
    SELECT f.id, f.company, f.company_id, f.metric, f.status, f.value, f.unit, f.value_text, f.period, f.title,
           f.quote, f.source_id, f.chunk_id, s.publisher, s.title AS document, s.url, s.published_at,
           s.fetched_at AS learned_at, f.verdict_reason
    FROM fin_facts f JOIN approved_sources s ON s.id = f.source_id
    WHERE f.verdict = 'supported'
      AND f.source_id IN (SELECT id FROM current_document_sources)
      AND NOT EXISTS (SELECT 1 FROM fin_facts n WHERE n.supersedes = f.id)
      AND f.run_id = (SELECT x.run_id FROM fin_facts x WHERE x.source_id = f.source_id ORDER BY x.at DESC, x.id DESC
                      LIMIT 1)
      AND f.agent_version = (SELECT max(agent_version) FROM fin_facts);

INSERT INTO change_rules (name, params, description) VALUES
 ('financial_fact', '{"max_age_days":45}',
  'A verified company financial fact (results, guidance, investment plan, capital increase, bond, dividend, rating, '
  'deal) from a document published in the last 45 days. Notable for a tracked company, major when it is Elia '
  'guidance or a capital increase / bond of a tracked company; info otherwise.')
ON CONFLICT (name) DO NOTHING;

INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity)
VALUES ('financials', 'Company financials',
        'Results, guidance, investment plans, capital increases, bonds, dividends and ratings of grid and energy '
        'companies, each with its quote.', '{}', '{}', '{}', '{}', '{financial_fact}', '{}', 'info')
ON CONFLICT (key) DO NOTHING;

ALTER TABLE verifier_log DROP CONSTRAINT IF EXISTS verifier_log_kind_check;
ALTER TABLE verifier_log ADD CONSTRAINT verifier_log_kind_check
    CHECK (kind IN ('ask', 'digest', 'trap', 'graph', 'position', 'meeting', 'topic', 'technology', 'financial'));

GRANT SELECT ON fin_facts, approved_fin_facts TO market_agent, market_api;
GRANT INSERT ON fin_facts TO market_agent;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
