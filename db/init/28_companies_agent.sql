-- 28: the Companies agent (3 of 4: Sources, Topics, Companies, Markets). Companies only: never people.
-- Builds on 23 (company types) and 24 (company pages, positions, briefings):
--   * every position / statement / consultation response now has a topic from the Topics table (27) and a kind
--   * it may come from the company's own approved pages, or from an approved CREG / ACER / EC document that
--     names the company (then it is "reported by" that publisher, and the quote must say it is the company's view)
--   * corrections are new rows (supersedes), like everywhere else
--   * a company's stance on a topic that differs from its earlier stance becomes an alert (position_change);
--     a new verified statement becomes an info alert (company_statement)

ALTER TABLE positions ADD COLUMN IF NOT EXISTS topic_key text REFERENCES topics(key);
ALTER TABLE positions ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'position'
    CHECK (kind IN ('position', 'statement', 'consultation_response', 'proposal'));
ALTER TABLE positions ADD COLUMN IF NOT EXISTS supersedes bigint UNIQUE REFERENCES positions(id);
ALTER TABLE positions ADD COLUMN IF NOT EXISTS correction_reason text;
ALTER TABLE positions DROP CONSTRAINT IF EXISTS positions_correction_check;
ALTER TABLE positions ADD CONSTRAINT positions_correction_check CHECK ((supersedes IS NULL) = (correction_reason IS NULL));

-- The full view (24's approved_positions stays as it was, so re-running 24 still works): same first columns,
-- then topic, kind and whether it came from the company's own pages. Corrected rows are hidden.
CREATE OR REPLACE VIEW approved_company_positions AS
    SELECT p.id, p.at, canonical_entity(p.company_id) AS company_id, e.name AS company, p.topic, p.stance,
           p.statement, p.quote, p.source_id, s.publisher, s.title, s.url, coalesce(p.published_at, s.published_at)
           AS published_at, s.fetched_at AS learned_at, p.verdict, p.verdict_reason, p.chunk_id,
           p.topic_key, t.name AS topic_name, p.kind,
           EXISTS (SELECT 1 FROM current_company_sources l
                   WHERE l.company_id = canonical_entity(p.company_id) AND l.registry_id = s.registry_id) AS own_source
    FROM positions p
    JOIN approved_sources s ON s.id = p.source_id
    JOIN entities e ON e.id = canonical_entity(p.company_id)
    LEFT JOIN topics t ON t.key = p.topic_key
    WHERE p.verdict = 'supported'
      AND NOT EXISTS (SELECT 1 FROM positions n WHERE n.supersedes = p.id)
      AND NOT EXISTS (SELECT 1 FROM flagged_entities f WHERE f.entity_id = canonical_entity(p.company_id));

INSERT INTO change_rules (name, params, description) VALUES
 ('position_change', '{}',
  'A company''s verified stance on a topic differs from its earlier verified stance on the same topic (notable).'),
 ('company_statement', '{"max_age_days":90}',
  'A new verified position or statement of a tracked company, from a document published in the last 90 days (info).')
ON CONFLICT (name) DO NOTHING;

GRANT SELECT ON approved_company_positions TO market_agent, market_api;
