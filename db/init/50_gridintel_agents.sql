-- 50: Grid Intel's specialist agents (Laya triage -> specialists -> lead agent, grid-intel/backend/app/ai/).
--   A second Grid Intel registry source, adapter 'grid_intel_agents' (scripts/propose_gridintel_agents_source.sql),
--   stores each finished conclusion as a 'gridintel_analysis' claim: the agents' explanation of a rare change in a
--   market series, or their check of whether a news item shows in the data. Model-written, so the claim's qualifiers
--   name the model and the confidence, and only conclusions whose numbers all passed Grid Intel's check are taken.
--   change rule 'gridintel_analysis': such a conclusion becomes a notable alert (changes rarer than ~1 in 30 days,
--   news whose effect is visible or expected; medium confidence or more).
--   Watches that already follow Grid Intel's events also get the new rule.
-- Safe to re-run.

INSERT INTO change_rules (name, params, description) VALUES
 ('gridintel_analysis',
  '{"min_every_days":30,"min_confidence":"medium","max_age_days":30,"kinds":["change","news"]}',
  'Grid Intel''s specialist agents explained a rare change in a market series (why it happened, likely causes, what '
  'to watch), or found that a news item already shows, or will show, in the data. Model-written: the alert says so.')
ON CONFLICT (name) DO NOTHING;

UPDATE watches SET rules = array_append(rules, 'gridintel_analysis')
WHERE 'gridintel_event' = ANY(rules) AND NOT 'gridintel_analysis' = ANY(rules);
