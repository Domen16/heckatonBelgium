-- Public consultations of CREG (French list: the English list is empty) and ACER, entered as PROPOSED by the
-- setup script; approving is Domen's decision (four-eyes). Adapter collector/collector/consultations.py. Safe to re-run.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'consultations with deadline and status, for the Consultation agent and deadline alerts';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('CREG public consultations (FR)', 'CREG', 'custom', 'https://www.creg.be/fr/consultations', ARRAY['www.creg.be'],
 'daily', '{"adapter": "consultations", "site": "creg", "language": "fr", "pages": 6,
            "listing_url": "https://www.creg.be/fr/consultations?page={page}", "content_selector": "main"}',
 'Same site and terms as the approved CREG publications source (6). The listing gives title, publication date, '
 'deadline and status; each consultation page is fetched once per run (robots.txt checked).', '2026-12-07', 'Domen', 60, 1.5),
('ACER public consultations', 'ACER', 'custom', 'https://www.acer.europa.eu/documents/public-consultations/calendar',
 ARRAY['www.acer.europa.eu'], 'daily',
 '{"adapter": "consultations", "site": "acer", "language": "en", "min_year": 2023,
   "listing_url": "https://www.acer.europa.eu/documents/public-consultations/calendar", "content_selector": "main"}',
 'Same site and terms as the approved ACER news source (7). The calendar lists every consultation; codes from 2023 on '
 'are fetched (their page gives status, open and close dates, policy area).', '2026-12-07', 'Domen', 80, 1.5)
ON CONFLICT (name) DO NOTHING;

COMMIT;
