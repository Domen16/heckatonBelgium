-- Public JSON time-series APIs (adapter json_series), entered as PROPOSED by the setup script. Approving them is
-- Domen's decision (four-eyes) AFTER checking each licence (see legal_notes). Dry run: python -m collector
-- jsonseries dry-run <id>. Each API was called once on 2026-12-07; none needs a key. Safe to re-run.
BEGIN;
SET LOCAL app.actor  = 'claude-setup';
SET LOCAL app.reason = 'cross-border capacity (JAO), GB balancing (Elexon) and weather (Open-Meteo) as market series';

INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                             config, legal_notes, terms_checked_on, owner, max_items, min_interval_s)
VALUES
('JAO Publication Tool: Core flow-based net positions and limits', 'JAO', 'custom',
 'https://publicationtool.jao.eu/core/api/data/netPos', ARRAY['publicationtool.jao.eu'], 'daily',
 '{"adapter": "json_series", "provider": "jao", "subject": "JAO Core flow-based", "frequency": "hour", "days": 14,
   "step": "day", "time_format": "%Y-%m-%dT%H:%M:%S.000Z",
   "robots_exempt_reason": "publicationtool.jao.eu has no robots.txt (404); documented public API",
   "endpoints": [
    {"url": "https://publicationtool.jao.eu/core/api/data/netPos?FromUtc={start}&ToUtc={end}", "path": ["data"], "time": "dateTimeUtc", "frequency": "quarter_hour",
     "series": {
      "hub_BE": {"key": "jao_core_netpos_be", "predicate": "jao_core_netpos_be", "name": "Core net position, Belgium (JAO)", "unit": "MW", "topic_key": "congestion"},
      "hub_FR": {"key": "jao_core_netpos_fr", "predicate": "jao_core_netpos_fr", "name": "Core net position, France (JAO)", "unit": "MW", "topic_key": "congestion"},
      "hub_NL": {"key": "jao_core_netpos_nl", "predicate": "jao_core_netpos_nl", "name": "Core net position, Netherlands (JAO)", "unit": "MW", "topic_key": "congestion"},
      "hub_DE": {"key": "jao_core_netpos_de", "predicate": "jao_core_netpos_de", "name": "Core net position, Germany-Luxembourg (JAO)", "unit": "MW", "topic_key": "congestion"}}},
    {"url": "https://publicationtool.jao.eu/core/api/data/maxNetPos?FromUtc={start}&ToUtc={end}", "path": ["data"], "time": "dateTimeUtc",
     "series": {
      "minBE": {"key": "jao_core_min_netpos_be", "predicate": "jao_core_min_netpos_be", "name": "Core minimum net position (max import), Belgium (JAO)", "unit": "MW", "topic_key": "congestion"},
      "maxBE": {"key": "jao_core_max_netpos_be", "predicate": "jao_core_max_netpos_be", "name": "Core maximum net position (max export), Belgium (JAO)", "unit": "MW", "topic_key": "congestion"},
      "minFR": {"key": "jao_core_min_netpos_fr", "predicate": "jao_core_min_netpos_fr", "name": "Core minimum net position (max import), France (JAO)", "unit": "MW", "topic_key": "congestion"},
      "maxFR": {"key": "jao_core_max_netpos_fr", "predicate": "jao_core_max_netpos_fr", "name": "Core maximum net position (max export), France (JAO)", "unit": "MW", "topic_key": "congestion"}}}]}',
 'JAO Publication Tool, public API without key (publicationtool.jao.eu, called 2026-12-07). Reuse terms of the '
 'published data to be confirmed by the approver (JAO website terms of use).', '2026-12-07', 'Domen', 1000, 1),

('Elexon BMRS: GB system prices and net imbalance volume', 'Elexon', 'custom',
 'https://data.elexon.co.uk/bmrs/api/v1/balancing/settlement/system-prices', ARRAY['data.elexon.co.uk'], 'daily',
 '{"adapter": "json_series", "provider": "elexon", "subject": "GB balancing (Elexon)", "frequency": "half_hour",
   "days": 14, "step": "day",
   "robots_exempt_reason": "documented public API (Elexon Insights Solution), no key",
   "endpoints": [
    {"url": "https://data.elexon.co.uk/bmrs/api/v1/balancing/settlement/system-prices/{date}?format=json", "path": ["data"], "time": "startTime",
     "series": {
      "systemSellPrice": {"key": "elexon_gb_system_price", "predicate": "elexon_gb_system_price", "name": "GB system (imbalance) price (Elexon)", "unit": "GBP/MWh", "products": ["imbalance"], "topic_key": "balancing"},
      "netImbalanceVolume": {"key": "elexon_gb_niv", "predicate": "elexon_gb_niv", "name": "GB net imbalance volume (Elexon)", "unit": "MWh", "products": ["imbalance"], "topic_key": "balancing"}}}]}',
 'Elexon BMRS data through the public Insights Solution API (no key). Licence: Elexon''s BMRS data licence '
 '(open use with attribution, per Elexon) - to be confirmed by the approver.', '2026-12-07', 'Domen', 1000, 1),

('Open-Meteo: weather in Brussels and on the Belgian North Sea', 'Open-Meteo', 'custom',
 'https://api.open-meteo.com/v1/forecast', ARRAY['api.open-meteo.com'], 'daily',
 '{"adapter": "json_series", "provider": "openmeteo", "subject": "Weather (Open-Meteo)", "frequency": "hour",
   "days": 14, "step": "once",
   "robots_exempt_reason": "documented public API (Open-Meteo), no key",
   "endpoints": [
    {"url": "https://api.open-meteo.com/v1/forecast?latitude=50.85&longitude=4.35&hourly=temperature_2m,shortwave_radiation,wind_speed_100m&past_days={past_days}&forecast_days=1&timezone=GMT",
     "shape": "columns", "path": ["hourly"], "time": "time",
     "series": {
      "temperature_2m": {"key": "wx_brussels_temperature", "predicate": "wx_brussels_temperature", "name": "Temperature, Brussels (Open-Meteo)", "unit": "degC", "subject": "Weather Brussels"},
      "shortwave_radiation": {"key": "wx_brussels_solar_radiation", "predicate": "wx_brussels_solar_radiation", "name": "Solar radiation, Brussels (Open-Meteo)", "unit": "W/m2", "subject": "Weather Brussels"},
      "wind_speed_100m": {"key": "wx_brussels_wind_100m", "predicate": "wx_brussels_wind_100m", "name": "Wind speed at 100 m, Brussels (Open-Meteo)", "unit": "km/h", "subject": "Weather Brussels"}}},
    {"url": "https://api.open-meteo.com/v1/forecast?latitude=51.6&longitude=2.9&hourly=wind_speed_100m&past_days={past_days}&forecast_days=1&timezone=GMT",
     "shape": "columns", "path": ["hourly"], "time": "time",
     "series": {
      "wind_speed_100m": {"key": "wx_northsea_wind_100m", "predicate": "wx_northsea_wind_100m", "name": "Wind speed at 100 m, Belgian offshore zone (Open-Meteo)", "unit": "km/h", "subject": "Weather Belgian North Sea"}}}]}',
 'Open-Meteo free API: free for NON-COMMERCIAL use; data under CC BY 4.0 with attribution; commercial use needs a '
 'subscription (open-meteo.com/en/terms). The approver must decide whether this hackathon prototype is non-commercial.',
 '2026-12-07', 'Domen', 1000, 1)
ON CONFLICT (name) DO NOTHING;

COMMIT;
