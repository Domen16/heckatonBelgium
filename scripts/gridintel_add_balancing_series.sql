-- Adds Grid Intel's new quarter-hour balancing calculations (grid-intel/backend/app/balancing.py) and the ENTSO-E
-- offered aFRR / mFRR volumes to the Grid Intel registry source, so they become market_series and claims here.
-- The 1-minute calculations (NRV, reserves margin, mFRR advisory) cannot be imported: the grid_intel adapter takes
-- PT15M, PT60M and PT4H series only. Their alerts arrive anyway through the events import.
-- NOT run by Claude: this changes an approved registry source, which is Domen's decision. Safe to re-run.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'Grid Intel balancing calculations: offered reserves, imbalance price estimate, forecast error, typical day';

UPDATE source_registry
SET config = jsonb_set(config, '{series}', (config -> 'series') || '{
  "be.reserve.afrr_offered_up":   {"key": "gi_be_afrr_offered_up",   "predicate": "gi_be_afrr_offered_up",   "products": ["aFRR"], "topic_key": "afrr"},
  "be.reserve.afrr_offered_down": {"key": "gi_be_afrr_offered_down", "predicate": "gi_be_afrr_offered_down", "products": ["aFRR"], "topic_key": "afrr"},
  "be.reserve.mfrr_offered_up":   {"key": "gi_be_mfrr_offered_up",   "predicate": "gi_be_mfrr_offered_up",   "products": ["mFRR"], "topic_key": "mfrr"},
  "be.reserve.mfrr_offered_down": {"key": "gi_be_mfrr_offered_down", "predicate": "gi_be_mfrr_offered_down", "products": ["mFRR"], "topic_key": "mfrr"},
  "be.calc.imb_price_est":        {"key": "gi_be_imb_price_est",     "predicate": "gi_be_imb_price_est",     "products": ["imbalance"], "topic_key": "balancing"},
  "be.calc.fc_err.load.mae_24h":  {"key": "gi_be_fc_err_load_mae_24h",  "predicate": "gi_be_fc_err_load_mae_24h",  "products": [], "topic_key": null},
  "be.calc.fc_err.load.bias_24h": {"key": "gi_be_fc_err_load_bias_24h", "predicate": "gi_be_fc_err_load_bias_24h", "products": [], "topic_key": null},
  "be.calc.fc_err.wind.mae_24h":  {"key": "gi_be_fc_err_wind_mae_24h",  "predicate": "gi_be_fc_err_wind_mae_24h",  "products": [], "topic_key": null},
  "be.calc.fc_err.wind.bias_24h": {"key": "gi_be_fc_err_wind_bias_24h", "predicate": "gi_be_fc_err_wind_bias_24h", "products": [], "topic_key": null},
  "be.calc.fc_err.solar.mae_24h": {"key": "gi_be_fc_err_solar_mae_24h", "predicate": "gi_be_fc_err_solar_mae_24h", "products": [], "topic_key": null},
  "be.calc.fc_err.solar.bias_24h":{"key": "gi_be_fc_err_solar_bias_24h","predicate": "gi_be_fc_err_solar_bias_24h","products": [], "topic_key": null},
  "be.calc.typical.si.score":     {"key": "gi_be_si_typical_score",    "predicate": "gi_be_si_typical_score",    "products": ["imbalance"], "topic_key": "balancing"},
  "be.calc.typical.price.score":  {"key": "gi_be_price_typical_score", "predicate": "gi_be_price_typical_score", "products": ["imbalance"], "topic_key": "balancing"}
}'::jsonb)
WHERE config ->> 'adapter' = 'grid_intel' AND name = 'Grid Intel: market data engine (Elia, Energy-Charts, ENTSO-E)';

SELECT id, name, status, jsonb_object_keys(config -> 'series') AS series FROM source_registry
WHERE name = 'Grid Intel: market data engine (Elia, Energy-Charts, ENTSO-E)' AND config -> 'series' ? 'be.calc.imb_price_est';
COMMIT;
