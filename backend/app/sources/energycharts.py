"""Day-ahead prices from the Energy-Charts API (Fraunhofer ISE). CC BY 4.0, data from Bundesnetzagentur | SMARD.de.

The API rate-limits quickly (HTTP 429), so requests are paced and retried with backoff.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone

from .. import config, db, http
from ..catalog import price_series_id

log = logging.getLogger(__name__)

URL = "https://api.energy-charts.info/price"
UTC = timezone.utc
PACE_SECONDS = 4.0


def fetch(zone: str, start: date, end: date) -> list[tuple]:
    """Both dates inclusive."""
    data = http.get(URL, params={"bzn": zone, "start": start.isoformat(), "end": end.isoformat()},
                    retries=5, backoff=10).json()
    sid = price_series_id(zone)
    out = []
    for t, p in zip(data.get("unix_seconds") or [], data.get("price") or []):
        if p is not None:
            out.append((sid, datetime.fromtimestamp(t, UTC), float(p), None))
    return out


def sync_recent() -> tuple[int, list[str]]:
    """Yesterday to tomorrow; tomorrow's prices appear after the day-ahead auction (~12:45 CET)."""
    today = datetime.now(UTC).date()
    total, errors = 0, []
    for i, zone in enumerate(config.PRICE_ZONES):
        if i:
            time.sleep(PACE_SECONDS)
        try:
            total += db.upsert_observations(fetch(zone, today - timedelta(days=2), today + timedelta(days=1)))
        except Exception as e:
            log.warning("energy-charts %s failed: %s", zone, e)
            errors.append(f"{zone}: {e}")
    return total, errors


def backfill(stop: threading.Event) -> tuple[int, list[str]]:
    total, errors = 0, []
    target = config.BACKFILL_START.date()
    top = datetime.now(UTC).date() - timedelta(days=2)
    for zone in config.PRICE_ZONES:
        key = f"backfill:energy-charts:{zone}"
        while not stop.is_set():
            state = db.get_state(key)
            oldest = state["oldest"].date() if state and state["oldest"] else top
            if oldest <= target:
                if not (state and state["done"]):
                    db.set_state(key, oldest=_dt(oldest), target=_dt(target), done=True, info="complete")
                break
            a = max(target, oldest - timedelta(days=31))
            try:
                n = db.upsert_observations(fetch(zone, a, oldest - timedelta(days=1)))
            except Exception as e:
                log.warning("energy-charts %s backfill %s failed: %s", zone, a, e)
                errors.append(f"{zone}: {e}")
                break
            total += n
            db.set_state(key, oldest=_dt(a), target=_dt(target), done=a <= target, info=f"{a}: {n} rows in last chunk")
            log.info("energy-charts %s backfilled %s..%s (%d rows)", zone, a, oldest, n)
            time.sleep(PACE_SECONDS)
    return total, errors


def _dt(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)
