-- 55: Collect groups (2026-12-10). Every source belongs to one group, so the collector can run one kind of source on
-- its own and the daily run can be split:
--
--   market       numbers: prices, volumes, generation, outages, weather, commodity tables (Elia, ENTSO-E, JAO, ...)
--   regulation   regulators, legislators and public bodies: publications, consultations, legal texts
--   companies    TSOs, DSOs, gas and grid companies' own pages, procurement notices (TED)
--   news         trade press and industry associations
--
--   python -m collector collect market|regulation|companies|news      one group (only the sources that are due)
--
-- A new source gets a group from simple rules (below, same as the trigger) and an approver can change it.
-- Safe to re-run.

ALTER TABLE source_registry ADD COLUMN IF NOT EXISTS collect_group text;

-- registry_guard needs a named actor for any UPDATE; collect_group is not part of registry_approved_part(), so setting
-- it changes no approval and writes no approval-log row.
SELECT set_config('app.actor', 'claude-setup', false);

CREATE OR REPLACE FUNCTION source_default_group(typ text, cfg jsonb) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE
        WHEN typ = 'custom' AND cfg->>'adapter' IN ('elia_ods134', 'dataset_table', 'elia_outages', 'grid_intel',
                                                     'grid_intel_agents', 'json_series', 'entsoe') THEN 'market'
        WHEN typ = 'custom' AND cfg->>'adapter' IN ('consultations', 'document_list') THEN 'regulation'
        WHEN typ = 'custom' AND cfg->>'adapter' = 'ted_search' THEN 'companies'
        ELSE 'news'
    END
$$;

-- the current sources, by hand where the rule would guess wrong
UPDATE source_registry SET collect_group = v.g
FROM (VALUES (6, 'regulation'), (7, 'regulation'), (12, 'regulation'), (62, 'regulation'), (63, 'regulation'),
             (91, 'regulation'), (94, 'regulation'), (95, 'regulation'), (96, 'regulation'),
             (65, 'companies'), (72, 'companies'), (90, 'companies'), (97, 'companies'), (98, 'companies'),
             (99, 'companies'), (100, 'companies')) AS v(id, g)
WHERE source_registry.id = v.id AND source_registry.collect_group IS NULL;

UPDATE source_registry SET collect_group = source_default_group(type, config) WHERE collect_group IS NULL;

CREATE OR REPLACE FUNCTION source_registry_group() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.collect_group IS NULL THEN
        NEW.collect_group := source_default_group(NEW.type, NEW.config);
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS source_registry_group ON source_registry;
CREATE TRIGGER source_registry_group BEFORE INSERT OR UPDATE ON source_registry
    FOR EACH ROW EXECUTE FUNCTION source_registry_group();

ALTER TABLE source_registry ALTER COLUMN collect_group SET NOT NULL;
ALTER TABLE source_registry DROP CONSTRAINT IF EXISTS source_registry_collect_group_check;
ALTER TABLE source_registry ADD CONSTRAINT source_registry_collect_group_check
    CHECK (collect_group IN ('market', 'regulation', 'companies', 'news'));
