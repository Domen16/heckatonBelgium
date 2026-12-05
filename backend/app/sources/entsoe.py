"""ENTSO-E Transparency Platform (optional). Runs only when ENTSOE_TOKEN is set.

Day-ahead prices for the Belgian bidding zone (documentType A44). The token is never logged.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone

from defusedxml import ElementTree as ET

from .. import config, db, http

log = logging.getLogger(__name__)

URL = "https://web-api.tp.entsoe.eu/api"
BE = "10YBE----------2"
UTC = timezone.utc
SID = "be.price.da_entsoe"


def enabled() -> bool:
    return bool(config.ENTSOE_TOKEN)


def _fmt(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y%m%d%H%M")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _minutes(resolution: str) -> int:
    m = re.fullmatch(r"PT(\d+)M", resolution or "")
    if m:
        return int(m.group(1))
    h = re.fullmatch(r"PT(\d+)H", resolution or "")
    return int(h.group(1)) * 60 if h else 60


def parse_prices(xml: bytes) -> list[tuple]:
    root = ET.fromstring(xml)
    if _local(root.tag) == "Acknowledgement_MarketDocument":
        return []  # "no matching data"
    best: dict[datetime, tuple[int, float]] = {}
    for period in root.iter():
        if _local(period.tag) != "Period":
            continue
        start = res = None
        points: dict[int, float] = {}
        for el in period.iter():
            name = _local(el.tag)
            if name == "start" and start is None:
                start = datetime.fromisoformat(el.text.replace("Z", "+00:00"))
            elif name == "resolution":
                res = _minutes(el.text)
            elif name == "Point":
                pos = price = None
                for c in el:
                    if _local(c.tag) == "position":
                        pos = int(c.text)
                    elif _local(c.tag) == "price.amount":
                        price = float(c.text)
                if pos is not None and price is not None:
                    points[pos] = price
        if start is None or not points:
            continue
        res = res or 60
        # Curve type A03 omits points equal to the previous one: carry values forward.
        last_pos = max(points)
        value = None
        for pos in range(1, last_pos + 1):
            value = points.get(pos, value)
            if value is None:
                continue
            ts = start + timedelta(minutes=res * (pos - 1))
            if ts not in best or res < best[ts][0]:
                best[ts] = (res, value)
    return [(SID, ts, v, None) for ts, (_, v) in sorted(best.items())]


def fetch(start: datetime, end: datetime) -> list[tuple]:
    params = {"securityToken": config.ENTSOE_TOKEN, "documentType": "A44", "in_Domain": BE, "out_Domain": BE,
              "periodStart": _fmt(start), "periodEnd": _fmt(end)}
    return parse_prices(http.get(URL, params=params).content)


def sync_recent() -> tuple[int, list[str]]:
    if not enabled():
        return 0, []
    now = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        return db.upsert_observations(fetch(now - timedelta(days=2), now + timedelta(days=2))), []
    except Exception as e:
        return 0, [str(e)]


def backfill(stop: threading.Event) -> tuple[int, list[str]]:
    if not enabled():
        return 0, []
    key = "backfill:entsoe:a44"
    target = config.BACKFILL_START
    top = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=2)
    total, errors = 0, []
    while not stop.is_set():
        state = db.get_state(key)
        oldest = state["oldest"] if state and state["oldest"] else top
        if oldest <= target:
            db.set_state(key, oldest=oldest, target=target, done=True, info="complete")
            break
        a = max(target, oldest - timedelta(days=31))
        try:
            n = db.upsert_observations(fetch(a, oldest))
        except Exception as e:
            errors.append(str(e))
            break
        total += n
        db.set_state(key, oldest=a, target=target, done=a <= target, info=f"{a:%Y-%m-%d}: {n} rows")
        time.sleep(2)
    return total, errors
