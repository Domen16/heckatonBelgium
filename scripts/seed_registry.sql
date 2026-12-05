-- Step 2: the three sources we already collect, entered as PROPOSED.
-- Approving them is the company's decision (Domen), done with the approve command.
-- Safe to re-run: existing names are skipped.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'existing source from blocks 2 and 4, entered for review';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('Elia Open Data: imbalance prices per quarter-hour (ods134)', 'Elia', 'custom',
 'https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods134',
 ARRAY['opendata.elia.be'], 'daily',
 '{"adapter": "elia_ods134", "dataset": "ods134", "days": 3}',
 'Public Opendatasoft API, no key. Licence: Elia Open Data Licence (per dataset metadata).',
 '2026-12-05', 'Domen', 400, 0.5),

('CREG publications (EN)', 'CREG', 'page_listing',
 'https://www.creg.be/en/publications',
 ARRAY['www.creg.be'], 'weekly',
 '{"listing_url": "https://www.creg.be/en/publications?page={page}", "pages": 3,
   "item_selector": "article.node--publication", "link_selector": "a.link-wrapper",
   "title_selector": ".teaser-title", "date_selector": ".field--name-field-publication-date time",
   "content_selector": "main", "kind": "publication"}',
 'robots.txt allows /en/publications (only /search, /admin, /user are disallowed). Public regulator publications.',
 '2026-12-05', 'Domen', 30, 1.5),

('ACER news (RSS)', 'ACER', 'rss',
 'https://www.acer.europa.eu/rss.xml',
 ARRAY['www.acer.europa.eu'], 'daily',
 '{"content_selector": "article.node--type-news", "kind": "news", "link_is_encoded_html": true}',
 'Official RSS feed. robots.txt allows /rss.xml and /news. Public EU agency news.',
 '2026-12-05', 'Domen', 30, 1.5)
ON CONFLICT (name) DO NOTHING;

-- Provenance for what we already fetched: link existing source rows to their registry entry.
UPDATE sources s SET registry_id = r.id
FROM source_registry r
WHERE s.registry_id IS NULL AND s.publisher = r.publisher;

COMMIT;

\pset footer off
SELECT id, name, type, status, schedule, allowed_domains FROM source_registry ORDER BY id;
SELECT id, source_id, old_status, new_status, actor, at::timestamp(0) FROM source_approval_log ORDER BY id;
SELECT r.publisher, count(s.id) AS linked_sources FROM source_registry r LEFT JOIN sources s ON s.registry_id = r.id GROUP BY 1;
