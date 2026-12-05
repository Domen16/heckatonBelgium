-- Migration 02 (block 2): optional context for a claim, e.g. Elia's quality status.
-- Adding a column is a change to the table, not to existing rows, so the
-- append-only trigger does not object. IF NOT EXISTS makes it safe to run twice.
-- Fresh volumes get this automatically (db/init runs in file-name order);
-- on a running database apply it with: .\scripts\migrate.ps1
ALTER TABLE claims ADD COLUMN IF NOT EXISTS qualifiers jsonb;
