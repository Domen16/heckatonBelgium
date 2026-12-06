-- Showcase sources, entered as PROPOSED by the setup script. Approving them is Domen's decision (four-eyes),
-- done with: python -m collector registry approve <id> --by NAME --reason TEXT   (or in the web app).
-- Nothing is collected until then; the dry runs read a local copy or fetch once without storing.
-- Safe to re-run: existing names are skipped.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'showcase: Market category (World Bank) and Infrastructure category (TED), proposed for review';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('World Bank Pink Sheet: monthly commodity prices (XLSX)', 'World Bank', 'custom',
 'https://www.worldbank.org/en/research/commodity-markets',
 ARRAY['www.worldbank.org', 'thedocs.worldbank.org'], 'weekly',
 '{"adapter": "dataset_table", "format": "xlsx", "dataset": "CMO monthly prices", "frequency": "month",
   "discover": {"page": "https://www.worldbank.org/en/research/commodity-markets",
                "link_pattern": "CMO-Historical-Data-Monthly\\.xlsx$"},
   "sheet": "Monthly Prices", "header_row": 5, "unit_row": 6, "first_data_row": 7,
   "period_column": 1, "period_format": "YYYYMmm", "keep_last": 36,
   "updated_pattern": "Updated on (.+)", "subject": "World Bank Pink Sheet",
   "columns": {
     "Natural gas, Europe":          {"predicate": "wb_natural_gas_europe", "unit": "USD/mmbtu", "unit_text": "($/mmbtu)"},
     "Liquefied natural gas, Japan": {"predicate": "wb_lng_japan",          "unit": "USD/mmbtu", "unit_text": "($/mmbtu)"},
     "Natural gas, US":              {"predicate": "wb_natural_gas_us",     "unit": "USD/mmbtu", "unit_text": "($/mmbtu)"},
     "Coal, Australian":             {"predicate": "wb_coal_australia",     "unit": "USD/t",     "unit_text": "($/mt)"},
     "Coal, South African **":       {"predicate": "wb_coal_south_africa",  "unit": "USD/t",     "unit_text": "($/mt)"},
     "Crude oil, Brent":             {"predicate": "wb_crude_brent",        "unit": "USD/bbl",   "unit_text": "($/bbl)"}}}',
 'Public monthly file linked from the World Bank Commodity Markets page (updated at the start of each month). '
 'Terms: World Bank terms of use for datasets; the page links its Data Access and Licensing page (CC BY 4.0 for '
 'most World Bank data) - to be confirmed by the approver. robots.txt: www.worldbank.org allows the page; '
 'thedocs.worldbank.org has no robots.txt (404). One download per run, generic User-Agent.',
 '2026-12-06', 'Domen', 1, 2),

('TED: Elia group and grid-equipment tenders (BE/DE)', 'TED', 'custom',
 'https://api.ted.europa.eu/v3/notices/search',
 ARRAY['api.ted.europa.eu'], 'daily',
 '{"adapter": "ted_search", "days_back": 90, "limit": 100,
   "fields": ["publication-number", "publication-date", "notice-title", "notice-type", "buyer-name", "buyer-country",
              "classification-cpv", "deadline-receipt-tender-date-lot", "winner-name", "total-value",
              "total-value-cur", "estimated-value-glo", "estimated-value-cur-glo", "estimated-value-lot",
              "estimated-value-cur-lot", "contract-conclusion-date"],
   "lists": [
     {"key": "elia_group",
      "query": "(buyer-name ~ \"Elia\" OR buyer-name ~ \"50Hertz\") AND publication-date >= {since} SORT BY publication-date DESC",
      "buyer_pattern": "^(Elia|50Hertz)\\b"},
     {"key": "grid_equipment",
      "query": "classification-cpv IN (31170000 31320000 31214000 45232220 45231400) AND buyer-country IN (BEL DEU) AND publication-date >= {since} SORT BY publication-date DESC",
      "cpv_labels": {"31170000": "Transformers", "31320000": "Power distribution cables",
                     "31214000": "Switchgear", "45232220": "Substation construction work",
                     "45231400": "Construction work for electricity power lines"}}]}',
 'TED Search API v3: public, anonymous, read-only (docs.ted.europa.eu/api/latest/search.html, checked 2026-12-06). '
 'Reuse of TED data: see ted.europa.eu legal notice - to be confirmed by the approver. api.ted.europa.eu has no '
 'robots.txt (404). Two searches per run, at most 100 notices each, generic User-Agent. The buyer name search is '
 'fuzzy, so code keeps only buyers named Elia... / 50Hertz.... CPV labels are from the CPV 2008 list.',
 '2026-12-06', 'Domen', 200, 1.5)
ON CONFLICT (name) DO NOTHING;

COMMIT;

-- link the World Bank market series to this entry
UPDATE market_series m SET registry_id = r.id FROM source_registry r
WHERE m.provider = 'worldbank' AND m.registry_id IS NULL AND r.config->>'adapter' = 'dataset_table'
  AND r.publisher = 'World Bank';

\pset footer off
SELECT id, name, type, status, schedule FROM source_registry WHERE publisher IN ('World Bank', 'TED') ORDER BY id;
