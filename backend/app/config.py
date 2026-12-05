"""Runtime settings, all read from environment variables (see .env.example)."""
import os
from datetime import date, datetime, timezone


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


DATABASE_URL = _env("DATABASE_URL", "postgresql://gridintel:gridintel@localhost:5433/gridintel")

# Honest client identification for every outbound request.
USER_AGENT = _env("USER_AGENT", "grid-intel/0.1 (hackathon prototype; public open-data collector)")

# How far back the historical backfill goes. Recent months are fetched first.
BACKFILL_START = datetime.combine(
    date.fromisoformat(_env("BACKFILL_START", "2024-01-01")), datetime.min.time(), tzinfo=timezone.utc
)
ENABLE_BACKFILL = _env("ENABLE_BACKFILL", "1") == "1"
FCR_BACKFILL_DAYS = int(_env("FCR_BACKFILL_DAYS", "90"))

# Day-ahead price zones fetched from Energy-Charts (BE plus neighbours for spreads).
PRICE_ZONES = [z.strip() for z in _env("PRICE_ZONES", "BE,NL,FR,DE-LU").split(",") if z.strip()]

# Optional: ENTSO-E Transparency Platform token. Leave empty to skip the ENTSO-E collector.
ENTSOE_TOKEN = _env("ENTSOE_TOKEN", "").strip()

# Rule-based anomaly thresholds (no ML, no LLM).
IMBALANCE_PRICE_ABS = float(_env("ANOMALY_IMBALANCE_PRICE_ABS", "500"))  # EUR/MWh
SYSTEM_IMBALANCE_ABS = float(_env("ANOMALY_SYSTEM_IMBALANCE_ABS", "800"))  # MW
DA_PRICE_HIGH = float(_env("ANOMALY_DA_PRICE_HIGH", "400"))  # EUR/MWh
DA_PRICE_FACTOR = float(_env("ANOMALY_DA_PRICE_FACTOR", "2.5"))  # x trailing 30-day median
WIND_FORECAST_MISS = float(_env("ANOMALY_WIND_FORECAST_MISS", "1000"))  # MW vs day-ahead forecast
SOLAR_FORECAST_MISS = float(_env("ANOMALY_SOLAR_FORECAST_MISS", "1500"))  # MW vs day-ahead forecast
LOAD_FORECAST_MISS = float(_env("ANOMALY_LOAD_FORECAST_MISS", "1000"))  # MW vs day-ahead forecast
FCR_PRICE_FACTOR = float(_env("ANOMALY_FCR_PRICE_FACTOR", "2.5"))  # x trailing 30-day median

LOG_LEVEL = _env("LOG_LEVEL", "INFO")
