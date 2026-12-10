"""/live: Grid Intel's live balancing data, relayed read-only for the Visualizer page (approved 2026-12-10).

  GET /live/catalogue                   the panels and series the page can show (fixed whitelist, with name and unit)
  GET /live?panels=balance,reserves&minutes=180
                                        recent values of the panels' series (1-minute data as Grid Intel stores it,
                                        bucketed by Grid Intel when the window is long), the latest value of each,
                                        and the newest balancing / data-quality alerts

Why a relay: the 1-minute data and the balancing calculations live in Grid Intel's database, and the web app talks
only to this API. This adds no storage and no writes: every call is answered from Grid Intel's own API
(http://gridintel-api:8000, internal to the Compose project). Only whitelisted series ids are ever requested.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import requests
from fastapi import Depends, HTTPException, Query

from .main import app, require

GI = os.environ.get("GRIDINTEL_URL", "http://gridintel-api:8000").rstrip("/")
GI_PUBLIC = os.environ.get("GRIDINTEL_PUBLIC_URL", "http://localhost:8080").rstrip("/")
TIMEOUT = 15

# The whitelist: panel -> (title, explanation, [(series id, role)]). role "line" = drawn; "band" = shaded range
# (typical p10-p90); "ref" = dashed reference line. Series ids are Grid Intel's.
PANELS: dict[str, dict] = {
    "balance": {"title": "System balance", "unit": "MW",
                "note": "Elia's 1-minute system imbalance (SI) and area control error (ACE); negative = short. "
                        "The projection is the 15-minute mean (Grid Intel estimate).",
                "series": [("be.imbalance.si_1m", "line"), ("be.imbalance.ace_1m", "line"),
                           ("be.calc.si_proj15_1m", "ref")]},
    "regulation": {"title": "Regulation (NRV = ACE − SI)", "unit": "MW",
                   "note": "aFRR + IGCC as Elia publishes them per minute; 'other' is what they do not explain "
                           "(mostly mFRR, an inference).",
                   "series": [("be.calc.nrv_partial_1m", "line"), ("be.calc.nrv_other_1m", "line")]},
    "reserves": {"title": "Reserves left after the projected imbalance", "unit": "%",
                 "note": "aFRR + mFRR offered (ENTSO-E) minus the projected need. Below 30%: low; below 0%: cannot "
                         "cover (estimate).",
                 "series": [("be.calc.reserve_left_up_pct_1m", "line"), ("be.calc.reserve_left_down_pct_1m", "line")]},
    "afrr": {"title": "aFRR in use (% of offered)", "unit": "%",
             "note": "Activated aFRR (Elia, 1 min) as a share of the aFRR energy offered for the quarter-hour.",
             "series": [("be.calc.afrr_use_up_pct_1m", "line"), ("be.calc.afrr_use_down_pct_1m", "line")]},
    "mfrr": {"title": "mFRR advisory", "unit": "flag",
             "note": "+1 upward / −1 downward when the projected need exceeds 1.25× the aFRR offered (backtest: 74% "
                     "precision). Advisory, not an instruction.",
             "series": [("be.calc.mfrr_advice_1m", "line")]},
    "price": {"title": "Imbalance price vs typical", "unit": "€/MWh",
              "note": "Elia's published price, the in-quarter estimate, and the typical range for this weekday and "
                      "time (p10-p90 over 8 weeks).",
              "series": [("be.imbalance.price", "line"), ("be.calc.imb_price_est", "line"),
                         ("be.calc.typical.price.p10", "band"), ("be.calc.typical.price.p90", "band"),
                         ("be.calc.typical.price.p50", "ref")]},
    "forecast": {"title": "Forecast error, last 24 h (mean absolute)", "unit": "MW",
                 "note": "Measured minus day-ahead forecast (Elia), rolling over 24 hours.",
                 "series": [("be.calc.fc_err.load.mae_24h", "line"), ("be.calc.fc_err.wind.mae_24h", "line"),
                            ("be.calc.fc_err.solar.mae_24h", "line")]},
}
ALERT_RULES = ("reserve_low_up", "reserve_low_down", "mfrr_advice", "si_unusual_for_time", "price_unusual_for_time",
               "dq_missing", "dq_frozen", "dq_range", "system_imbalance_large", "imbalance_price_extreme")


def _gi(path: str, params: dict) -> dict:
    try:
        r = requests.get(f"{GI}{path}", params=params, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except requests.RequestException as e:
        raise HTTPException(502, f"Grid Intel is not reachable ({type(e).__name__})") from e


def _names() -> dict[str, dict]:
    ids = {sid for p in PANELS.values() for sid, _ in p["series"]}
    return {s["id"]: {"name": s["name"], "unit": s["unit"], "description": s.get("description") or "",
                      "last_ts": s.get("last_ts")}
            for s in _gi("/api/series", {})["series"] if s["id"] in ids}


@app.get("/live/catalogue", tags=["live"], summary="Panels and series of the live Visualizer (Grid Intel, read-only)")
def live_catalogue(user=Depends(require("read"))):
    names = _names()
    return {"panels": [{"key": k, "title": p["title"], "unit": p["unit"], "note": p["note"],
                        "series": [{"id": sid, "role": role, **names.get(sid, {"name": sid, "unit": p["unit"]})}
                                   for sid, role in p["series"]]}
                       for k, p in PANELS.items()],
            "source": "Grid Intel (Elia Open Data, ENTSO-E; calculations by app/balancing.py)", "public_url": GI_PUBLIC}


@app.get("/live", tags=["live"], summary="Recent live values for chosen panels, latest values and balancing alerts")
def live(panels: str = Query("balance,reserves,price", description="comma-separated panel keys"),
         minutes: int = Query(180, ge=15, le=2880, description="window, up to 2 days"),
         user=Depends(require("read"))):
    keys = [k.strip() for k in panels.split(",") if k.strip()]
    bad = [k for k in keys if k not in PANELS]
    if bad or not keys:
        raise HTTPException(422, f"unknown panel(s) {bad}; choose from {list(PANELS)}")
    ids = list(dict.fromkeys(sid for k in keys for sid, _ in PANELS[k]["series"]))
    now = datetime.now(timezone.utc)
    obs = _gi("/api/observations", {"ids": ",".join(ids), "start": (now - timedelta(minutes=minutes)).isoformat(),
                                    "end": (now + timedelta(minutes=1)).isoformat(), "max_points": 1500})
    latest = _gi("/api/latest", {"ids": ",".join(ids)})
    ev = _gi("/api/events", {"start": (now - timedelta(hours=24)).isoformat(), "limit": 200})["events"]
    alerts = [{"id": e["id"], "rule": e["rule"], "severity": e["severity"], "title": e["title"],
               "ts_start": e["ts_start"], "ts_end": e["ts_end"], "series_id": e["series_id"],
               "link": f"{GI_PUBLIC}/events/{e['id']}"}
              for e in ev if e["rule"] in ALERT_RULES][:12]
    return {"now": now.isoformat(), "minutes": minutes, "bucket_seconds": obs.get("bucket_seconds"),
            "series": {sid: {"t": s["t"], "v": s["v"]} for sid, s in obs["series"].items()},
            "latest": {sid: {"ts": v["ts"], "value": v["value"], "quality": v.get("quality")}
                       for sid, v in latest.items()},
            "alerts": alerts}
