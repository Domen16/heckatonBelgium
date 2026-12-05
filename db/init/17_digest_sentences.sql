-- Migration 17: every digest keeps its sentences as data (Domen, 2026-12-05: verification and links combined).
--   sentences: [{text, section, citations: [{type, id, label, publisher, url, ...}], code_check, verification}]
--   removed:   [{text, removed_by: code | verifier, reason}]   (the audit trail, shown next to the digest)
ALTER TABLE digests ADD COLUMN IF NOT EXISTS sentences jsonb NOT NULL DEFAULT '[]';
ALTER TABLE digests ADD COLUMN IF NOT EXISTS removed   jsonb NOT NULL DEFAULT '[]';
