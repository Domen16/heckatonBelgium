-- Belgian total imbalance volumes from the ENTSO-E Transparency Platform (A86, Belgian control area), for the
-- market_series slot entsoe_be_imbalance_volume (migration 29) that waited for the ENTSO-E token.
-- ENTSO-E sends one TimeSeries per direction, MWh per quarter-hour, a point only for quarters in that direction:
--   flowDirection A01 = system LONG (surplus): matched Elia system imbalance > 0 in 17/17 quarters on 8 Dec 2026
--   flowDirection A02 = system SHORT (deficit): matched Elia system imbalance < 0 in 75/75 quarters on 8 Dec 2026
--   and every volume = |Elia SI| x 0.25 h within 0.02 MWh (checked 2026-12-09). So: Elia's own figure as published
--   on ENTSO-E, an independent cross-check of the system_imbalance series, not a new measurement.
-- Same API, token handling and terms as approved sources 74 / 76 / 77.
-- Entered as PROPOSED; approving is Domen's decision (four-eyes). Safe to re-run.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'Belgian imbalance volumes (ENTSO-E A86) for the waiting entsoe_be_imbalance_volume slot';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('ENTSO-E imbalance volumes (BE)', 'ENTSO-E', 'custom', 'https://web-api.tp.entsoe.eu/api',
 ARRAY['web-api.tp.entsoe.eu'], 'daily', '{"adapter": "entsoe", "days": 7, "queries": [{"params": {"documentType": "A86", "controlArea_Domain": "10YBE----------2"}, "series": [{"match": {"flowDirection": "A01"}, "key": "entsoe_be_imbalance_volume_surplus", "predicate": "entsoe_be_imbalance_volume_surplus", "name": "Imbalance volume, system long (surplus), Belgium (ENTSO-E)", "unit": "MWh", "products": ["imbalance"], "topic_key": "balancing", "frequency": "quarter_hour", "description": "Belgian total imbalance volume per quarter-hour in quarters when the system was long (surplus), MWh, as published by Elia on the ENTSO-E Transparency Platform (A86, flow direction A01). Quarters without a value were short. Equals Elia system imbalance x 0.25 h. Source: ENTSO-E Transparency Platform."}, {"match": {"flowDirection": "A02"}, "key": "entsoe_be_imbalance_volume_deficit", "predicate": "entsoe_be_imbalance_volume_deficit", "name": "Imbalance volume, system short (deficit), Belgium (ENTSO-E)", "unit": "MWh", "products": ["imbalance"], "topic_key": "balancing", "frequency": "quarter_hour", "description": "Belgian total imbalance volume per quarter-hour in quarters when the system was short (deficit), MWh, as published by Elia on the ENTSO-E Transparency Platform (A86, flow direction A02). Quarters without a value were long. Equals |Elia system imbalance| x 0.25 h. Source: ENTSO-E Transparency Platform."}]}]}',
 'ENTSO-E Transparency Platform, documented REST API with a personal security token (ours, read from the environment, '
 'never stored); no robots.txt on web-api.tp.entsoe.eu (404, checked 2026-12-08). Terms: free reuse with attribution '
 '("Source: ENTSO-E Transparency Platform"). Same API and terms as approved sources 74, 76, 77.',
 '2026-12-09', 'Domen', 1000, 1.0)
ON CONFLICT (name) DO NOTHING;

SELECT id, name, status FROM source_registry WHERE name = 'ENTSO-E imbalance volumes (BE)';
COMMIT;
