-- Migration 18: the knowledge graph (Domen, 2026-12-05: "a world model ... where things interconnect").
--
-- Bubbles = entities. Lines = relations. Every line is a CLAIM like any other fact here:
--   it keeps the document chunk it came from, an exact quote, three dates (happened, published, learned)
--   and the verifier's verdict. Lines from code (document -> product keyword, alert -> product) say so.
-- Append-only: nothing is updated or deleted; a wrong line is a rejected verdict, kept for the audit.

CREATE TABLE IF NOT EXISTS entities (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind        text NOT NULL CHECK (kind IN ('regulator', 'tso', 'organisation', 'product',
                                              'regulation', 'document', 'event')),
    name        text NOT NULL,
    country     text,
    description text,
    source_id   bigint,          -- documents: the source row; events: the first source of the alert
    change_id   bigint,          -- events: the alert (changes.id)
    created_at  timestamptz NOT NULL DEFAULT now(),
    created_by  text NOT NULL DEFAULT 'seed',     -- seed | resolver | code
    UNIQUE (kind, name)
);

-- "Commission de Régulation de l'Électricité et du Gaz" and "CREG" are the same bubble.
CREATE TABLE IF NOT EXISTS entity_aliases (
    alias_norm  text NOT NULL,   -- lower case, no accents or punctuation
    alias       text NOT NULL,
    entity_id   bigint NOT NULL REFERENCES entities(id),
    origin      text NOT NULL DEFAULT 'seed',     -- seed | rule | extractor
    PRIMARY KEY (alias_norm, entity_id)
);

CREATE TABLE IF NOT EXISTS relations (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subject_id     bigint NOT NULL REFERENCES entities(id),
    predicate      text NOT NULL CHECK (predicate IN ('publishes', 'decides_on', 'approves', 'consults_on',
                                                      'fines', 'applies_to', 'concerns', 'about_product',
                                                      'mentions')),
    object_id      bigint NOT NULL REFERENCES entities(id),
    detail         text,                          -- e.g. "EUR 150,000 fine under REMIT"
    origin         text NOT NULL CHECK (origin IN ('extracted', 'code')),
    chunk_id       bigint,                        -- the document part it came from
    source_id      bigint,                        -- the source row (documents and data fetches)
    change_id      bigint,                        -- for lines built from an alert
    quote          text NOT NULL,                 -- exact words from the source
    happened_at    timestamptz,                   -- when it happened, if the source says
    published_at   timestamptz,                   -- when the source published it
    learned_at     timestamptz NOT NULL DEFAULT now(),
    verdict        text NOT NULL CHECK (verdict IN ('supported', 'partly', 'not_supported', 'quote_not_found',
                                                    'not_verified', 'by_code')),
    verdict_reason text,
    extractor_model text,
    verifier_model  text,
    run_id         uuid,
    dedup_key      text NOT NULL UNIQUE           -- re-running the extractor adds nothing twice
);
CREATE INDEX IF NOT EXISTS relations_subject ON relations (subject_id);
CREATE INDEX IF NOT EXISTS relations_object ON relations (object_id);

CREATE OR REPLACE FUNCTION graph_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END $$;
DROP TRIGGER IF EXISTS relations_no_change ON relations;
CREATE TRIGGER relations_no_change BEFORE UPDATE OR DELETE ON relations
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();
DROP TRIGGER IF EXISTS entity_aliases_no_change ON entity_aliases;
CREATE TRIGGER entity_aliases_no_change BEFORE UPDATE OR DELETE ON entity_aliases
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();
DROP TRIGGER IF EXISTS entities_no_delete ON entities;
CREATE TRIGGER entities_no_delete BEFORE DELETE ON entities
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- What the graph shows: verified lines, from sources that are approved right now.
CREATE OR REPLACE VIEW approved_relations AS
    SELECT r.* FROM relations r
    WHERE r.verdict IN ('supported', 'by_code')
      AND (r.source_id IS NULL OR r.source_id IN (SELECT id FROM approved_sources))
      AND (r.change_id IS NULL OR r.change_id IN (SELECT id FROM approved_changes));

-- The verifier also judges graph lines.
ALTER TABLE verifier_log DROP CONSTRAINT IF EXISTS verifier_log_kind_check;
ALTER TABLE verifier_log ADD CONSTRAINT verifier_log_kind_check CHECK (kind IN ('ask', 'digest', 'trap', 'graph', 'position', 'meeting', 'topic'));  -- 24 and 27 add the last three

GRANT SELECT, INSERT ON entities, entity_aliases, relations TO market_agent;
GRANT SELECT ON approved_relations TO market_agent;
GRANT SELECT ON entities, entity_aliases, approved_relations TO market_api;
GRANT SELECT ON relations TO market_api;      -- audit: rejected lines with their reasons
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent;

-- Seed: the bubbles we already know, with their other names.
INSERT INTO entities (kind, name, country, description) VALUES
  ('regulator', 'CREG', 'BE', 'Belgian federal energy regulator'),
  ('regulator', 'ACER', 'EU', 'EU Agency for the Cooperation of Energy Regulators'),
  ('regulator', 'E-Control', 'AT', 'Austrian energy regulator'),
  ('regulator', 'European Commission', 'EU', 'Executive of the European Union'),
  ('tso', 'Elia', 'BE', 'Belgian transmission system operator'),
  ('tso', 'TenneT', 'NL', 'Dutch and German transmission system operator'),
  ('tso', '50Hertz', 'DE', 'German transmission system operator (Elia Group)'),
  ('organisation', 'ENTSO-E', 'EU', 'European network of transmission system operators for electricity'),
  ('product', 'aFRR', NULL, 'automatic Frequency Restoration Reserve'),
  ('product', 'mFRR', NULL, 'manual Frequency Restoration Reserve'),
  ('product', 'FCR', NULL, 'Frequency Containment Reserve'),
  ('product', 'imbalance', NULL, 'imbalance price and system imbalance'),
  ('product', 'day-ahead', NULL, 'day-ahead electricity market'),
  ('product', 'intraday', NULL, 'intraday electricity market'),
  ('regulation', 'REMIT', 'EU', 'Regulation (EU) No 1227/2011 on wholesale energy market integrity and transparency'),
  ('regulation', 'Electricity Balancing Guideline', 'EU', 'Commission Regulation (EU) 2017/2195 (EB GL)')
ON CONFLICT (kind, name) DO NOTHING;

INSERT INTO entity_aliases (alias_norm, alias, entity_id)
SELECT a.norm, a.alias, e.id FROM (VALUES
  ('creg', 'CREG', 'regulator', 'CREG'),
  ('commission for electricity and gas regulation', 'Commission for Electricity and Gas Regulation', 'regulator', 'CREG'),
  ('commission de regulation de l electricite et du gaz', 'Commission de Régulation de l''Électricité et du Gaz', 'regulator', 'CREG'),
  ('commissie voor de regulering van de elektriciteit en het gas', 'Commissie voor de Regulering van de Elektriciteit en het Gas', 'regulator', 'CREG'),
  ('acer', 'ACER', 'regulator', 'ACER'),
  ('agency for the cooperation of energy regulators', 'Agency for the Cooperation of Energy Regulators', 'regulator', 'ACER'),
  ('european union agency for the cooperation of energy regulators', 'European Union Agency for the Cooperation of Energy Regulators', 'regulator', 'ACER'),
  ('e control', 'E-Control', 'regulator', 'E-Control'),
  ('e control austria', 'E-Control Austria', 'regulator', 'E-Control'),
  ('european commission', 'European Commission', 'regulator', 'European Commission'),
  ('ec', 'EC', 'regulator', 'European Commission'),
  ('elia', 'Elia', 'tso', 'Elia'),
  ('elia transmission belgium', 'Elia Transmission Belgium', 'tso', 'Elia'),
  ('elia system operator', 'Elia System Operator', 'tso', 'Elia'),
  ('elia group', 'Elia Group', 'tso', 'Elia'),
  ('tennet', 'TenneT', 'tso', 'TenneT'),
  ('50hertz', '50Hertz', 'tso', '50Hertz'),
  ('entso e', 'ENTSO-E', 'organisation', 'ENTSO-E'),
  ('afrr', 'aFRR', 'product', 'aFRR'),
  ('automatic frequency restoration reserve', 'automatic Frequency Restoration Reserve', 'product', 'aFRR'),
  ('mfrr', 'mFRR', 'product', 'mFRR'),
  ('manual frequency restoration reserve', 'manual Frequency Restoration Reserve', 'product', 'mFRR'),
  ('fcr', 'FCR', 'product', 'FCR'),
  ('frequency containment reserve', 'Frequency Containment Reserve', 'product', 'FCR'),
  ('imbalance', 'imbalance', 'product', 'imbalance'),
  ('imbalance price', 'imbalance price', 'product', 'imbalance'),
  ('imbalance settlement', 'imbalance settlement', 'product', 'imbalance'),
  ('day ahead', 'day-ahead', 'product', 'day-ahead'),
  ('day ahead market', 'day-ahead market', 'product', 'day-ahead'),
  ('intraday', 'intraday', 'product', 'intraday'),
  ('intraday market', 'intraday market', 'product', 'intraday'),
  ('remit', 'REMIT', 'regulation', 'REMIT'),
  ('regulation eu no 1227 2011', 'Regulation (EU) No 1227/2011', 'regulation', 'REMIT'),
  ('electricity balancing guideline', 'Electricity Balancing Guideline', 'regulation', 'Electricity Balancing Guideline'),
  ('eb gl', 'EB GL', 'regulation', 'Electricity Balancing Guideline'),
  ('ebgl', 'EBGL', 'regulation', 'Electricity Balancing Guideline')
) AS a(norm, alias, kind, name)
JOIN entities e ON e.kind = a.kind AND e.name = a.name
ON CONFLICT DO NOTHING;

-- No emptying either (one reset was done on 5 Dec, before any reader, after a 3-chunk trial run).
CREATE OR REPLACE FUNCTION graph_no_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% may not be emptied: the graph is append-only', TG_TABLE_NAME;
END $$;
DROP TRIGGER IF EXISTS relations_no_truncate ON relations;
CREATE TRIGGER relations_no_truncate BEFORE TRUNCATE ON relations
    FOR EACH STATEMENT EXECUTE FUNCTION graph_no_truncate();
DROP TRIGGER IF EXISTS entities_no_truncate ON entities;
CREATE TRIGGER entities_no_truncate BEFORE TRUNCATE ON entities
    FOR EACH STATEMENT EXECUTE FUNCTION graph_no_truncate();
