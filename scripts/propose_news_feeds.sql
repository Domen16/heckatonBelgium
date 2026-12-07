-- Energy news feeds (the ones Grid Intel follows), entered as PROPOSED by the setup script. Approving them is
-- Domen's decision (four-eyes). Our rss collector fetches each linked article (fenced to the domains below,
-- robots.txt checked, at least 2 s between requests) and keeps at most 30 items per run. Safe to re-run.
-- Not taken: EC press corner (article pages need JavaScript; we follow EC Energy news, source 12) and the
-- general news feeds VRT NWS and tagesschau (not about energy).
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'energy news feeds followed by Grid Intel: storage, solar, German energy transition, e-mobility';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('Energy-Storage.news (RSS)', 'Energy-Storage.news', 'rss', 'https://www.energy-storage.news/feed/',
 ARRAY['www.energy-storage.news'], 'daily', '{"kind": "news", "content_selector": "article"}',
 'Public RSS feed of a trade news site. Article text is used for search and citations with a link to the original; '
 'reuse terms to be confirmed by the approver.', '2026-12-07', 'Domen', 30, 2),
('pv magazine international (RSS)', 'pv magazine', 'rss', 'https://www.pv-magazine.com/feed/',
 ARRAY['www.pv-magazine.com'], 'daily', '{"kind": "news", "content_selector": "article"}',
 'Public RSS feed of a trade news site; reuse terms to be confirmed by the approver.', '2026-12-07', 'Domen', 30, 2),
('pv magazine Deutschland (RSS)', 'pv magazine Deutschland', 'rss', 'https://www.pv-magazine.de/feed/',
 ARRAY['www.pv-magazine.de'], 'daily', '{"kind": "news", "content_selector": "article"}',
 'Public RSS feed (German); reuse terms to be confirmed by the approver.', '2026-12-07', 'Domen', 30, 2),
('pv magazine France (RSS)', 'pv magazine France', 'rss', 'https://www.pv-magazine.fr/feed/',
 ARRAY['www.pv-magazine.fr'], 'daily', '{"kind": "news", "content_selector": "article"}',
 'Public RSS feed (French); reuse terms to be confirmed by the approver.', '2026-12-07', 'Domen', 30, 2),
('Clean Energy Wire (RSS)', 'Clean Energy Wire', 'rss', 'https://www.cleanenergywire.org/rss.xml',
 ARRAY['www.cleanenergywire.org'], 'daily', '{"kind": "news", "content_selector": "article"}',
 'Public RSS feed of a non-profit journalism service on the German energy transition; reuse terms to be confirmed '
 'by the approver.', '2026-12-07', 'Domen', 30, 2),
('electrive (RSS)', 'electrive', 'rss', 'https://www.electrive.com/feed/',
 ARRAY['www.electrive.com'], 'daily', '{"kind": "news", "content_selector": "article"}',
 'Public RSS feed of an e-mobility trade news site; reuse terms to be confirmed by the approver.',
 '2026-12-07', 'Domen', 30, 2)
ON CONFLICT (name) DO NOTHING;

COMMIT;
