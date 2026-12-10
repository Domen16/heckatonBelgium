-- Elia's aFRR and mFRR balancing CAPACITY auctions (Open Data ods207, ods206), adapter elia_capacity_bids
-- (collector/collector/capacity.py), entered as PROPOSED. Approving it is the user's decision (four-eyes).
-- Asked for on 2026-12-10 for the Product Manager persona ("combine the aFRR and mFRR capacity auctions?").
-- Dry run: docker compose run --rm collector capacity dry-run <id> --day 2026-12-07. Safe to re-run.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'aFRR/mFRR capacity auction results for the Product Manager persona (user asked 2026-12-10)';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
SELECT 'Elia Open Data: aFRR and mFRR capacity bids (ods207, ods206)', 'Elia', 'custom',
       'https://opendata.elia.be/explore/dataset/ods207/', ARRAY['opendata.elia.be'], 'daily',
       '{"adapter": "elia_capacity_bids", "days": 30,
         "robots_exempt_reason": "official documented public API under the Elia Open Data Licence (same platform and reason as the approved ods134 and ods202/203 sources); opendata.elia.be robots.txt disallows /api/ for generic bots, so this source runs only if the approver accepts this reason"}',
       'Elia Open Data Licence (dataset metadata, checked 2026-12-10): open reuse with attribution to Elia. '
       'Bids are anonymous (no BSP names).', '2026-12-10', 'Domen', 1000, 1
WHERE NOT EXISTS (SELECT 1 FROM source_registry WHERE config->>'adapter' = 'elia_capacity_bids');

UPDATE source_registry SET config = config - 'robots_note' || jsonb_build_object('robots_exempt_reason',
  'official documented public API under the Elia Open Data Licence (same platform and reason as the approved ods134 and ods202/203 sources); opendata.elia.be robots.txt disallows /api/ for generic bots, so this source runs only if the approver accepts this reason')
WHERE config->>'adapter' = 'elia_capacity_bids' AND status = 'proposed';

SELECT id, name, status FROM source_registry WHERE config->>'adapter' = 'elia_capacity_bids';
COMMIT;
