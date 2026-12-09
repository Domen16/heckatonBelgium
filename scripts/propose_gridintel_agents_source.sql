-- Grid Intel's specialist agents (grid-intel/), entered as PROPOSED. Approving it is a second person's decision
-- (four-eyes): python -m collector registry approve <id> --as <approver> --reason TEXT (or in the web app).
-- Nothing is collected until then; `python -m collector gridintel dry-run <id>` shows what a run would store.
-- Safe to re-run: an existing name is skipped.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'Grid Intel specialist agents: explanations of rare market changes and news checked against the data';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('Grid Intel: specialist agents'' conclusions (Laya triage)', 'Grid Intel', 'custom',
 'http://gridintel-api:8000/api/investigations', ARRAY['gridintel-api'], 'hourly',
 '{"adapter": "grid_intel_agents", "base_url": "http://gridintel-api:8000", "public_url": "http://localhost:8080",
   "robots_exempt_reason": "internal service of this deployment (Grid Intel, same Docker Compose project)",
   "days": 30, "require_checks_ok": true, "kinds": ["change", "news"]}',
 'Grid Intel is a service in this deployment (grid-intel/, VidKalisnik/grid-intel). These are its own model-written '
 'conclusions (Gemini specialist agents and a lead agent, chosen by the Laya triage model), built on public data '
 '(Elia Open Data Licence; Energy-Charts CC BY 4.0; ENTSO-E terms) and news. Only conclusions whose every number '
 'was found in the agents'' evidence are taken. They are explanations, not measurements, and are labelled as such. '
 'One request per run.',
 '2026-12-09', 'Domen', 1000, 0.5)
ON CONFLICT (name) DO NOTHING;

COMMIT;
