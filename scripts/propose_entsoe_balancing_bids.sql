-- Source 75 (Elia ods132 / ods154 via opendata.elia.be/api/) cannot be collected: Elia's robots.txt disallows /api/
-- for every user agent, and the user ruled (2026-12-08) that robots.txt is not bypassed. The permitted alternative for
-- the AVAILABLE volumes (ods154) is the same data as Elia publishes it on the ENTSO-E Transparency Platform: aggregated
-- balancing energy bids, A24 with processType A51 (aFRR) / A47 (mFRR), Belgian control area. web-api.tp.entsoe.eu has
-- no robots.txt (404) and is a documented token API (as approved source 74). ACTIVATED volumes (ods132): ENTSO-E
-- rejects documentType A83 for BE (tested 2026-12-08), so there is no permitted machine source for them yet.
-- Entered as PROPOSED; approving is Domen's decision (four-eyes). Safe to re-run.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'Belgian aFRR / mFRR offered balancing volumes from ENTSO-E, replacing robots-blocked Elia ods154';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('ENTSO-E balancing energy bids offered (BE, aFRR / mFRR)', 'ENTSO-E', 'custom', 'https://web-api.tp.entsoe.eu/api',
 ARRAY['web-api.tp.entsoe.eu'], 'daily', '{"adapter": "entsoe", "days": 7, "queries": [{"params": {"documentType": "A24", "processType": "A51", "area_Domain": "10YBE----------2"}, "series": [{"match": {"flowDirection": "A01"}, "key": "entsoe_be_afrr_offered_up", "predicate": "entsoe_be_afrr_offered_up", "name": "aFRR balancing energy bids offered up, Belgium (ENTSO-E, aggregated)", "unit": "MW", "products": ["aFRR"], "topic_key": "afrr", "frequency": "quarter_hour", "description": "Aggregated aFRR balancing energy bids offered in Belgium''s control area, upward, MW per quarter-hour, as published by Elia on the ENTSO-E Transparency Platform (EB GL 12.3.e, A24/A51). Offered, not activated. Source: ENTSO-E Transparency Platform."}, {"match": {"flowDirection": "A02"}, "key": "entsoe_be_afrr_offered_down", "predicate": "entsoe_be_afrr_offered_down", "name": "aFRR balancing energy bids offered down, Belgium (ENTSO-E, aggregated)", "unit": "MW", "products": ["aFRR"], "topic_key": "afrr", "frequency": "quarter_hour", "description": "Aggregated aFRR balancing energy bids offered in Belgium''s control area, downward, MW per quarter-hour, as published by Elia on the ENTSO-E Transparency Platform (EB GL 12.3.e, A24/A51). Offered, not activated. Source: ENTSO-E Transparency Platform."}]}, {"params": {"documentType": "A24", "processType": "A47", "area_Domain": "10YBE----------2"}, "series": [{"match": {"flowDirection": "A01"}, "key": "entsoe_be_mfrr_offered_up", "predicate": "entsoe_be_mfrr_offered_up", "name": "mFRR balancing energy bids offered up, Belgium (ENTSO-E, aggregated)", "unit": "MW", "products": ["mFRR"], "topic_key": "mfrr", "frequency": "quarter_hour", "description": "Aggregated mFRR balancing energy bids offered in Belgium''s control area, upward, MW per quarter-hour, as published by Elia on the ENTSO-E Transparency Platform (EB GL 12.3.e, A24/A47). Offered, not activated. Source: ENTSO-E Transparency Platform."}, {"match": {"flowDirection": "A02"}, "key": "entsoe_be_mfrr_offered_down", "predicate": "entsoe_be_mfrr_offered_down", "name": "mFRR balancing energy bids offered down, Belgium (ENTSO-E, aggregated)", "unit": "MW", "products": ["mFRR"], "topic_key": "mfrr", "frequency": "quarter_hour", "description": "Aggregated mFRR balancing energy bids offered in Belgium''s control area, downward, MW per quarter-hour, as published by Elia on the ENTSO-E Transparency Platform (EB GL 12.3.e, A24/A47). Offered, not activated. Source: ENTSO-E Transparency Platform."}]}]}',
 'ENTSO-E Transparency Platform, documented REST API with a personal security token (ours); no robots.txt on '
 'web-api.tp.entsoe.eu (404, checked 2026-12-08). Terms: free reuse with attribution ("Source: ENTSO-E Transparency '
 'Platform"). Replaces the available-volume half of source 75 (Elia ods154), which robots.txt blocks.',
 '2026-12-08', 'Domen', 1000, 1.0)
ON CONFLICT (name) DO NOTHING;

SELECT id, name, status FROM source_registry WHERE name = 'ENTSO-E balancing energy bids offered (BE, aFRR / mFRR)';
COMMIT;
