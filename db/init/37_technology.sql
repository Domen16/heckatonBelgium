-- 37: the Technology agent (storage, hydrogen, offshore wind and HVDC, solar, electrification, grid technology,
-- nuclear). It reuses the Topics agent's machinery:
--   * the technologies are topics under a new parent 'technology' (rules place documents, $0);
--   * each document about a technology is read ONCE for "technology signals": a milestone, a capacity, a cost,
--     a policy target or an innovation, each with an exact quote. Code checks the quote is in the text, every
--     number and the date are written in the quote, and the project name is in the document; the verifier
--     (gpt-5-mini) checks the meaning. Only verified signals are visible.
-- Regions (BE, NL, FR, DE, LU, GB, EU) are set by code from the words in the quote and title, never by the model.

INSERT INTO topics (key, name, description, keywords, parent, products) VALUES
 ('technology', 'Technology', 'Energy technologies that change the grid: storage, hydrogen, offshore wind and HVDC, '
  'solar, electrification, grid technology, nuclear', '{}', NULL, '{}'),
 ('storage', 'Energy storage', 'Grid-scale and home batteries, pumped hydro, long-duration storage',
  ARRAY['battery storage','energy storage','electricity storage','BESS','grid-scale battery','grid-scale batteries',
        'large-scale battery','home battery','home batteries','pumped hydro','pumped storage','long-duration storage',
        'Batteriespeicher','Großbatteriespeicher','Stromspeicher','stockage par batterie','stockage d''énergie',
        'batterijopslag','storage auction','storage auctions','storage project','storage projects',
        'storage capacity','storage system','storage systems','battery park','battery parks','battery energy storage',
        'Speicher','Speicherprojekt','stockage'], 'technology', '{}'),
 ('hydrogen', 'Hydrogen', 'Electrolysers, green hydrogen, hydrogen networks and imports',
  ARRAY['hydrogen','electrolyser','electrolysers','electrolyzer','electrolyzers','electrolysis','green hydrogen',
        'Wasserstoff','Elektrolyseur','Elektrolyse','hydrogène','électrolyseur','waterstof'], 'technology', '{}'),
 ('offshore_hvdc', 'Offshore wind and HVDC', 'Offshore wind, HVDC links, energy islands, offshore grids',
  ARRAY['HVDC','offshore wind','offshore wind farm','energy island','Princess Elisabeth Island',
        'Prinses Elisabeth','offshore grid','subsea cable','converter station','Offshore-Wind','Offshore-Windpark',
        'éolien en mer','éolien offshore','Nautilus','TritonLink','Ventilus','Boucle du Hainaut'], 'technology', '{}'),
 ('solar', 'Solar PV', 'Solar photovoltaics: utility-scale, rooftop, agrivoltaics, curtailment of PV',
  ARRAY['photovoltaic','photovoltaics','solar PV','solar park','solar farm','rooftop solar','agrivoltaic',
        'solar panel','solar panels','solar capacity','solar installations','panneaux solaires','Solaranlage',
        'agrivoltaics','Photovoltaik','Solarpark','PV-Anlage','PV-Anlagen','photovoltaïque','zonnepanelen'],
  'technology', '{}'),
 ('electrification', 'Electrification (EVs, heat pumps)', 'Electric vehicles and charging, vehicle-to-grid, heat pumps',
  ARRAY['electric vehicle','electric vehicles','EV charging','charging station','charging stations','charging point',
        'charging points','charging infrastructure','charge point','charging corridor','charging park',
        'charging parks','megawatt charging','electric truck','electric trucks','electric bus','electric buses',
        'battery-electric','BEV','BEVs','EV','EVs','electric car','electric cars','vehicle-to-grid','V2G','bidirectional charging',
        'heat pump','heat pumps','e-mobility','Elektroauto','Elektroautos','Ladestation','Ladepunkte','Wärmepumpe',
        'Wärmepumpen','bidirektionales Laden','véhicule électrique','pompe à chaleur','borne de recharge',
        'warmtepomp','laadpaal'], 'technology', '{}'),
 ('grid_tech', 'Grid technology', 'Dynamic line rating, grid-forming inverters, digital twins, smart grids',
  ARRAY['dynamic line rating','grid-forming','synthetic inertia','digital twin','smart grid','smart grids',
        'smart meter','smart meters','grid-enhancing','grid enhancing technologies','reconductoring',
        'superconducting cable','Netzbooster','grid booster'], 'technology', '{}'),
 ('nuclear', 'Nuclear', 'Nuclear plants: lifetime extensions, phase-out, small modular reactors',
  ARRAY['nuclear','small modular reactor','small modular reactors','SMR','SMRs','Doel','Tihange','Kernkraft',
        'nucléaire','kerncentrale'], 'technology', '{}')
ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
    keywords = EXCLUDED.keywords, parent = EXCLUDED.parent, products = EXCLUDED.products;

CREATE TABLE IF NOT EXISTS tech_signals (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at                timestamptz NOT NULL DEFAULT now(),
    tech_key          text NOT NULL REFERENCES topics(key),
    source_id         bigint NOT NULL REFERENCES sources(id),
    chunk_id          bigint,
    kind              text NOT NULL CHECK (kind IN ('milestone', 'capacity', 'cost', 'policy', 'innovation')),
    stage             text CHECK (stage IN ('announced', 'planned', 'approved', 'under_construction', 'operational',
                                            'delayed', 'cancelled')),
    project           text,                      -- as written in the document, or NULL
    title             text NOT NULL,             -- one plain line
    value             numeric,                   -- as written in the quote, or NULL
    unit              text,
    event_date        date,                      -- only a date written in the quote
    date_precision    text CHECK (date_precision IN ('day', 'month', 'year')),
    regions           text[] NOT NULL DEFAULT '{}',   -- set by code from the quote and title
    quote             text NOT NULL,
    verdict           text NOT NULL CHECK (verdict IN ('supported', 'partly', 'not_supported', 'quote_not_found',
                                                       'number_not_in_quote', 'date_not_in_quote', 'not_named',
                                                       'off_topic', 'not_verified')),
    verdict_reason    text,
    extractor_model   text,
    verifier_model    text,
    run_id            uuid,
    dedup_key         text NOT NULL UNIQUE,
    supersedes        bigint UNIQUE REFERENCES tech_signals(id),
    correction_reason text,
    CHECK ((supersedes IS NULL) = (correction_reason IS NULL)),
    CHECK ((event_date IS NULL) = (date_precision IS NULL))
);
ALTER TABLE tech_signals DROP CONSTRAINT IF EXISTS tech_signals_verdict_check;
ALTER TABLE tech_signals ADD CONSTRAINT tech_signals_verdict_check
    CHECK (verdict IN ('supported', 'partly', 'not_supported', 'quote_not_found', 'number_not_in_quote',
                       'date_not_in_quote', 'not_named', 'off_topic', 'not_verified'));
-- Which version of the agent read the document (technology.py VERSION). Only the latest version's readings are shown.
ALTER TABLE tech_signals ADD COLUMN IF NOT EXISTS agent_version int;
DROP TRIGGER IF EXISTS tech_signals_no_change ON tech_signals;
CREATE TRIGGER tech_signals_no_change BEFORE UPDATE OR DELETE ON tech_signals
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Visible signals: verified, latest version, from an approved and current document, and from the LATEST reading of
-- that document by the latest agent version (a new version reads the documents again; its reading replaces the
-- earlier one, and a document it skips shows nothing; nothing is deleted).
CREATE OR REPLACE VIEW approved_tech_signals AS
    SELECT g.id, g.tech_key, t.name AS technology, g.kind, g.stage, g.project, g.title, g.value, g.unit,
           g.event_date, g.date_precision, g.regions, g.quote, g.source_id, g.chunk_id,
           s.publisher, s.title AS document, s.url, s.published_at, s.fetched_at AS learned_at, g.verdict_reason
    FROM tech_signals g JOIN topics t ON t.key = g.tech_key JOIN approved_sources s ON s.id = g.source_id
    WHERE g.verdict = 'supported'
      AND g.source_id IN (SELECT id FROM current_document_sources)
      AND NOT EXISTS (SELECT 1 FROM tech_signals n WHERE n.supersedes = g.id)
      AND g.run_id = (SELECT x.run_id FROM tech_signals x WHERE x.source_id = g.source_id ORDER BY x.at DESC, x.id DESC
                      LIMIT 1)
      AND g.agent_version = (SELECT max(agent_version) FROM tech_signals);

INSERT INTO change_rules (name, params, description) VALUES
 ('tech_signal', '{"max_age_days":30}',
  'A verified technology signal (milestone, capacity, cost, policy, innovation) from a document published in the '
  'last 30 days. Notable when it concerns Belgium, or a milestone / policy in a neighbour or the EU; else info.')
ON CONFLICT (name) DO NOTHING;

INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity)
VALUES ('technology', 'Technology radar',
        'Storage, hydrogen, offshore wind and HVDC, solar, EVs and heat pumps, grid technology and nuclear: '
        'verified milestones, capacities, costs and targets.',
        '{}', '{}', '{}', '{}', '{tech_signal}', '{}', 'info')
ON CONFLICT (key) DO NOTHING;

ALTER TABLE verifier_log DROP CONSTRAINT IF EXISTS verifier_log_kind_check;
ALTER TABLE verifier_log ADD CONSTRAINT verifier_log_kind_check
    CHECK (kind IN ('ask', 'digest', 'trap', 'graph', 'position', 'meeting', 'topic', 'technology'));

GRANT SELECT ON tech_signals, approved_tech_signals TO market_agent, market_api;
GRANT INSERT ON tech_signals TO market_agent;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
