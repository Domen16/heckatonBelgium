-- Organisations behind the "market world" feeds, and their feeds as their OWN sources (company_sources), so the
-- Companies agent reads them as the organisation's own positions (own_source = true). Domen, 2026-12-07.
-- Safe to re-run: add_company reuses an existing bubble, and a link that exists is not added again.
BEGIN;
CREATE TEMP TABLE org_feed (name text, country text, description text, registry_id bigint, kind text,
                            public_body boolean) ON COMMIT DROP;
INSERT INTO org_feed VALUES
 ('Energy Storage Europe', 'EU', 'European energy storage industry association (EASE)', 61, 'positions', false),
 ('WindEurope', 'EU', 'European wind energy industry association', 60, 'positions', false),
 ('EU DSO Entity', 'EU', 'EU body of distribution system operators (flexibility, network codes, TSO-DSO cooperation)', 62, 'positions', false),
 ('Coreso', 'EU', 'Regional security coordinator for Central and Western Europe (Elia is a shareholder)', 65, 'news', false),
 ('GIGA Storage', 'BE', 'Belgian / Dutch developer of large battery storage parks', 66, 'news', false),
 ('CWaPE', 'BE', 'Walloon energy regulator', 63, 'news', true);

-- the bubble for each organisation (existing or new)
CREATE TEMP TABLE org_ids ON COMMIT DROP AS
    SELECT f.*, add_company('domen', f.name, f.country, f.description) AS entity_id FROM org_feed f;

-- regulators are public bodies, not companies
INSERT INTO org_types (entity_id, org_type, method, actor, reason)
SELECT entity_id, 'public_body', 'review', 'domen', 'regulator (Walloon energy regulator)'
FROM org_ids o WHERE o.public_body
  AND NOT EXISTS (SELECT 1 FROM current_org_types t WHERE t.entity_id = o.entity_id AND t.org_type = 'public_body');

INSERT INTO company_sources (company_id, registry_id, kind, added_by, note)
SELECT o.entity_id, o.registry_id, o.kind, 'domen', 'its own feed (market world sources, 2026-12-07)'
FROM org_ids o
WHERE NOT EXISTS (SELECT 1 FROM current_company_sources c WHERE c.company_id = o.entity_id AND c.registry_id = o.registry_id);

SELECT o.name, o.entity_id, o.registry_id FROM org_ids o ORDER BY o.name;
COMMIT;
