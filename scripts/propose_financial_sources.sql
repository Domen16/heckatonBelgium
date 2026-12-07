-- Financial sources for the Financial agent, entered as PROPOSED by the setup script. Approving is Domen's decision
-- (four-eyes). Checked on 2026-12-07:
--   * Elia Group investor newsroom (investor.eliagroup.eu): results, capital increases, green bonds, dividends, AGM.
--     robots.txt allows the newsroom and /-/media (the PDFs). The text is in the English PDF linked from each item, so
--     the collector follows "_en.pdf" (same domain fence, robots.txt and pacing). The site's disclaimer page covers
--     e-mails only; no reuse terms for site content were found. Regulated information is published for the public.
--   Not proposed:
--     * www.eliagroup.eu and www.tennet.eu answer 403 to automated requests (that means no).
--     * EIB press releases (www.eib.org RSS): the terms of use forbid publishing, displaying or derivative works
--       without written permission, as with Nord Pool.
--     * Fluxys, Amprion, 50Hertz: no RSS feed found; 50Hertz news pages are HTML without dates in the listing.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'Financial agent: Elia Group results, capital increases, bonds and dividends from its own investor newsroom';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('Elia Group investor newsroom (results, regulated information)', 'Elia Group', 'page_listing',
 'https://investor.eliagroup.eu/en/newsroom', ARRAY['investor.eliagroup.eu'], 'daily',
 '{"kind": "press_release", "pages": 1, "listing_url": "https://investor.eliagroup.eu/en/newsroom",
   "item_selector": "ul.items > li", "link_selector": "a", "title_selector": ".news-title",
   "date_selector": ".news-date", "date_format": "%d %B %Y", "date_timezone": "Europe/Brussels",
   "content_selector": ".content", "follow_pdf": "_en.pdf", "pdf_max_chars": 60000}',
 'Elia Group''s own investor newsroom: press releases and regulated information (results, capital increases, '
 'green bonds, dividends). robots.txt allows the pages and the PDFs. The disclaimer page covers e-mails only; no '
 'reuse terms for site content were found. Text is used for search and citations with a link to the original; '
 'the approver confirms reuse.', '2026-12-07', 'Domen', 30, 2)
ON CONFLICT (name) DO NOTHING;

COMMIT;
