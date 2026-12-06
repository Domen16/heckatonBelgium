-- 32: the Infrastructure & procurement agent (TED, EU public procurement). Plain code, no model, $0.
--   procurement_notices  one row per TED notice: buyer, title, CPV codes, value (only as stated), deadline,
--                        award (winner, date), links. Each notice is also a document (sources + chunks), so Ask
--                        can search it and cite it. Append-only: TED publishes changes as new notices.
--   rules                procurement_deadline (an open tender closes in the next 14 days) and procurement_award
--                        (a contract award by the Elia group). Watches route them by rule, publisher 'TED' and
--                        region (BE / DE).

CREATE TABLE IF NOT EXISTS procurement_notices (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    notice_id      text NOT NULL UNIQUE,                -- TED publication number, e.g. 779151-2026
    notice_type    text,                                -- cn-standard (call), can-standard (award), pin-*, ...
    buyer          text NOT NULL,                       -- the buyers, joined with '; '
    buyer_group    text,                                -- 'Elia group' when the buyer is Elia / 50Hertz
    country        text,                                -- buyer countries (ISO 3), joined with ', '
    title          text NOT NULL,
    cpv_codes      text[] NOT NULL DEFAULT '{}',
    value_eur      numeric,                             -- only when stated (> 1), in the stated currency
    currency       text,
    deadline       date,                                -- earliest deadline for tenders over the lots
    award_date     date,                                -- contract conclusion date, when stated
    winner         text,
    matched        text[] NOT NULL DEFAULT '{}',        -- why we keep it: elia_group / grid_equipment
    url            text NOT NULL,                       -- the notice on ted.europa.eu (English HTML)
    published_at   timestamptz,
    source_id      bigint NOT NULL REFERENCES sources(id),
    raw            jsonb NOT NULL,                      -- the API fields as returned
    collected_at   timestamptz NOT NULL DEFAULT now()
);
DROP TRIGGER IF EXISTS procurement_notices_no_change ON procurement_notices;
CREATE TRIGGER procurement_notices_no_change BEFORE UPDATE OR DELETE ON procurement_notices
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();
CREATE INDEX IF NOT EXISTS procurement_notices_deadline ON procurement_notices (deadline);

CREATE OR REPLACE VIEW approved_procurement_notices AS
    SELECT p.* FROM procurement_notices p WHERE p.source_id IN (SELECT id FROM approved_sources);

INSERT INTO change_rules (name, params, description) VALUES
 ('procurement_deadline', '{"days_ahead":14}',
  'An open TED tender (Elia group or grid equipment in BE/DE) closes in the next 14 days (notable).'),
 ('procurement_award', '{"max_age_days":60}',
  'A contract award notice by the Elia group (Elia, 50Hertz) published in the last 60 days (info; notable with a stated value).')
ON CONFLICT (name) DO NOTHING;

INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity)
VALUES ('grid-procurement', 'Grid procurement (TED)',
        'Elia group tenders and awards, and grid-equipment tenders in Belgium and Germany: deadlines and winners.',
        '{}', '{TED}', '{}', '{}', '{procurement_deadline,procurement_award}', '{}', 'info')
ON CONFLICT (key) DO NOTHING;

GRANT SELECT ON procurement_notices, approved_procurement_notices TO market_agent, market_api;
