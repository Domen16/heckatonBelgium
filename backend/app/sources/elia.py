"""Elia Open Data (Opendatasoft Explore API v2.1). No key needed; Elia Open Data Licence.

Each Elia topic comes as a pair: a validated history dataset (updated daily) and a
near real-time (NRT) dataset that only holds the current day. Both write to the same
series; later fetches overwrite earlier ones, so revised NRT values are picked up.
"""
from __future__ import annotations

import logging
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from .. import config, db, http
from ..catalog import slug

log = logging.getLogger(__name__)

BASE = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets"
UTC = timezone.utc
CHUNK = timedelta(days=31)

Obs = tuple  # (series_id, ts, value, quality)
Mapper = Callable[[list[dict]], list[Obs]]


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _lit(d: datetime) -> str:
    return d.astimezone(UTC).strftime("date'%Y-%m-%dT%H:%M:%SZ'")


def _f(v) -> float | None:
    return None if v is None else float(v)


# ---------------------------------------------------------------- row mappers

def fields(mapping: dict[str, str], quality: str | None = "qualitystatus") -> Mapper:
    """One output series per field."""
    def m(rows: list[dict]) -> list[Obs]:
        out = []
        for r in rows:
            t = _ts(r["datetime"])
            q = r.get(quality) if quality else None
            for field, sid in mapping.items():
                v = r.get(field)
                if v is not None:
                    out.append((sid, t, float(v), q))
        return out
    return m


def _fields_select(mapping: dict[str, str], quality: str | None = "qualitystatus") -> str:
    cols = ["datetime"] + ([quality] if quality else []) + list(mapping)
    return ", ".join(cols)


WIND_AGG = ("sum({m}) as m, count({m}) as mc, sum(mostrecentforecast) as f, count(mostrecentforecast) as fc, "
            "sum(dayaheadforecast) as d, count(dayaheadforecast) as dc, sum(monitoredcapacity) as cap, "
            "count(monitoredcapacity) as capc, count(*) as n")


def wind(rows: list[dict]) -> list[Obs]:
    """Rows grouped by (datetime, offshoreonshore). Sums are only kept when every region reported,
    because a partial sum would understate the total."""
    out: list[Obs] = []
    by_ts: dict[datetime, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        t = _ts(r["datetime"])
        kind = (r.get("offshoreonshore") or "").lower()
        by_ts[t][kind] = r
        if kind in ("offshore", "onshore") and r["n"] and r["mc"] == r["n"]:
            out.append((f"be.wind.{kind}.measured", t, _f(r["m"]), None))
    for t, kinds in by_ts.items():
        if set(kinds) != {"offshore", "onshore"}:
            continue
        parts = list(kinds.values())
        for alias, sid in (("m", "be.wind.measured"), ("f", "be.wind.forecast"),
                           ("d", "be.wind.forecast_da"), ("cap", "be.wind.capacity")):
            if all(p["n"] and p[alias + "c"] == p["n"] for p in parts):
                out.append((sid, t, sum(float(p[alias]) for p in parts), None))
    return out


def generation(rows: list[dict]) -> list[Obs]:
    out = []
    for r in rows:
        if r["n"] and r["c"] == r["n"] and r.get("fueltypepublication"):
            out.append((f"be.gen.{slug(r['fueltypepublication'])}", _ts(r["datetime"]), _f(r["p"]), None))
    return out


def flows(rows: list[dict]) -> list[Obs]:
    out = []
    for r in rows:
        if r.get("controlarea") and r.get("physicalflowatborder") is not None:
            out.append((f"be.flow.{slug(r['controlarea'])}", _ts(r["datetime"]), float(r["physicalflowatborder"]), None))
    return out


# ---------------------------------------------------------------- dataset definitions

@dataclass
class Dataset:
    id: str
    mode: str                      # hist | nrt | minute
    select: str
    mapper: Mapper
    where: str | None = None
    group_by: str | None = None
    first: datetime | None = None  # data starts here (skip older windows)
    last: datetime | None = None   # data ends here (legacy datasets)

    def fetch(self, start: datetime | None = None, end: datetime | None = None) -> list[dict]:
        conds = [f"({self.where})"] if self.where else []
        if start:
            conds.append(f"datetime >= {_lit(start)}")
        if end:
            conds.append(f"datetime < {_lit(end)}")
        params = {"select": self.select, "order_by": "datetime"}
        if conds:
            params["where"] = " and ".join(conds)
        if self.group_by:
            params["group_by"] = self.group_by
        return http.get(f"{BASE}/{self.id}/exports/json", params=params).json()

    def sync(self, start: datetime | None = None, end: datetime | None = None) -> int:
        if self.first and end and end <= self.first:
            return 0
        if self.last and start and start >= self.last:
            return 0
        return db.upsert_observations(self.mapper(self.fetch(start, end)))


IMB = {"imbalanceprice": "be.imbalance.price", "systemimbalance": "be.imbalance.si", "ace": "be.imbalance.ace",
       "marginalincrementalprice": "be.imbalance.mip", "marginaldecrementalprice": "be.imbalance.mdp",
       "alpha": "be.imbalance.alpha"}
IMB_LEGACY = {"positiveimbalanceprice": "be.imbalance.price_pos", "negativeimbalanceprice": "be.imbalance.price_neg",
              "systemimbalance": "be.imbalance.si", "marginalincrementalprice": "be.imbalance.mip",
              "marginaldecrementalprice": "be.imbalance.mdp", "alpha": "be.imbalance.alpha"}
MINUTE = {"systemimbalance": "be.imbalance.si_1m", "ace": "be.imbalance.ace_1m",
          "afrrvolumeup": "be.balancing.afrr_up_1m", "afrrvolumedown": "be.balancing.afrr_down_1m",
          "igccvolumeup": "be.balancing.igcc_up_1m", "igccvolumedown": "be.balancing.igcc_down_1m"}
LOAD_HIST = {"totalload": "be.load.measured", "mostrecentforecast": "be.load.forecast", "dayaheadforecast": "be.load.forecast_da"}
LOAD_NRT = {"measured": "be.load.measured", "mostrecentforecast": "be.load.forecast", "dayaheadforecast": "be.load.forecast_da"}
SOLAR_OLD = {"measured": "be.solar.measured", "mostrecentforecast": "be.solar.forecast",
             "dayaheadforecast": "be.solar.forecast_da", "monitoredcapacity": "be.solar.capacity"}
SOLAR_NEW = {"measured_upscaled": "be.solar.measured", "mostrecentforecast": "be.solar.forecast",
             "dayaheadforecast": "be.solar.forecast_da", "monitoredcapacity": "be.solar.capacity"}

IMB_SWITCH = datetime(2024, 5, 21, 22, 0, tzinfo=UTC)    # single imbalance price from 22 May 2024 (local)
SOLAR_SWITCH = datetime(2026, 10, 25, 23, 0, tzinfo=UTC)  # ods032 -> ods209

DATASETS: list[Dataset] = [
    # history (validated, updated daily)
    Dataset("ods134", "hist", _fields_select(IMB), fields(IMB), first=IMB_SWITCH),
    Dataset("ods047", "hist", _fields_select(IMB_LEGACY), fields(IMB_LEGACY), last=IMB_SWITCH),
    Dataset("ods001", "hist", _fields_select(LOAD_HIST, None), fields(LOAD_HIST, None)),
    Dataset("ods031", "hist", "datetime, offshoreonshore, " + WIND_AGG.format(m="measured"), wind,
            group_by="datetime, offshoreonshore"),
    Dataset("ods032", "hist", _fields_select(SOLAR_OLD, None), fields(SOLAR_OLD, None),
            where="region = 'Belgium'", last=SOLAR_SWITCH),
    Dataset("ods209", "hist", _fields_select(SOLAR_NEW, None), fields(SOLAR_NEW, None),
            where="region = 'Belgium' and gridconnectiontype = 'Total'", first=SOLAR_SWITCH),
    Dataset("ods201", "hist", "datetime, fueltypepublication, sum(generatedpower) as p, count(generatedpower) as c, count(*) as n",
            generation, group_by="datetime, fueltypepublication"),
    Dataset("ods026", "hist", "datetime, controlarea, physicalflowatborder", flows),
    # near real-time (current day, a few minutes behind)
    Dataset("ods162", "nrt", _fields_select(IMB), fields(IMB)),
    Dataset("ods002", "nrt", _fields_select(LOAD_NRT, None), fields(LOAD_NRT, None)),
    Dataset("ods086", "nrt", "datetime, offshoreonshore, " + WIND_AGG.format(m="realtime"), wind,
            group_by="datetime, offshoreonshore"),
    Dataset("ods210", "nrt", _fields_select(SOLAR_OLD, None), fields(SOLAR_OLD, None),
            where="region = 'Belgium' and gridconnectiontype = 'Total'"),
    Dataset("ods160", "nrt", "datetime, controlarea, physicalflowatborder", flows),
    # 1-minute balancing data (current day)
    Dataset("ods169", "minute", _fields_select(MINUTE), fields(MINUTE)),
]
BY_ID = {d.id: d for d in DATASETS}


def _now() -> datetime:
    return datetime.now(UTC)


def _day_floor(d: datetime) -> datetime:
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


# ---------------------------------------------------------------- jobs

def sync_nrt(mode: str = "nrt") -> tuple[int, list[str]]:
    """Fetch the whole (small) NRT datasets. Returns (rows changed, errors)."""
    total, errors = 0, []
    for d in DATASETS:
        if d.mode != mode:
            continue
        try:
            total += d.sync()
        except Exception as e:  # keep going with the other datasets
            log.warning("elia %s failed: %s", d.id, e)
            errors.append(f"{d.id}: {e}")
    return total, errors


def sync_recent() -> tuple[int, list[str]]:
    """Re-fetch the last days of every history dataset (validation updates, D+1 data, forecasts ahead).
    Catches up from the last successful run if the collector was down."""
    total, errors = 0, []
    now = _now()
    for d in DATASETS:
        if d.mode != "hist" or (d.last and d.last < now - timedelta(days=3)):
            continue
        key = f"recent:elia:{d.id}"
        state = db.get_state(key)
        start = _day_floor(now - timedelta(days=3))
        if state and state["oldest"]:
            start = min(start, state["oldest"] - timedelta(days=1))
        end = now + timedelta(days=10)
        try:
            a = start
            while a < end:
                b = min(a + CHUNK, end)
                total += d.sync(a, b)
                a = b
            db.set_state(key, oldest=now, info="last successful recent sync")
        except Exception as e:
            log.warning("elia %s recent failed: %s", d.id, e)
            errors.append(f"{d.id}: {e}")
    return total, errors


def backfill(stop: threading.Event) -> tuple[int, list[str]]:
    """Walk every history dataset backwards in 31-day chunks down to BACKFILL_START.
    Round-robin across datasets so the recent months of every topic arrive first. Resumable."""
    total, errors = 0, []
    target = config.BACKFILL_START
    top = _day_floor(_now() - timedelta(days=3))
    failed: set[str] = set()
    while not stop.is_set():
        progressed = False
        for d in DATASETS:
            if d.mode != "hist" or d.id in failed or stop.is_set():
                continue
            key = f"backfill:elia:{d.id}"
            lo = max(target, d.first) if d.first else target
            state = db.get_state(key)
            if state and state["oldest"]:
                oldest = state["oldest"]
            else:
                oldest = min(top, d.last) if d.last else top
            if oldest <= lo:
                if not (state and state["done"] and state["target"] == lo):
                    db.set_state(key, oldest=oldest, target=lo, done=True, info="complete")
                continue
            a = max(lo, oldest - CHUNK)
            try:
                n = d.sync(a, oldest)
            except Exception as e:
                log.warning("elia %s backfill %s..%s failed: %s", d.id, a.date(), oldest.date(), e)
                errors.append(f"{d.id}: {e}")
                failed.add(d.id)  # retried on the next backfill run
                continue
            total += n
            db.set_state(key, oldest=a, target=lo, done=a <= lo, info=f"{a:%Y-%m-%d}: {n} rows in last chunk")
            log.info("elia %s backfilled %s..%s (%d rows)", d.id, a.date(), oldest.date(), n)
            progressed = True
        if not progressed:
            break
    return total, errors


# ---------------------------------------------------------------- Elia open-data news

def fetch_news() -> list[dict]:
    """The 'open-data-news' dataset: Elia's announcements about its open data (new datasets, changes, outages)."""
    rows = http.get(f"{BASE}/open-data-news/exports/json",
                    params={"order_by": "date desc", "limit": 200}).json()
    items = []
    for r in rows:
        title = (r.get("headline") or "").strip()
        if not title:
            continue
        date = r.get("date")
        published = None
        if date:
            published = datetime.fromisoformat(date if "T" in date else f"{date}T00:00:00+00:00")
            if published.tzinfo is None:
                published = published.replace(tzinfo=UTC)
        items.append({
            "source": "Elia Open Data news",
            "guid": f"{date}|{title}",
            "url": r.get("link") or "https://opendata.elia.be/explore/dataset/open-data-news/",
            "title": title,
            "summary": (r.get("news") or "")[:1200] or None,
            "language": (r.get("language") or "en").lower()[:5],
            "scope": "tso",
            "published_at": published,
        })
    return items
