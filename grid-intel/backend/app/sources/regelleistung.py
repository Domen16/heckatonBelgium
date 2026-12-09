"""FCR capacity auction results (common European FCR auction) from regelleistung.net.

One xlsx per delivery day, six 4-hour products (NEGPOS_00_04 ... NEGPOS_20_24) in local
(Brussels/Berlin) time. Belgian columns: demand, settlement capacity price, deficit/surplus.
"""
from __future__ import annotations

import io
import logging
import re
import threading
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

from .. import config, db, http

log = logging.getLogger(__name__)

URL = "https://www.regelleistung.net/apps/cpp-publisher/api/v1/download/tenders/resultsoverview"
LOCAL = ZoneInfo("Europe/Brussels")
UTC = timezone.utc

COLUMNS = {
    "BELGIUM_SETTLEMENTCAPACITY_PRICE_[EUR/MW]": "fcr.be.price",
    "BELGIUM_DEMAND_[MW]": "fcr.be.demand",
    "CROSSBORDER_SETTLEMENTCAPACITY_PRICE_[EUR/MW]": "fcr.cb.price",
}


def fetch(day: date) -> list[tuple]:
    r = http.get(URL, params={"date": day.isoformat(), "exportFormat": "xlsx", "market": "CAPACITY", "productTypes": "FCR"})
    if not r.content.startswith(b"PK"):  # not an xlsx: no results published for that day yet
        return []
    ws = load_workbook(io.BytesIO(r.content), read_only=True, data_only=True).active
    rows = ws.iter_rows(values_only=True)
    header = [str(h or "").strip() for h in next(rows, [])]
    idx = {name: i for i, name in enumerate(header)}
    if "DATE_FROM" not in idx or "PRODUCTNAME" not in idx:
        return []
    out = []
    for row in rows:
        product = row[idx["PRODUCTNAME"]]
        day_from = row[idx["DATE_FROM"]]
        m = re.search(r"_(\d{2})_(\d{2})$", str(product or ""))
        if not m or day_from is None:
            continue
        d = day_from.date() if isinstance(day_from, datetime) else date.fromisoformat(str(day_from)[:10])
        start_local = datetime.combine(d, dtime(int(m.group(1))), tzinfo=LOCAL)
        ts = start_local.astimezone(UTC)
        for col, sid in COLUMNS.items():
            if col in idx and row[idx[col]] is not None:
                try:
                    out.append((sid, ts, float(row[idx[col]]), None))
                except (TypeError, ValueError):
                    pass
    return out


def sync_recent() -> tuple[int, list[str]]:
    today = datetime.now(LOCAL).date()
    total, errors = 0, []
    for day in (today - timedelta(days=1), today, today + timedelta(days=1)):
        try:
            total += db.upsert_observations(fetch(day))
        except Exception as e:
            errors.append(f"{day}: {e}")
        time.sleep(1)
    return total, errors


def backfill(stop: threading.Event) -> tuple[int, list[str]]:
    key = "backfill:regelleistung:fcr"
    today = datetime.now(LOCAL).date()
    target = max(today - timedelta(days=config.FCR_BACKFILL_DAYS), config.BACKFILL_START.date())
    state = db.get_state(key)
    day = state["oldest"].date() - timedelta(days=1) if state and state["oldest"] else today - timedelta(days=2)
    total, errors = 0, []
    while day >= target and not stop.is_set():
        try:
            n = db.upsert_observations(fetch(day))
        except Exception as e:
            errors.append(f"{day}: {e}")
            break
        total += n
        db.set_state(key, oldest=datetime(day.year, day.month, day.day, tzinfo=UTC),
                     target=datetime(target.year, target.month, target.day, tzinfo=UTC),
                     done=day <= target, info=f"{day}: {n} rows")
        day -= timedelta(days=1)
        time.sleep(1)
    return total, errors
