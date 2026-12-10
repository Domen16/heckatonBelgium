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
# With the token: power plant outages (REMIT unavailability, A80) and neighbours' generation per fuel (A75).
OUTAGE_ZONES = [z.strip() for z in _env("OUTAGE_ZONES", "BE,FR,NL,DE-LU").split(",") if z.strip()]
OUTAGE_BACKFILL_DAYS = int(_env("OUTAGE_BACKFILL_DAYS", "400"))   # the change detectors look back 400 days
OUTAGE_LONG_DAYS = int(_env("OUTAGE_LONG_DAYS", "180"))           # longer outages: construction, mothballing, closure
GEN_ZONES = [z.strip() for z in _env("GEN_ZONES", "FR,NL,DE-LU").split(",") if z.strip()]

# Rule-based anomaly thresholds (no ML, no LLM).
IMBALANCE_PRICE_ABS = float(_env("ANOMALY_IMBALANCE_PRICE_ABS", "500"))  # EUR/MWh
SYSTEM_IMBALANCE_ABS = float(_env("ANOMALY_SYSTEM_IMBALANCE_ABS", "800"))  # MW
DA_PRICE_HIGH = float(_env("ANOMALY_DA_PRICE_HIGH", "400"))  # EUR/MWh
DA_PRICE_FACTOR = float(_env("ANOMALY_DA_PRICE_FACTOR", "2.5"))  # x trailing 30-day median
WIND_FORECAST_MISS = float(_env("ANOMALY_WIND_FORECAST_MISS", "1000"))  # MW vs day-ahead forecast
SOLAR_FORECAST_MISS = float(_env("ANOMALY_SOLAR_FORECAST_MISS", "1500"))  # MW vs day-ahead forecast
LOAD_FORECAST_MISS = float(_env("ANOMALY_LOAD_FORECAST_MISS", "1000"))  # MW vs day-ahead forecast
FCR_PRICE_FACTOR = float(_env("ANOMALY_FCR_PRICE_FACTOR", "2.5"))
FORCED_OUTAGE_MW = float(_env("ANOMALY_FORCED_OUTAGE_MW", "400"))  # MW unavailable in Belgium through unplanned outages  # x trailing 30-day median
# Balancing calculations (app/balancing.py): reserves left after the projected need (%), and "unusual for this
# weekday and time" (score = (value - typical median) / typical p10-p90 width).
RESERVE_LOW_PCT = float(_env("ANOMALY_RESERVE_LOW_PCT", "30"))
TYPICAL_SCORE = float(_env("ANOMALY_TYPICAL_SCORE", "1.5"))

# ---------------------------------------------------------------- AI layer
# Writer + chat LLM. "auto": Gemini if GEMINI_API_KEY is set, else Claude if ANTHROPIC_API_KEY is set, else none.
# Gemini's terms allow only Paid Services (a Cloud project with billing) for apps used by people in the EEA.
LLM_PROVIDER = _env("LLM_PROVIDER", "auto").lower()
GEMINI_API_KEY = _env("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-3.8-flash")
# Tried in order when GEMINI_MODEL is overloaded or out of quota (comma-separated; empty = no fallback).
GEMINI_FALLBACK_MODELS = [m.strip() for m in _env("GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite").split(",") if m.strip()]
GEMINI_TIMEOUT_S = int(_env("GEMINI_TIMEOUT_S", "30"))
ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = _env("ANTHROPIC_MODEL", "claude-opus-5-5")
ANTHROPIC_EFFORT = _env("ANTHROPIC_EFFORT", "medium")
LLM_MAX_CALLS_PER_MIN = int(_env("LLM_MAX_CALLS_PER_MIN", "10"))
# Automatic briefings for new serious/critical events (LLM text at most this often; facts-only otherwise).
BRIEFING_AUTO = _env("BRIEFING_AUTO", "1") == "1"
BRIEFING_LLM_PER_HOUR = int(_env("BRIEFING_LLM_PER_HOUR", "6"))

# Embeddings (Gemini) for profile matching, personal news ranking and cross-language similarity. Needs GEMINI_API_KEY.
EMBED_MODEL = _env("EMBED_MODEL", "gemini-embedding-001")
EMBED_DIM = int(_env("EMBED_DIM", "768"))
EMBED_PER_MIN = int(_env("EMBED_PER_MIN", "90"))   # texts per minute; free tier allows 100
# Personal alerts: how far back a new profile's inbox is filled, and how many news alerts a profile gets per day at most.
ALERT_BACKFILL_DAYS = int(_env("ALERT_BACKFILL_DAYS", "3"))
NEWS_ALERTS_PER_DAY = int(_env("NEWS_ALERTS_PER_DAY", "8"))
CHANGE_ALERTS_PER_DAY = int(_env("CHANGE_ALERTS_PER_DAY", "6"))   # notifications from the change detectors

# Local classifier: any OpenAI-compatible server (Ollama, mlx_lm.server). Empty = off.
CLASSIFIER_URL = _env("CLASSIFIER_URL", "").rstrip("/")
CLASSIFIER_MODEL = _env("CLASSIFIER_MODEL", "llama3.1:latest")
CLASSIFIER_RESPONSE_FORMAT = _env("CLASSIFIER_RESPONSE_FORMAT", "json_schema")  # json_schema | json_object | none
CLASSIFIER_BATCH = int(_env("CLASSIFIER_BATCH", "20"))

# Teacher labels (python -m app.ai.label_claude). Uses ANTHROPIC_API_KEY.
LABEL_MODEL = _env("LABEL_MODEL", "claude-opus-5-5")

# Laya: the local triage model. It decides per colleague whether a change is important, which specialist agents look at
# it, and which evidence each one gets. LAYA_API=laya: convaiinnovations/laya with heads fitted on our labels, served on
# the Mac by training/laya/serve_laya.py. LAYA_API=openai: any OpenAI-compatible server with a generative model.
LAYA_API = _env("LAYA_API", "laya")
LAYA_URL = _env("LAYA_URL", "http://host.docker.internal:8765/v1" if LAYA_API == "laya" else CLASSIFIER_URL).rstrip("/")
LAYA_MODEL = _env("LAYA_MODEL", "laya-fitted" if LAYA_API == "laya" else CLASSIFIER_MODEL)
LAYA_AGENT_P = float(_env("LAYA_AGENT_P", "0.5"))  # LAYA_API=laya: a specialist is sent when Laya is at least this sure
# News through Laya (app/ai/news_laya.py; LAYA_API=laya only): every new item is classified, and Laya decides whether the
# agents check the data and who is told. shadow: stored and shown on Admin -> Pipeline; live: Laya's picks are sent.
LAYA_NEWS_MODE = _env("LAYA_NEWS_MODE", "shadow")   # off | shadow | live (also in Admin -> Laya)
LAYA_NEWS_PER_RUN = int(_env("LAYA_NEWS_PER_RUN", "25"))   # news items classified per run (every 3 minutes)
LAYA_NEWS_DAYS = int(_env("LAYA_NEWS_DAYS", "2"))          # how far back new items are picked up
NEWS_INVESTIGATIONS_PER_DAY = int(_env("NEWS_INVESTIGATIONS_PER_DAY", "6"))   # automatic data checks of news
LAYA_MODE = _env("LAYA_MODE", "shadow")            # rules | shadow (rules decide, Laya is logged) | live (Laya decides)
LAYA_TIMEOUT_S = int(_env("LAYA_TIMEOUT_S", "90"))
LAYA_MAX_PER_RUN = int(_env("LAYA_MAX_PER_RUN", "20"))   # Laya calls per profile and run (the rest wait for the next run)
LAYA_RELAX = float(_env("LAYA_RELAX", "3"))         # Laya also sees changes up to this many times less rare than the setting
# Specialist agents (hosted LLM, LLM_PROVIDER) and the lead agent that concludes.
INVESTIGATE_AUTO = _env("INVESTIGATE_AUTO", "1") == "1"
INVESTIGATIONS_PER_DAY = int(_env("INVESTIGATIONS_PER_DAY", "10"))   # automatic ones; "Investigate" in the inbox always works
AGENT_MAX_STEPS = int(_env("AGENT_MAX_STEPS", "3"))

LOG_LEVEL = _env("LOG_LEVEL", "INFO")
