-- 45: the Geopolitical agent. What happens in the world that reaches Belgium's power system: gas supply and LNG,
-- sanctions and trade, critical materials and supply chains, the security of energy infrastructure, wars and
-- conflicts, and EU energy-security policy and diplomacy. It reuses the Technology agent's machinery:
--   * the themes are topics under a new parent 'geopolitics' (rules place documents, $0);
--   * each document about a theme is read ONCE for "geopolitical signals": an event, a measure, an agreement, a
--     supply figure or an official risk warning, each with an exact quote. Code checks the quote is in the text,
--     every number and the date are written in the quote, the theme is named, and the quote touches energy; the
--     verifier (gpt-5-mini) checks the meaning. Only verified signals are visible.
-- Countries (BE, neighbours, EU, and outside actors RU, UA, CN, US, NO, QA, MIDEAST) are set by code from the words
-- in the quote and title, never by the model. "Why it matters to a TSO" is a fixed text per theme, not a model's.

INSERT INTO topics (key, name, description, keywords, parent, products) VALUES
 ('geopolitics', 'Geopolitics', 'World events that reach Belgium''s power system: gas supply, sanctions and trade, '
  'critical materials, infrastructure security, conflicts, EU energy security', '{}', NULL, '{}'),
 ('gas_supply', 'Gas supply and LNG', 'Russian gas phase-out, LNG imports, pipelines, gas storage, Norwegian gas',
  ARRAY['LNG','liquefied natural gas','LNG terminal','LNG imports','security of gas supply','gas imports',
        'Russian gas','Russian LNG','pipeline gas','gas pipeline','gas storage levels','storage filling',
        'Nord Stream','TurkStream','Zeebrugge','Dunkirk LNG','Gate terminal','Norwegian gas','gas flows',
        'Flüssigerdgas','LNG-Terminal','russisches Gas','Füllstand der Gasspeicher','gaz naturel liquéfié',
        'gaz russe','Russisch gas'],
  'geopolitics', '{}'),
 ('sanctions_trade', 'Sanctions and trade', 'Sanctions packages, tariffs, CBAM, anti-dumping and export controls',
  ARRAY['sanctions package','EU sanctions','sanctions against Russia','sanctions on Russia','Russia sanctions',
        'US sanctions','sanctioned','oil embargo','gas embargo','import tariffs','US tariffs','trade tariffs',
        'tariffs on Chinese','import duty','import duties','customs duties','anti-dumping','countervailing duties','trade war','trade dispute','export controls',
        'export control','export ban','CBAM','carbon border adjustment','trade agreement','trade deal',
        'Sanktionspaket','Sanktionen gegen Russland','Strafzölle','Exportkontrollen','sanctions économiques',
        'sanctions contre la Russie','droits de douane','sanctiepakket','sancties tegen Rusland','invoerheffingen'], 'geopolitics', '{}'),
 ('supply_chain', 'Critical materials and supply chains', 'Rare earths, critical raw materials, copper, '
  'dependence on China, shortages of transformers, cables and panels, Net-Zero Industry Act',
  ARRAY['critical raw materials','Critical Raw Materials Act','rare earth','rare earths',
        'rare-earth','copper supply','lithium supply','supply chain security','supply chain risks',
        'resilient supply chains','European supply chain','dependence on China',
        'dependency on China','Chinese manufacturers','Chinese imports','made in China','transformer shortage',
        'shortage of transformers','cable shortage','Net-Zero Industry Act','NZIA','strategic autonomy',
        'kritische Rohstoffe','seltene Erden','Abhängigkeit von China',
        'matières premières critiques','terres rares',
        'kritieke grondstoffen','zeldzame aardmetalen'], 'geopolitics', '{}'),
 ('infrastructure_security', 'Infrastructure security', 'Sabotage, subsea cables and pipelines, cyber attacks, '
  'drones, hybrid threats, protection of critical infrastructure',
  ARRAY['sabotage','subsea cable','subsea cables','undersea cable','undersea cables','submarine cable',
        'critical infrastructure','critical energy infrastructure','infrastructure protection','cyberattack',
        'cyberattacks','cyber attack','cyber attacks','cyber-attack','cybersecurity','cyber security','NIS2',
        'hybrid threat','hybrid threats','hybrid attack','shadow fleet','drone sightings','physical security',
        'Sabotage','Unterseekabel','kritische Infrastruktur','Cyberangriff','Cyberangriffe','Cybersicherheit',
        'câble sous-marin','câbles sous-marins','infrastructures critiques','cyberattaque','cybersécurité',
        'kritieke infrastructuur','onderzeese kabel','cyberaanval','cyberbeveiliging'], 'geopolitics', '{}'),
 ('conflict', 'Wars and conflicts', 'Russia''s war against Ukraine, attacks on Ukraine''s grid, the Middle East, '
  'the Red Sea and the Strait of Hormuz',
  ARRAY['war in Ukraine','war against Ukraine','Russian invasion','invasion of Ukraine','Russian attacks',
        'Russian attack','missile attack','missile attacks','drone attack','drone attacks','Ukraine''s grid',
        'Ukrainian grid','Ukrenergo','Zaporizhzhia','Red Sea','Strait of Hormuz','Hormuz','Middle East conflict',
        'Gaza','ceasefire','Houthi','Houthis','Krieg in der Ukraine','Angriffskrieg','russischer Angriff',
        'guerre en Ukraine','invasion russe','mer Rouge','détroit d''Ormuz','oorlog in Oekraïne','Russische inval'],
  'geopolitics', '{}'),
 ('energy_security', 'Energy security and EU policy', 'Security of supply, REPowerEU, emergency measures, energy '
  'independence, and cross-border energy deals (North Sea, UK, Norway)',
  ARRAY['security of supply','energy security','supply security','REPowerEU','energy independence',
        'energy sovereignty','emergency measures','energy crisis','North Sea Summit','Ostend Declaration',
        'North Seas Energy Cooperation','NSEC','energy diplomacy','energy partnership',
        'Versorgungssicherheit','Energiesicherheit','Energiekrise','Energieunabhängigkeit',
        'sécurité d''approvisionnement','sécurité énergétique','crise énergétique','indépendance énergétique',
        'leveringszekerheid','energiezekerheid','energiecrisis','bevoorradingszekerheid'], 'geopolitics', '{}')
ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
    keywords = EXCLUDED.keywords, parent = EXCLUDED.parent, products = EXCLUDED.products;

CREATE TABLE IF NOT EXISTS geo_signals (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at                timestamptz NOT NULL DEFAULT now(),
    theme_key         text NOT NULL REFERENCES topics(key),
    source_id         bigint NOT NULL REFERENCES sources(id),
    chunk_id          bigint,
    kind              text NOT NULL CHECK (kind IN ('event', 'measure', 'agreement', 'supply', 'risk')),
    title             text NOT NULL,             -- one plain line
    value             numeric,                   -- as written in the quote, or NULL
    unit              text,
    event_date        date,                      -- only a date written in the quote
    date_precision    text CHECK (date_precision IN ('day', 'month', 'year')),
    regions           text[] NOT NULL DEFAULT '{}',   -- set by code from the quote and title (BE ... MIDEAST)
    quote             text NOT NULL,
    verdict           text NOT NULL CHECK (verdict IN ('supported', 'partly', 'not_supported', 'quote_not_found',
                                                       'number_not_in_quote', 'not_named', 'off_topic',
                                                       'not_verified')),
    verdict_reason    text,
    extractor_model   text,
    verifier_model    text,
    run_id            uuid,
    agent_version     int,                       -- geopolitics.py VERSION; only the latest version's readings show
    dedup_key         text NOT NULL UNIQUE,
    supersedes        bigint UNIQUE REFERENCES geo_signals(id),
    correction_reason text,
    CHECK ((supersedes IS NULL) = (correction_reason IS NULL)),
    CHECK ((event_date IS NULL) = (date_precision IS NULL))
);
DROP TRIGGER IF EXISTS geo_signals_no_change ON geo_signals;
CREATE TRIGGER geo_signals_no_change BEFORE UPDATE OR DELETE ON geo_signals
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Visible signals: verified, from an approved and current document, from the LATEST reading of that document by the
-- latest agent version (as approved_tech_signals; nothing is deleted).
CREATE OR REPLACE VIEW approved_geo_signals AS
    SELECT g.id, g.theme_key, t.name AS theme, g.kind, g.title, g.value, g.unit,
           g.event_date, g.date_precision, g.regions, g.quote, g.source_id, g.chunk_id,
           s.publisher, s.title AS document, s.url, s.published_at, s.fetched_at AS learned_at, g.verdict_reason
    FROM geo_signals g JOIN topics t ON t.key = g.theme_key JOIN approved_sources s ON s.id = g.source_id
    WHERE g.verdict = 'supported'
      AND g.source_id IN (SELECT id FROM current_document_sources)
      AND NOT EXISTS (SELECT 1 FROM geo_signals n WHERE n.supersedes = g.id)
      AND g.run_id = (SELECT x.run_id FROM geo_signals x WHERE x.source_id = g.source_id ORDER BY x.at DESC, x.id DESC
                      LIMIT 1)
      AND g.agent_version = (SELECT max(agent_version) FROM geo_signals);

INSERT INTO change_rules (name, params, description) VALUES
 ('geo_signal', '{"max_age_days":30}',
  'A verified geopolitical signal (event, measure, agreement, supply, risk) from a document published in the last '
  '30 days. Notable when it names Belgium, or is an event / measure about the EU or a neighbour, or concerns '
  'infrastructure security in Europe; else info.')
ON CONFLICT (name) DO NOTHING;

INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity)
VALUES ('geopolitics', 'Geopolitical radar',
        'Gas supply and LNG, sanctions and trade, critical materials, infrastructure security, wars and conflicts, '
        'EU energy security: verified events, measures and agreements, with why each theme matters to a TSO.',
        '{}', '{}', '{}', '{}', '{geo_signal}', '{}', 'info')
ON CONFLICT (key) DO NOTHING;

ALTER TABLE verifier_log DROP CONSTRAINT IF EXISTS verifier_log_kind_check;
ALTER TABLE verifier_log ADD CONSTRAINT verifier_log_kind_check
    CHECK (kind IN ('ask', 'digest', 'trap', 'graph', 'position', 'meeting', 'topic', 'technology', 'financial',
                    'news', 'geopolitics'));

GRANT SELECT ON geo_signals, approved_geo_signals TO market_agent, market_api;
GRANT INSERT ON geo_signals TO market_agent;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
