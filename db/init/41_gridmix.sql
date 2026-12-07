-- 41: the Grid mix agent. Belgium's generation per fuel and its demand, from ENTSO-E (scripts/propose_generation_sources.sql).
-- Plain code, no model, $0. The values are ENTSO-E's own (average MW per period); per day the agent computes energy
-- (MWh = mean MW x hours covered), each fuel's share of generation, the low-carbon and renewable shares, residual
-- load (load - wind - solar) and the day-ahead load forecast error. Days are UTC days, as in market_daily_stats.

INSERT INTO topics (key, name, description, keywords, parent, products) VALUES
 ('generation', 'Generation mix', 'What produces Belgium''s electricity: nuclear, gas, wind, solar, biomass, storage',
  ARRAY['generation mix','electricity mix','energy mix','power generation','production mix','installed capacity',
        'productiemix','mix énergétique','mix électrique','Strommix','Erzeugungsmix'], NULL, '{}'),
 ('demand', 'Demand', 'Electricity demand (total load) in Belgium, and how well the day-ahead forecast matched it',
  ARRAY['electricity demand','power demand','total load','grid load','peak demand','load forecast',
        'consommation d''électricité','demande d''électricité','elektriciteitsvraag','Stromnachfrage','Stromverbrauch'],
  NULL, '{}')
ON CONFLICT (key) DO NOTHING;

-- One row per UTC day and fuel (generation series only; pumping / charging are consumption and kept apart).
CREATE OR REPLACE VIEW grid_mix_daily AS
    SELECT s.day, regexp_replace(s.series, '^entsoe_be_gen_', '') AS fuel, s.series, s.points,
           s.mean AS mean_mw, s.max AS max_mw, s.min AS min_mw,
           round(s.mean * s.points * CASE m.frequency WHEN 'quarter_hour' THEN 0.25 WHEN 'half_hour' THEN 0.5
                                                      ELSE 1 END, 1) AS energy_mwh,
           s.points >= CASE m.frequency WHEN 'quarter_hour' THEN 90 WHEN 'half_hour' THEN 45 ELSE 22 END AS complete,
           s.source_ids
    FROM market_daily_stats s JOIN market_series m ON m.key = s.series
    WHERE s.series LIKE 'entsoe\_be\_gen\_%';

-- The latest version of each ENTSO-E generation / consumption / load value for Belgium.
CREATE OR REPLACE VIEW grid_latest AS
    SELECT DISTINCT ON (c.predicate, c.happened_at) c.predicate, c.happened_at, c.value_num, c.source_id, c.id
    FROM approved_claims c
    WHERE (c.predicate LIKE 'entsoe\_be\_gen\_%' OR c.predicate LIKE 'entsoe\_be\_cons\_%'
           OR c.predicate IN ('entsoe_be_load_actual', 'entsoe_be_load_forecast_da'))
      AND c.value_num IS NOT NULL
    ORDER BY c.predicate, c.happened_at, c.learned_at DESC, c.id DESC;

-- One row per UTC day: demand, forecast error, the mix totals and shares, residual load.
--   renewable  = wind onshore + wind offshore + solar + biomass + hydro run-of-river + other renewable
--   low-carbon = renewable + nuclear;  fossil = fossil gas, hard coal, oil
--   waste, other, pumped storage and batteries are in total generation but in none of the three groups.
--   gen_minus_load_mwh is an ESTIMATE of the net position (positive: more generated than used), not a measured flow.
--   complete: at least 90 quarter-hours of load and 22 hours of nuclear.
CREATE OR REPLACE VIEW grid_day AS
    WITH l AS (SELECT happened_at, value_num AS v, source_id FROM grid_latest WHERE predicate = 'entsoe_be_load_actual'),
         f AS (SELECT happened_at, value_num AS v, source_id FROM grid_latest WHERE predicate = 'entsoe_be_load_forecast_da'),
         ld AS (
            SELECT (l.happened_at AT TIME ZONE 'UTC')::date AS day, count(*) AS load_points,
                   round(sum(l.v) * 0.25, 1) AS load_mwh, round(avg(l.v), 1) AS load_mean_mw,
                   max(l.v) AS load_peak_mw, (array_agg(l.happened_at ORDER BY l.v DESC))[1] AS load_peak_at,
                   min(l.v) AS load_min_mw, count(f.v) AS forecast_points,
                   round(avg(abs(f.v - l.v) / nullif(l.v, 0)) * 100, 2) AS forecast_mape_pct,
                   round(avg(f.v - l.v), 1) AS forecast_bias_mw,
                   array_agg(DISTINCT l.source_id) || coalesce(array_agg(DISTINCT f.source_id)
                                                               FILTER (WHERE f.source_id IS NOT NULL), '{}') AS src
            FROM l LEFT JOIN f ON f.happened_at = l.happened_at GROUP BY 1),
         g AS (
            SELECT day, sum(energy_mwh) AS gen_mwh,
                   sum(energy_mwh) FILTER (WHERE fuel IN ('wind_onshore', 'wind_offshore', 'solar', 'biomass',
                                                          'hydro_run_of_river', 'other_renewable')) AS ren,
                   sum(energy_mwh) FILTER (WHERE fuel IN ('wind_onshore', 'wind_offshore', 'solar', 'biomass',
                                                          'hydro_run_of_river', 'other_renewable', 'nuclear')) AS lowc,
                   sum(energy_mwh) FILTER (WHERE fuel IN ('fossil_gas', 'hard_coal', 'fossil_oil')) AS fos,
                   bool_or(fuel = 'nuclear' AND points >= 22) AS nuclear_complete,
                   array_agg(DISTINCT sid) AS src
            FROM grid_mix_daily, unnest(source_ids) AS sid GROUP BY day),
         ws AS (SELECT date_trunc('hour', happened_at) AS hr, sum(value_num) AS v, count(*) AS n FROM grid_latest
                WHERE predicate IN ('entsoe_be_gen_wind_onshore', 'entsoe_be_gen_wind_offshore', 'entsoe_be_gen_solar')
                GROUP BY 1),
         lh AS (SELECT date_trunc('hour', happened_at) AS hr, avg(v) AS v FROM l GROUP BY 1 HAVING count(*) = 4),
         res AS (SELECT (lh.hr AT TIME ZONE 'UTC')::date AS day, round(max(lh.v - ws.v), 1) AS residual_peak_mw,
                        round(min(lh.v - ws.v), 1) AS residual_min_mw, count(*) AS residual_hours
                 FROM lh JOIN ws ON ws.hr = lh.hr AND ws.n = 3 GROUP BY 1)
    SELECT coalesce(ld.day, g.day) AS day, ld.load_points, ld.load_mwh, ld.load_mean_mw, ld.load_peak_mw,
           ld.load_peak_at, ld.load_min_mw, ld.forecast_points, ld.forecast_mape_pct, ld.forecast_bias_mw,
           round(g.gen_mwh, 1) AS gen_mwh, round(g.ren, 1) AS renewable_mwh, round(g.lowc, 1) AS low_carbon_mwh,
           round(g.fos, 1) AS fossil_mwh,
           round(100 * g.ren / nullif(g.gen_mwh, 0), 1) AS renewable_share_pct,
           round(100 * g.lowc / nullif(g.gen_mwh, 0), 1) AS low_carbon_share_pct,
           round(100 * g.fos / nullif(g.gen_mwh, 0), 1) AS fossil_share_pct,
           res.residual_peak_mw, res.residual_min_mw, res.residual_hours,
           round(g.gen_mwh - ld.load_mwh, 1) AS gen_minus_load_mwh,
           coalesce(ld.load_points >= 90 AND g.nuclear_complete, false) AS complete,
           ARRAY(SELECT DISTINCT unnest(coalesce(ld.src, '{}') || coalesce(g.src, '{}'))) AS source_ids
    FROM ld FULL JOIN g ON g.day = ld.day LEFT JOIN res ON res.day = coalesce(ld.day, g.day);

INSERT INTO change_rules (name, params, description) VALUES
 ('grid_mix', '{"days":7,"window_days":30,"forecast_notable_pct":5,"forecast_major_pct":10}',
  'Belgium''s generation mix and demand per complete UTC day: the renewable share at its highest or lowest of the last '
  '30 days (notable), and a day-ahead load forecast that missed by 5% or more on average (notable; major from 10%). '
  'Computed from ENTSO-E values.')
ON CONFLICT (name) DO NOTHING;

INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity)
VALUES ('grid_mix', 'Generation mix and demand',
        'Record renewable shares and big load forecast misses in Belgium, plus unusual days per fuel.',
        '{generation,demand}', '{}', '{}', '{}', '{grid_mix,market_anomaly}', '{}', 'info')
ON CONFLICT (key) DO NOTHING;

GRANT SELECT ON grid_mix_daily, grid_latest, grid_day TO market_agent, market_api;
