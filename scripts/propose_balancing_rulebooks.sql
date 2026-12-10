-- EU network codes behind balancing and emergency operation, as full text for Ask ("what do I do if ...", with the
-- article cited). Source: the EU Publications Office's CELLAR open-data API, the same texts EUR-Lex shows.
--   * EUR-Lex itself answers automated requests with an empty 202 (a bot challenge), so it is not used.
--   * publications.europa.eu/robots.txt allows /resource/ (checked 2026-12-10); content negotiation (Accept:
--     application/xhtml+xml, Accept-Language: eng) returns the official XHTML text.
--   * Elia's Balancing Rules and T&C BSP / BRP are NOT included: www.elia.be answers 403 to automated requests
--     (robots.txt included), and robots / blocks are never bypassed. They stay listed as "not collectable".
-- Original texts as published in the Official Journal; later amendments are not merged in (consolidated versions have
-- other CELEX numbers and can be added to the list).
-- Entered as PROPOSED; approving is Domen's decision (four-eyes). Safe to re-run.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'EU balancing, system operation and emergency/restoration network codes as full text for Ask';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('EU network codes: balancing, system operation, emergency and restoration (Publications Office)',
 'Publications Office of the EU', 'custom', 'https://publications.europa.eu/resource/celex/32017R2195',
 ARRAY['publications.europa.eu'], 'weekly',
 '{"adapter": "document_list", "kind": "regulation", "max_chars": 400000, "documents": [
    {"url": "https://publications.europa.eu/resource/celex/32017R2195", "accept": "application/xhtml+xml", "language": "eng",
     "title": "Commission Regulation (EU) 2017/2195 establishing a guideline on electricity balancing (EB GL)",
     "published_at": "2017-11-28"},
    {"url": "https://publications.europa.eu/resource/celex/32017R2196", "accept": "application/xhtml+xml", "language": "eng",
     "title": "Commission Regulation (EU) 2017/2196 establishing a network code on electricity emergency and restoration (NC ER)",
     "published_at": "2017-11-28"},
    {"url": "https://publications.europa.eu/resource/celex/32017R1485", "accept": "application/xhtml+xml", "language": "eng",
     "title": "Commission Regulation (EU) 2017/1485 establishing a guideline on electricity transmission system operation (SO GL)",
     "published_at": "2017-08-25"}]}',
 'Official Journal texts through the Publications Office CELLAR open-data API (documented, public, no key). '
 'robots.txt allows /resource/ (checked 2026-12-10). Reuse of EU legal texts is free with acknowledgement of the source '
 '(Commission Decision 2011/833/EU); only EU legislation published in the OJ is authentic.',
 '2026-12-10', 'Domen', 10, 3.0)
ON CONFLICT (name) DO NOTHING;

SELECT id, name, status FROM source_registry
WHERE name = 'EU network codes: balancing, system operation, emergency and restoration (Publications Office)';
COMMIT;
