-- Migration 10 (platform step 4): the onboarding agent's report lives on the registry row.
-- The report is advice for the approver (what was checked, the sample, warnings).
-- It is not part of what gets approved, so writing it does not reset an approval.
ALTER TABLE source_registry ADD COLUMN IF NOT EXISTS onboarding_report jsonb;
