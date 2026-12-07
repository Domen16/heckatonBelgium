-- 38: public JSON time-series APIs (adapter json_series): JAO (Core flow-based), Elexon (GB balancing),
--     Open-Meteo (weather). market_series gets their providers; the half-hour frequency comes with 36.
ALTER TABLE market_series DROP CONSTRAINT IF EXISTS market_series_provider_check;
ALTER TABLE market_series ADD CONSTRAINT market_series_provider_check
    CHECK (provider IN ('elia', 'entsoe', 'worldbank', 'gridintel', 'jao', 'elexon', 'openmeteo'));
