-- 23: tracking companies (and public bodies). Companies only: never people.
--
-- The graph's "organisation" bubbles are a mix: real companies (APG, Fluxys Belgium), but also countries,
-- groups ("households"), sites ("Doel 3") and roles ("managing director of ..."). Each bubble gets an
-- organisation type: by code where it is certain (TSOs, regulators, roles), else suggested by the small model.
-- Only company and public_body bubbles get a company profile and can be watched.
-- A person or a role at a company is flagged person_or_role and leaves the graph: the event stays, told
-- about the company ("E-Control fines a balancing service provider").

ALTER TABLE entity_flags DROP CONSTRAINT IF EXISTS entity_flags_flag_check;
ALTER TABLE entity_flags ADD CONSTRAINT entity_flags_flag_check CHECK (flag IN ('not_an_entity', 'person_or_role'));

CREATE TABLE IF NOT EXISTS org_types (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    entity_id  bigint NOT NULL REFERENCES entities(id),
    org_type   text NOT NULL CHECK (org_type IN ('company', 'public_body', 'group', 'place', 'asset',
                                                 'publication', 'person_or_role', 'other')),
    method     text NOT NULL CHECK (method IN ('code', 'llm', 'review')),
    model      text,
    actor      text NOT NULL,
    reason     text NOT NULL
);
DROP TRIGGER IF EXISTS org_types_no_change ON org_types;
CREATE TRIGGER org_types_no_change BEFORE UPDATE OR DELETE ON org_types
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- The latest type per bubble (a review row later simply wins over an llm row).
CREATE OR REPLACE VIEW current_org_types AS
    SELECT DISTINCT ON (entity_id) entity_id, org_type, method, model, actor, reason, at
    FROM org_types ORDER BY entity_id, id DESC;

-- Trackable companies: typed company / public body, not merged away, not flagged. A company with no verified
-- line yet is still listed (facts = 0): watching it means its first verified fact becomes an alert.
CREATE OR REPLACE VIEW companies AS
    SELECT e.id, e.name, e.kind, e.country, e.description, t.org_type, t.method AS typed_by,
           (SELECT count(*) FROM graph_lines g WHERE e.id IN (g.subject_cid, g.object_cid)) AS facts
    FROM entities e JOIN current_org_types t ON t.entity_id = e.id
    WHERE t.org_type IN ('company', 'public_body')
      AND canonical_entity(e.id) = e.id
      AND NOT EXISTS (SELECT 1 FROM flagged_entities f WHERE f.entity_id = e.id);

-- "Watch this company": a watch may name bubbles; only changes about them reach it.
ALTER TABLE watches ADD COLUMN IF NOT EXISTS companies bigint[] NOT NULL DEFAULT '{}';

GRANT SELECT, INSERT ON org_types TO market_agent;
GRANT SELECT ON org_types, current_org_types, companies TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
