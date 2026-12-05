-- 20: verified graph facts become alerts (wiring step 3).
-- The detector turns each NEW verified fact line ("E-Control fines a BSP", "CREG consults on X")
-- into a change, so it reaches the watches and digests like any other alert. Only lines the
-- verifier marked supported and whose source is still approved (graph_lines) qualify.

INSERT INTO change_rules (name, params, description) VALUES
 ('graph_fact',
  '{"predicates":["fines","decides_on","approves","consults_on","applies_to"],"major":["fines"],"max_age_days":60}',
  'A new verified fact in the knowledge graph (who fines, decides, approves or consults on what), with its quote. '
  'Notable; major for fines. Only facts whose source was published in the last 60 days.')
ON CONFLICT (name) DO NOTHING;

-- "X applies to Y" lines are background, not news: info, so default watches (notable+) skip them.
UPDATE change_rules SET params = params || '{"info":["applies_to"]}'
WHERE name = 'graph_fact' AND NOT params ? 'info';
