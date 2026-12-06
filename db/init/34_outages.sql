-- 34: the Outages agent (REMIT unavailability / urgent market messages). Plain code, no model, $0.
--   outage_feeds    which outage sources we know, and their state: proposed (waiting for approval), waiting for a
--                   credential (ENTSO-E), or rejected (terms do not allow automated reuse), with the reason
--   outage_events   one row per message VERSION (append-only): a later version of the same message is a new row.
--                   Parsed by code from the publisher's own fields: no model guesses MW or dates.
--   current_outages the latest version of each message
--   rules           outage_new (a new unplanned outage of 100 MW or more in BE or a neighbour) and
--                   outage_update (a later version extends the end or changes the MW by 50 or more)

CREATE TABLE IF NOT EXISTS outage_feeds (
    key          text PRIMARY KEY,
    name         text NOT NULL,
    provider     text NOT NULL,
    covers       text NOT NULL,                      -- what it publishes, in plain words
    zones        text[] NOT NULL DEFAULT '{}',
    status       text NOT NULL CHECK (status IN ('active', 'proposed', 'waiting_for_token', 'rejected')),
    registry_id  bigint REFERENCES source_registry(id),
    note         text,                               -- why it waits, or why it was rejected
    terms_note   text,
    checked_on   date
);
INSERT INTO outage_feeds (key, name, provider, covers, zones, status, note, terms_note, checked_on) VALUES
 ('elia_generation', 'Elia: unavailabilities of technical units (ods202)', 'elia',
  'planned and forced unavailability of Belgian generation units above 100 MW, with versions', '{BE}', 'proposed',
  'Proposed source; collected once Domen approves it.',
  'Elia Open Data Licence (same as the approved ods134); to be confirmed by the approver.', '2026-12-06'),
 ('elia_grid', 'Elia: unavailability of grid components 380/220 kV (ods203)', 'elia',
  'planned and forced outages of Belgian lines, tie-lines (to FR, NL, DE, LU, GB) and phase shifters', '{BE}',
  'proposed', 'Proposed source (same entry as ods202); collected once Domen approves it.',
  'Elia Open Data Licence; to be confirmed by the approver.', '2026-12-06'),
 ('entsoe_unavailability', 'ENTSO-E Transparency: unavailability of generation, production and transmission',
  'entsoe', 'unavailability of generation/production units and transmission for BE, FR, NL, DE-LU',
  '{BE,FR,NL,DE}', 'waiting_for_token',
  'Missing credential: needs the ENTSO-E API token in the key vault, then an approved source. Slot only, no collector yet.',
  'ENTSO-E Transparency Platform terms; to be confirmed by the approver.', '2026-12-06'),
 ('nordpool_umm', 'Nord Pool UMM API', 'nordpool', 'REMIT urgent market messages from many European areas',
  '{BE,FR,NL,DE}', 'rejected',
  'Not proposed: the API reads without a key, but Nord Pool''s website terms do not permit automatic extraction or '
  'redistribution, and the API''s own general terms could not be read. Can be reconsidered if Domen confirms the API terms.',
  'Website terms: no automatic extraction, no republishing.', '2026-12-06'),
 ('eex_transparency', 'EEX Transparency Platform (UMM / non-usability)', 'eex',
  'REMIT urgent market messages for DE, BE, FR, NL', '{BE,FR,NL,DE}', 'rejected',
  'Not proposed: no free public API or download (the data API is a paid subscription), and the disclaimer needs '
  'written approval to copy or distribute the content.', 'EEX disclaimer: written approval needed for distribution.',
  '2026-12-06')
ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, covers = EXCLUDED.covers, zones = EXCLUDED.zones,
    terms_note = EXCLUDED.terms_note, checked_on = EXCLUDED.checked_on,
    note = CASE WHEN outage_feeds.status = EXCLUDED.status THEN EXCLUDED.note ELSE outage_feeds.note END;
-- (status and registry_id are left as they are on a re-run: once a feed is live, it stays live)

CREATE TABLE IF NOT EXISTS outage_events (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    feed            text NOT NULL REFERENCES outage_feeds(key),
    message_id      text NOT NULL,                 -- the publisher's message id (Elia mRID / id)
    version         int NOT NULL,
    publisher       text NOT NULL,
    asset_name      text NOT NULL,
    asset_eic       text,
    asset_type      text NOT NULL CHECK (asset_type IN ('generation', 'transmission', 'consumption', 'other')),
    asset_detail    text,                           -- e.g. 'Tieline', 'Internal line', 'Transformer PST'
    company_id      bigint REFERENCES entities(id), -- only when the resolver is certain
    company_name    text,
    fuel            text,                           -- from the publisher's unit list, when it states one
    bidding_zone    text NOT NULL,                  -- BE, FR, NL, DE ...
    border          text,                           -- for tie-lines: the other country, as published
    installed_mw    numeric,
    unavailable_mw  numeric,
    available_mw    numeric,
    starts_at       timestamptz NOT NULL,
    ends_at         timestamptz,
    planned         boolean NOT NULL,
    reason          text,
    status          text NOT NULL CHECK (status IN ('active', 'cancelled')),
    url             text NOT NULL,
    published_at    timestamptz,                    -- the publisher's own "last updated" time for this version
    learned_at      timestamptz NOT NULL DEFAULT now(),
    source_id       bigint NOT NULL REFERENCES sources(id),
    raw             jsonb NOT NULL,
    UNIQUE (feed, message_id, version)
);
DROP TRIGGER IF EXISTS outage_events_no_change ON outage_events;
CREATE TRIGGER outage_events_no_change BEFORE UPDATE OR DELETE ON outage_events
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();
CREATE INDEX IF NOT EXISTS outage_events_time ON outage_events (starts_at, ends_at);

CREATE OR REPLACE VIEW approved_outage_events AS
    SELECT o.* FROM outage_events o WHERE o.source_id IN (SELECT id FROM approved_sources);

-- The latest version of each message. status 'updated' = an earlier version exists and this one replaced it.
CREATE OR REPLACE VIEW current_outages AS
    SELECT DISTINCT ON (o.feed, o.message_id) o.*,
           CASE WHEN o.status = 'cancelled' THEN 'cancelled' WHEN o.version > 1 THEN 'updated' ELSE 'active' END
               AS state,
           (SELECT count(*) FROM approved_outage_events p WHERE p.feed = o.feed AND p.message_id = o.message_id)
               AS versions
    FROM approved_outage_events o ORDER BY o.feed, o.message_id, o.version DESC, o.id DESC;

INSERT INTO change_rules (name, params, description) VALUES
 ('outage_new', '{"min_mw":100,"zones":["BE","FR","NL","DE","LU"],"max_age_days":7}',
  'A new unplanned (forced) outage of 100 MW or more in Belgium or a neighbour (notable; major from 500 MW).'),
 ('outage_update', '{"min_mw":100,"mw_change":50,"zones":["BE","FR","NL","DE","LU"],"max_age_days":7}',
  'A later version of an unplanned outage of 100 MW or more: the end moves later, or the unavailable MW changes by 50 or more (notable).')
ON CONFLICT (name) DO NOTHING;

INSERT INTO topics (key, name, description, keywords, parent, products) VALUES
 ('outages', 'Outages and unavailability', 'Planned and forced unavailability of generation units and grid elements; REMIT urgent market messages',
  ARRAY['outage','outages','unavailability','unavailable','forced outage','planned outage','UMM','urgent market message',
        'inside information'], NULL, '{}')
ON CONFLICT (key) DO NOTHING;

INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity)
VALUES ('outages', 'Outages (BE and neighbours)',
        'New forced outages of 100 MW or more in Belgium and neighbours, and big updates to them.',
        '{}', '{}', '{}', '{}', '{outage_new,outage_update}', '{}', 'notable')
ON CONFLICT (key) DO NOTHING;

GRANT SELECT ON outage_feeds, outage_events, approved_outage_events, current_outages TO market_agent, market_api;
