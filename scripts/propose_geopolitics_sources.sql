-- Geopolitical agent sources (Domen, 2026-12-08: "just add relevant and approve them").
-- Proposed by the Onboarding agent (collector onboard ... --as bram), which checked each feed on 2026-12-08:
-- robots.txt allows our user agent, the feed and two article pages open, the type is RSS. This script only names
-- them, sets the daily schedule and writes the legal notes while they are still PROPOSED. Approved as domen.
-- Checked and NOT taken: Council of the EU (articles answer 403), MINING.COM (403), Offshore Energy (429),
-- ENTSOG (feed lists static pages, not news), NATO / ENISA / IEA / EEAS / Energy Community (no working feed URL),
-- The Record (general cyber news), Carbon Brief (climate science), Bruegel (feed is mostly events).
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'geopolitical agent sources: LNG supply, grid / OT cybersecurity, energy geopolitics';
UPDATE source_registry SET name = 'LNG Prime (RSS)', schedule = 'daily', min_interval_s = 2,
       legal_notes = 'Public RSS feed of an LNG trade news site (LNG supply, terminals, carriers, attacks on shipping). '
                     'Article text is used for search and citations with a link to the original.',
       terms_checked_on = '2026-12-08', owner = 'Domen'
 WHERE start_url = 'https://lngprime.com/feed/' AND status = 'proposed';
UPDATE source_registry SET name = 'Industrial Cyber (RSS)', schedule = 'daily', min_interval_s = 2,
       legal_notes = 'Public RSS feed of an industrial / OT cybersecurity news site (attacks and rules for grids and '
                     'critical infrastructure). Article text used for search and citations with a link.',
       terms_checked_on = '2026-12-08', owner = 'Domen'
 WHERE start_url = 'https://industrialcyber.co/feed/' AND status = 'proposed';
UPDATE source_registry SET name = 'OilPrice.com (RSS)', schedule = 'daily', min_interval_s = 2,
       legal_notes = 'Public RSS feed of an energy news site (oil, gas, LNG and their geopolitics: sanctions, conflicts, '
                     'shipping). Article text used for search and citations with a link.',
       terms_checked_on = '2026-12-08', owner = 'Domen'
 WHERE start_url = 'https://oilprice.com/rss/main' AND status = 'proposed';
COMMIT;
