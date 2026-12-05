-- Migration 15: corrections for changes (Domen, 2026-12-05: "add correcting entries").
--
-- Changes stay append-only. A corrected change is a NEW row that points to the row it
-- replaces (supersedes) and says why (correction_reason). The old row stays as history,
-- exactly like a revised Elia value. Feeds, digests and the API read approved_changes,
-- which shows only the latest version of each change.

ALTER TABLE changes ADD COLUMN IF NOT EXISTS supersedes bigint UNIQUE REFERENCES changes(id);
ALTER TABLE changes ADD COLUMN IF NOT EXISTS correction_reason text;
DO $$ BEGIN
    ALTER TABLE changes ADD CONSTRAINT correction_has_reason
        CHECK ((supersedes IS NULL) = (correction_reason IS NULL));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

-- Only the current version of each change, from sources that are approved right now.
CREATE OR REPLACE VIEW approved_changes AS
    SELECT c.* FROM changes c
    WHERE NOT EXISTS (SELECT 1 FROM unnest(c.source_ids) s(id)
                      WHERE s.id NOT IN (SELECT id FROM approved_sources))
      AND NOT EXISTS (SELECT 1 FROM changes newer WHERE newer.supersedes = c.id);

GRANT SELECT ON approved_changes TO market_agent, market_api;
