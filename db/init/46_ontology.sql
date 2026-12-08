-- Migration 46: the energy intelligence ontology (Knowledge Graph agent, 2026-12-08).
--
-- What kind of thing each graph entity is (company, TSO, regulator, country, commodity, technology, project,
-- regulation, ...), its canonical id, its names in several languages, and what each line means (SUPPLIES,
-- LOCATED_IN, REGULATED_BY, ...) with a verification status. The rules live in common/ontology.py; this file
-- stores their output and the two lists (entity_types, relation_types) that selftest_ontology compares with the code.
--
-- Nothing is overwritten. A classification is a ROW (who, how, why, how sure); a newer row supersedes it.
-- The agent may write rule-based rows only ('ontology-agent', method rule/seed). A person's correction (method
-- review) needs the approve permission, checked by the database like merges (migration 19).
-- Countries and regions are KEPT and typed (they were flagged by the earlier cleanup; those flags are lifted by
-- `python -m agent graph classify`, as new rows, and can be put back).

-- 1. More stored kinds, so the extractor can name places, commodities, technologies and projects.
ALTER TABLE entities DROP CONSTRAINT IF EXISTS entities_kind_check;
ALTER TABLE entities ADD CONSTRAINT entities_kind_check CHECK (kind IN (
    'regulator', 'tso', 'organisation', 'product', 'regulation', 'document', 'event',
    'place', 'commodity', 'technology', 'project'));

-- 2. The ontology's relation predicates next to the original nine.
ALTER TABLE relations DROP CONSTRAINT IF EXISTS relations_predicate_check;
ALTER TABLE relations ADD CONSTRAINT relations_predicate_check CHECK (predicate IN (
    'publishes', 'decides_on', 'approves', 'consults_on', 'fines', 'applies_to', 'concerns', 'about_product', 'mentions',
    'supplies', 'produces', 'depends_on', 'located_in', 'operates_in', 'connected_to', 'invests_in', 'regulated_by',
    'affects', 'owns', 'participates_in', 'uses_technology', 'published_by', 'supported_by'));

-- 3. Which language an alias is in (en, fr, nl, de); NULL = not known.
ALTER TABLE entity_aliases ADD COLUMN IF NOT EXISTS lang text;

-- 4. The taxonomy.
CREATE TABLE IF NOT EXISTS entity_types (
    key         text PRIMARY KEY,
    label       text NOT NULL,
    family      text NOT NULL CHECK (family IN ('actor', 'place', 'market', 'thing', 'rule', 'information', 'signal')),
    description text NOT NULL
);
INSERT INTO entity_types (key, label, family, description) VALUES
  ('company', 'Company', 'actor', 'A named company (utility, developer, manufacturer, trader)'),
  ('tso', 'Transmission system operator', 'actor', 'Operates a high-voltage transmission grid'),
  ('dso', 'Distribution system operator', 'actor', 'Operates a distribution grid'),
  ('regulator', 'Energy regulator', 'actor', 'National or EU energy regulatory authority'),
  ('eu_institution', 'EU institution', 'actor', 'Commission, Parliament, Council and their services'),
  ('government_body', 'Government body', 'actor', 'Government, ministry or public administration'),
  ('association', 'Association or network body', 'actor', 'Industry association, EU network body'),
  ('market_operator', 'Market or coordination operator', 'actor', 'Power exchange, NEMO, auction office, RCC'),
  ('media', 'Media or publication platform', 'actor', 'Trade press and publication platforms'),
  ('research_body', 'Research body', 'actor', 'Research centre, university, think tank'),
  ('organisation', 'Organisation (unclassified)', 'actor', 'A named organisation not yet typed further'),
  ('country', 'Country', 'place', 'A country (ISO 3166 code)'),
  ('region', 'Region', 'place', 'A region, sea basin, bidding zone or political union'),
  ('market', 'Market', 'market', 'A traded market timeframe (day-ahead, intraday)'),
  ('market_product', 'Market product', 'market', 'A balancing or market product (aFRR, mFRR, FCR)'),
  ('commodity', 'Commodity', 'thing', 'A traded or supplied commodity (gas, hydrogen, copper)'),
  ('technology', 'Technology', 'thing', 'An energy technology (HVDC, batteries, heat pumps)'),
  ('infrastructure_project', 'Infrastructure project', 'thing', 'A named grid, interconnector or plant project'),
  ('regulation', 'Regulation', 'rule', 'A law, network code, guideline or methodology'),
  ('regulatory_document', 'Regulatory document', 'information', 'A consultation, draft decision, position paper, report'),
  ('document', 'Document', 'information', 'A published document from an approved source'),
  ('topic', 'Topic', 'information', 'A subject from the topics agent''s list'),
  ('event', 'Event', 'signal', 'A dated event (data alert, decision, incident)'),
  ('risk', 'Risk', 'signal', 'A verified risk signal (geopolitics, supply)'),
  ('opportunity', 'Opportunity', 'signal', 'A verified opportunity signal (technology, market)')
ON CONFLICT (key) DO UPDATE SET label = EXCLUDED.label, family = EXCLUDED.family, description = EXCLUDED.description;

CREATE TABLE IF NOT EXISTS relation_types (
    key         text PRIMARY KEY,           -- SUPPLIES, LOCATED_IN, ...
    label       text NOT NULL,
    description text NOT NULL
);
INSERT INTO relation_types (key, label, description) VALUES
  ('SUPPLIES', 'supplies', 'A supplies a commodity, product or service to B'),
  ('PRODUCES', 'produces', 'A produces a commodity or output'),
  ('DEPENDS_ON', 'depends on', 'A depends on B (supply, technology, approval)'),
  ('LOCATED_IN', 'located in', 'A is located in a country or region'),
  ('OPERATES_IN', 'operates in', 'A operates in a country, region or market'),
  ('CONNECTED_TO', 'connected to', 'A is physically connected to B (grid, interconnector, pipeline)'),
  ('INVESTS_IN', 'invests in', 'A invests in a project or company'),
  ('REGULATED_BY', 'regulated by', 'A is decided, approved, consulted on or fined by B'),
  ('AFFECTS', 'affects', 'A (a rule, event or decision) affects B'),
  ('OWNS', 'owns', 'A owns B'),
  ('PARTICIPATES_IN', 'participates in', 'A participates in a market, project or body'),
  ('USES_TECHNOLOGY', 'uses technology', 'A uses a technology'),
  ('PUBLISHED_BY', 'published by', 'A document is published by B'),
  ('SUPPORTED_BY', 'supported by', 'A (a project, position or rule) is supported by B'),
  ('ABOUT', 'about', 'A document or rule is about B'),
  ('MENTIONS', 'mentions', 'A document names B (weakest link)')
ON CONFLICT (key) DO UPDATE SET label = EXCLUDED.label, description = EXCLUDED.description;

-- predicate as stored -> ontology relation type; inverted = the line reads the other way round
-- ("CREG publishes X" is "X PUBLISHED_BY CREG").
CREATE TABLE IF NOT EXISTS predicate_relation_types (
    predicate     text PRIMARY KEY,
    relation_type text NOT NULL REFERENCES relation_types(key),
    inverted      boolean NOT NULL
);
INSERT INTO predicate_relation_types (predicate, relation_type, inverted) VALUES
  ('publishes', 'PUBLISHED_BY', true), ('decides_on', 'REGULATED_BY', true), ('approves', 'REGULATED_BY', true),
  ('consults_on', 'REGULATED_BY', true), ('fines', 'REGULATED_BY', true), ('applies_to', 'AFFECTS', false),
  ('concerns', 'ABOUT', false), ('about_product', 'ABOUT', false), ('mentions', 'MENTIONS', false),
  ('supplies', 'SUPPLIES', false), ('produces', 'PRODUCES', false), ('depends_on', 'DEPENDS_ON', false),
  ('located_in', 'LOCATED_IN', false), ('operates_in', 'OPERATES_IN', false), ('connected_to', 'CONNECTED_TO', false),
  ('invests_in', 'INVESTS_IN', false), ('regulated_by', 'REGULATED_BY', false), ('affects', 'AFFECTS', false),
  ('owns', 'OWNS', false), ('participates_in', 'PARTICIPATES_IN', false), ('uses_technology', 'USES_TECHNOLOGY', false),
  ('published_by', 'PUBLISHED_BY', false), ('supported_by', 'SUPPORTED_BY', false)
ON CONFLICT (predicate) DO UPDATE SET relation_type = EXCLUDED.relation_type, inverted = EXCLUDED.inverted;

-- 5. Classifications: append-only, one row per decision.
CREATE TABLE IF NOT EXISTS entity_classifications (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at            timestamptz NOT NULL DEFAULT now(),
    entity_id     bigint NOT NULL REFERENCES entities(id),
    type_key      text NOT NULL REFERENCES entity_types(key),
    canonical_key text NOT NULL,              -- 'country:BE', 'org:elia', 'regulation:2019/943'
    country       text,                       -- ISO code: the country itself, or where a region / actor sits
    method        text NOT NULL CHECK (method IN ('seed', 'rule', 'review')),
    confidence    numeric(3, 2) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    actor         text NOT NULL,
    reason        text NOT NULL,
    rules_version int NOT NULL DEFAULT 1      -- bump in common/ontology.py when the rules change
);
CREATE INDEX IF NOT EXISTS entity_classifications_entity ON entity_classifications (entity_id, id DESC);
CREATE INDEX IF NOT EXISTS entity_classifications_key ON entity_classifications (canonical_key);
DROP TRIGGER IF EXISTS entity_classifications_no_change ON entity_classifications;
CREATE TRIGGER entity_classifications_no_change BEFORE UPDATE OR DELETE ON entity_classifications
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE OR REPLACE FUNCTION classification_check_actor() RETURNS trigger LANGUAGE plpgsql
    SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.actor = 'ontology-agent' THEN
        IF NEW.method IN ('rule', 'seed') THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'the ontology agent writes rule-based classifications only; a review needs an approver';
    END IF;
    IF NEW.method <> 'review' THEN
        RAISE EXCEPTION 'a person''s classification is a review (method = review)';
    END IF;
    IF NOT user_can(NEW.actor, 'approve') THEN
        RAISE EXCEPTION '% may not reclassify entities: that needs an approver', NEW.actor;
    END IF;
    IF NEW.actor <> lower(coalesce(nullif(current_setting('app.actor', true), ''), '')) THEN
        RAISE EXCEPTION 'actor % does not match the logged-in user (app.actor)', NEW.actor;
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS entity_classifications_actor ON entity_classifications;
CREATE TRIGGER entity_classifications_actor BEFORE INSERT ON entity_classifications
    FOR EACH ROW EXECUTE FUNCTION classification_check_actor();

-- The classification in force: a person's review beats any rule; otherwise the newest row.
CREATE OR REPLACE VIEW current_entity_classes AS
    SELECT DISTINCT ON (entity_id) entity_id, type_key, canonical_key, country, method, confidence, actor, reason, at,
           rules_version, id AS classification_id
    FROM entity_classifications
    ORDER BY entity_id, (method = 'review') DESC, id DESC;

-- 6. A lifted flag must really lift: flagged_entities (migration 19) took the newest flag row per entity but did not
-- look at `lifted`, so a lifted entity stayed hidden from companies, positions and the cleanup. Same columns.
CREATE OR REPLACE VIEW flagged_entities AS
    SELECT entity_id, flag, actor, reason, at FROM (
        SELECT DISTINCT ON (entity_id) entity_id, flag, actor, reason, at, lifted FROM entity_flags
        ORDER BY entity_id, id DESC) latest
    WHERE NOT latest.lifted;

-- 7. What consumers read (Strategic Impact agent, API, web). Current entities only: not merged away, not flagged.
-- (lines are counted in ONE pass over graph_lines: a per-entity subquery re-ran canonical_entity() millions of times)
CREATE OR REPLACE VIEW kg_entities AS
    WITH lc AS (SELECT x AS entity_id, count(*) AS n
                FROM graph_lines g, unnest(ARRAY[g.subject_cid, g.object_cid]) x GROUP BY x)
    SELECT e.id, e.kind, e.name, coalesce(c.type_key, 'organisation') AS type_key, t.label AS type_label,
           t.family, c.canonical_key, coalesce(c.country, e.country) AS country, c.confidence AS type_confidence,
           c.method AS type_method, c.reason AS type_reason, e.description, e.created_at, e.created_by,
           coalesce(lc.n, 0) AS lines
    FROM entities e
    LEFT JOIN current_entity_classes c ON c.entity_id = e.id
    LEFT JOIN entity_types t ON t.key = coalesce(c.type_key, 'organisation')
    LEFT JOIN lc ON lc.entity_id = e.id
    WHERE NOT EXISTS (SELECT 1 FROM active_merges m WHERE m.from_id = e.id)
      AND NOT EXISTS (SELECT 1 FROM flagged_entities f WHERE f.entity_id = e.id);

-- Every visible line with its ontology type and status. status: confirmed (by code from the source's metadata) |
-- verified (model-extracted, quote found by code, judged supported by a second model). Rejected and partly
-- supported lines are not here (see relations and GET /graph/rejected). Co-mention links ('inferred') are computed
-- by the API and never stored.
CREATE OR REPLACE VIEW kg_relations AS
    SELECT g.id, g.subject_cid AS subject_id, g.predicate, g.object_cid AS object_id,
           p.relation_type, p.inverted,
           CASE WHEN p.inverted THEN g.object_cid ELSE g.subject_cid END AS ontology_subject_id,
           CASE WHEN p.inverted THEN g.subject_cid ELSE g.object_cid END AS ontology_object_id,
           CASE WHEN g.verdict = 'by_code' THEN 'confirmed' ELSE 'verified' END AS status,
           CASE WHEN g.verdict = 'by_code' THEN 1.0 ELSE 0.9 END AS confidence,
           g.origin, g.verdict, g.verdict_reason, g.detail, g.quote, g.happened_at, g.published_at, g.learned_at,
           g.source_id, g.chunk_id, g.change_id, g.extractor_model, g.verifier_model
    FROM graph_lines g JOIN predicate_relation_types p ON p.predicate = g.predicate;

GRANT SELECT ON entity_types, relation_types, predicate_relation_types TO market_agent, market_api;
GRANT SELECT, INSERT ON entity_classifications TO market_agent, market_api;
GRANT SELECT ON current_entity_classes, kg_entities, kg_relations TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
