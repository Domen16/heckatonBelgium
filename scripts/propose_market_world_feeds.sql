-- "Market world" feeds (Domen's source list, 2026-12-07): industry, regulators, DSOs, storage, technology.
-- Entered as PROPOSED by the setup script; approving is Domen's decision (four-eyes). Each feed and its article
-- pages were checked on 2026-12-07: robots.txt allows our user agent, the pages open (no 403). Safe to re-run.
-- Not taken (403 to automated readers, we do not work around it): Euractiv, reNEWS, Eurelectric, IRENA, TenneT,
-- elia.be / eliagroup.eu, Energy-Storage.news, Flexcity. EUR-Lex OJ L feed: all EU legislation, needs an
-- energy-only search first.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'market world feeds: European industry associations, DSO entity, Walloon regulator, RSC, JRC, storage';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('Energy Monitor (RSS)', 'Energy Monitor', 'rss', 'https://www.energymonitor.ai/feed/', ARRAY['www.energymonitor.ai'],
 'daily', '{"kind": "news", "content_selector": "article"}',
 'Public RSS feed of an energy-transition news site; reuse terms to be confirmed by the approver.', '2026-12-07', 'Domen', 30, 2),
('WindEurope news (RSS)', 'WindEurope', 'rss', 'https://windeurope.org/feed/', ARRAY['windeurope.org'],
 'daily', '{"kind": "news", "content_selector": "main"}',
 'Industry association: press releases and policy positions (wind).', '2026-12-07', 'Domen', 30, 2),
('Energy Storage Europe (EASE) (RSS)', 'Energy Storage Europe', 'rss', 'https://energystorageeurope.eu/feed/',
 ARRAY['energystorageeurope.eu'], 'daily', '{"kind": "news", "content_selector": "article"}',
 'Industry association: storage positions, consultation responses and events.', '2026-12-07', 'Domen', 30, 2),
('EU DSO Entity (RSS)', 'EU DSO Entity', 'rss', 'https://eudsoentity.eu/feed/', ARRAY['eudsoentity.eu'],
 'daily', '{"kind": "news"}',
 'EU body of distribution system operators: flexibility, network codes, TSO-DSO cooperation.', '2026-12-07', 'Domen', 30, 2),
('CWaPE (RSS)', 'CWaPE', 'rss', 'https://www.cwape.be/rss.xml', ARRAY['www.cwape.be'],
 'daily', '{"kind": "news", "content_selector": "article"}',
 'Walloon energy regulator: decisions and publications (French).', '2026-12-07', 'Domen', 30, 2),
('JRC news (RSS)', 'JRC', 'rss', 'https://joint-research-centre.ec.europa.eu/node/2/rss_en',
 ARRAY['joint-research-centre.ec.europa.eu'], 'daily', '{"kind": "news", "content_selector": "article"}',
 'European Commission Joint Research Centre news (all science topics, energy among them). EC reuse policy (CC BY 4.0) '
 'to be confirmed by the approver.', '2026-12-07', 'Domen', 30, 2),
('Coreso news (RSS)', 'Coreso', 'rss', 'https://www.coreso.eu/feed/', ARRAY['www.coreso.eu'],
 'daily', '{"kind": "news"}',
 'Regional security coordinator (Elia is a shareholder): operations and regional coordination news.', '2026-12-07', 'Domen', 30, 2),
('GIGA Storage news (RSS)', 'GIGA Storage', 'rss', 'https://giga-storage.com/feed/', ARRAY['giga-storage.com'],
 'daily', '{"kind": "news"}',
 'Company newsroom of a Belgian/Dutch large-battery developer (Dutch).', '2026-12-07', 'Domen', 30, 2)
ON CONFLICT (name) DO NOTHING;

COMMIT;
