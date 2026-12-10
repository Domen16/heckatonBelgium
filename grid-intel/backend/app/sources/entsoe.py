"""ENTSO-E Transparency Platform (optional). Runs only when ENTSOE_TOKEN is set. The token is never logged.

- Day-ahead prices for the Belgian bidding zone (A44), a cross-check of Energy-Charts.
- Power plant outages (A80, REMIT unavailability of production and generation units) for Belgium and its
  neighbours, stored in `outages` and summed into hourly "unavailable capacity" series per zone and fuel.
- Actual generation per production type (A75) for the neighbours, as hourly series per fuel.
"""
from __future__ import annotations

import io
import json
import logging
import math
import re
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone

import numpy as np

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


# ---------------------------------------------------------------- offered balancing energy (A24)

BID_PROCESS = {"A51": "afrr", "A47": "mfrr"}      # processType -> product
BID_DIRECTION = {"A01": "up", "A02": "down"}      # flowDirection.direction
_bids_backfilled = False


def parse_bids(xml: bytes, product: str) -> list[tuple]:
    """Aggregated balancing energy bids (A24) -> rows for be.reserve.<product>_offered_<up|down>, MW per quarter-hour.
    Several TimeSeries per direction (standard and specific products) are summed. Curve type A03 leaves out points
    equal to the previous one, so values are carried forward to the end of each Period."""
    root = ET.fromstring(xml)
    if _local(root.tag) == "Acknowledgement_MarketDocument":
        return []
    total: dict[tuple[str, datetime], float] = {}
    for ts_el in root.iter():
        if _local(ts_el.tag) != "TimeSeries":
            continue
        direction = next((BID_DIRECTION.get(e.text) for e in ts_el.iter() if _local(e.tag) == "flowDirection.direction"), None)
        if direction is None:
            continue
        for period in ts_el.iter():
            if _local(period.tag) != "Period":
                continue
            start = end = None
            res = 15
            points: dict[int, float] = {}
            for el in period.iter():
                name = _local(el.tag)
                if name == "start" and start is None:
                    start = datetime.fromisoformat(el.text.replace("Z", "+00:00"))
                elif name == "end" and end is None:
                    end = datetime.fromisoformat(el.text.replace("Z", "+00:00"))
                elif name == "resolution":
                    res = _minutes(el.text)
                elif name == "Point":
                    pos = qty = None
                    for c in el:
                        if _local(c.tag) == "position":
                            pos = int(c.text)
                        elif _local(c.tag) == "quantity":
                            qty = float(c.text)
                    if pos is not None and qty is not None:
                        points[pos] = qty
            if start is None or not points:
                continue
            n = int((end - start).total_seconds() // (res * 60)) if end else max(points)
            value = None
            for pos in range(1, max(n, max(points)) + 1):
                value = points.get(pos, value)
                if value is None:
                    continue
                ts = start + timedelta(minutes=res * (pos - 1))
                total[(direction, ts)] = total.get((direction, ts), 0.0) + value
    return [(f"be.reserve.{product}_offered_{d}", ts, v, None) for (d, ts), v in sorted(total.items(), key=lambda x: x[0][1])]


def sync_bids() -> tuple[int, list[str]]:
    """aFRR and mFRR energy offered in Belgium, past days to tomorrow. The first run reads 14 days back."""
    global _bids_backfilled
    if not enabled():
        return 0, []
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=1 if _bids_backfilled else 14)
    total, errors = 0, []
    for process, product in BID_PROCESS.items():
        a = start
        while a < today + timedelta(days=2):
            b = min(a + timedelta(days=7), today + timedelta(days=2))
            try:
                content = _get(documentType="A24", processType=process, area_Domain=BE,
                               periodStart=_fmt(a), periodEnd=_fmt(b))
                total += db.upsert_observations(parse_bids(content, product))
            except Exception as e:
                errors.append(f"A24/{process} {a:%Y-%m-%d}: {e}")
            a = b
    if not errors:
        _bids_backfilled = True
    return total, errors


# ---------------------------------------------------------------- shared

ZONES = {"BE": "10YBE----------2", "FR": "10YFR-RTE------C", "NL": "10YNL----------L", "DE-LU": "10Y1001A1001A82H"}
CODE_ZONE = {v: k for k, v in ZONES.items()}
# ENTSO-E production types, as plain fuel names.
FUEL_BY_PSR = {"B01": "biomass", "B02": "lignite", "B03": "coal-derived gas", "B04": "gas", "B05": "hard coal", "B06": "oil",
               "B07": "oil shale", "B08": "peat", "B09": "geothermal", "B10": "hydro", "B11": "hydro", "B12": "hydro",
               "B13": "marine", "B14": "nuclear", "B15": "other renewable", "B16": "solar", "B17": "waste", "B18": "wind",
               "B19": "wind", "B20": "other", "B25": "storage"}
PAGE = 200          # the platform returns at most 200 reports per request; more need the offset parameter
MAX_OFFSET = 4800


def _get(**params) -> bytes:
    params["securityToken"] = config.ENTSOE_TOKEN
    return http.get(URL, params=params).content


def _ack(xml: bytes) -> str | None:
    """The reason text of an acknowledgement ("No matching data found"), or None for a data document."""
    if not xml.lstrip().startswith(b"<") or b"Acknowledgement_MarketDocument" not in xml[:400]:
        return None
    m = re.search(rb"<text>([^<]*)</text>", xml)
    return m.group(1).decode("utf-8", "replace") if m else "acknowledgement without text"


def _no_data(reason: str) -> bool:
    return "no matching data" in reason.lower()


def _text(el, name: str) -> str | None:
    for c in el:
        if _local(c.tag) == name:
            return (c.text or "").strip()
    return None


def _ts(text: str | None) -> datetime | None:
    if not text:
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def _hour(t: datetime) -> datetime:
    return t.replace(minute=0, second=0, microsecond=0)


# ---------------------------------------------------------------- outages (A80)

def parse_outage_doc(xml: bytes) -> list[dict]:
    """One report (Unavailability_MarketDocument) -> one row per generation unit in it."""
    root = ET.fromstring(xml)
    if _local(root.tag) != "Unavailability_MarketDocument":
        return []
    mrid = _text(root, "mRID")
    revision = int(_text(root, "revisionNumber") or 1)
    published = _ts(_text(root, "createdDateTime"))
    status = "active"
    reasons: list[tuple[str, str]] = []
    for c in root:
        name = _local(c.tag)
        if name == "docStatus":
            status = {"A09": "cancelled", "A13": "withdrawn"}.get(_text(c, "value") or "", "active")
        elif name == "Reason":
            reasons.append((_text(c, "code") or "", _text(c, "text") or ""))
    out = []
    for ts in root:
        if _local(ts.tag) != "TimeSeries":
            continue
        own_reasons = [(_text(c, "code") or "", _text(c, "text") or "") for c in ts if _local(c.tag) == "Reason"]
        rs = own_reasons or reasons
        start = _ts(f"{_text(ts, 'start_DateAndOrTime.date')}T{_text(ts, 'start_DateAndOrTime.time') or '00:00:00Z'}")
        end = _ts(f"{_text(ts, 'end_DateAndOrTime.date')}T{_text(ts, 'end_DateAndOrTime.time') or '00:00:00Z'}")
        psr = _text(ts, "production_RegisteredResource.pSRType.psrType")
        plant_id = _text(ts, "production_RegisteredResource.mRID")
        plant = _text(ts, "production_RegisteredResource.name")
        unit_id = _text(ts, "production_RegisteredResource.pSRType.powerSystemResources.mRID") or plant_id
        unit = _text(ts, "production_RegisteredResource.pSRType.powerSystemResources.name") or plant
        nominal = _text(ts, "production_RegisteredResource.pSRType.powerSystemResources.nominalP")
        nominal = float(nominal) if nominal else None
        periods = []
        for ap in ts:
            if _local(ap.tag) != "Available_Period":
                continue
            p_start = p_end = None
            res = 60
            pts: list[tuple[int, float]] = []
            for el in ap:
                name = _local(el.tag)
                if name == "timeInterval":
                    p_start, p_end = _ts(_text(el, "start")), _ts(_text(el, "end"))
                elif name == "resolution":
                    res = _minutes(el.text)
                elif name == "Point":
                    pos, q = _text(el, "position"), _text(el, "quantity")
                    if pos and q:
                        pts.append((int(pos), float(q)))
            if not p_start or not p_end or not pts:
                continue
            pts.sort()
            # Curve type A03: a point holds until the next point, the last one until the end of the interval.
            for k, (pos, q) in enumerate(pts):
                a = p_start + timedelta(minutes=res * (pos - 1))
                b = p_start + timedelta(minutes=res * (pts[k + 1][0] - 1)) if k + 1 < len(pts) else p_end
                if b > a:
                    periods.append([a.isoformat(), min(b, p_end).isoformat(), q])
        if not (mrid and unit_id and start and end):
            continue
        gaps = [nominal - p[2] for p in periods] if nominal is not None else []
        out.append({
            "mrid": mrid, "unit_id": unit_id, "revision": revision, "status": status,
            "kind": "forced" if _text(ts, "businessType") == "A54" else "planned",
            "zone": CODE_ZONE.get(_text(ts, "biddingZone_Domain.mRID") or "", _text(ts, "biddingZone_Domain.mRID") or "?"),
            "unit_name": unit, "plant_name": plant, "location": _text(ts, "production_RegisteredResource.location.name"),
            "psr_type": psr, "fuel": FUEL_BY_PSR.get(psr or "", "other"), "nominal_mw": nominal,
            "unavailable_mw": max(0.0, max(gaps)) if gaps else 0.0,
            "ts_start": start, "ts_end": end, "periods": json.dumps(periods),
            "reason_code": ",".join(c for c, _ in rs if c) or None,
            "reason": " ".join(t for _, t in rs if t)[:1000] or None, "published_at": published,
        })
    return out


def fetch_outages(zone: str, start: datetime, end: datetime, **extra) -> list[dict]:
    """All reports for a zone whose outage overlaps [start, end) (at most one year), page by page."""
    rows: list[dict] = []
    offset = 0
    while True:
        content = _get(documentType="A80", BiddingZone_Domain=ZONES[zone], periodStart=_fmt(start), periodEnd=_fmt(end),
                       offset=str(offset), **extra)
        reason = _ack(content)
        if reason is not None:
            if _no_data(reason):
                break
            raise http.FetchError(f"ENTSO-E A80 {zone}: {reason[:200]}")
        z = zipfile.ZipFile(io.BytesIO(content))
        names = z.namelist()
        for n in names:
            rows.extend(parse_outage_doc(z.read(n)))
        if len(names) < PAGE or offset >= MAX_OFFSET:
            break
        offset += PAGE
    return rows


def upsert_outages(rows: list[dict]) -> int:
    """Insert or update reports; an older revision never replaces a newer one. Returns rows inserted or changed."""
    if not rows:
        return 0
    best: dict[tuple, dict] = {}
    for r in rows:
        k = (r["mrid"], r["unit_id"])
        if k not in best or r["revision"] >= best[k]["revision"]:
            best[k] = r
    with db.pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO outages (mrid, unit_id, revision, status, kind, zone, unit_name, plant_name, location, psr_type,
                                       fuel, nominal_mw, unavailable_mw, ts_start, ts_end, periods, reason_code, reason, published_at)
                   VALUES (%(mrid)s, %(unit_id)s, %(revision)s, %(status)s, %(kind)s, %(zone)s, %(unit_name)s, %(plant_name)s,
                           %(location)s, %(psr_type)s, %(fuel)s, %(nominal_mw)s, %(unavailable_mw)s, %(ts_start)s, %(ts_end)s,
                           %(periods)s::jsonb, %(reason_code)s, %(reason)s, %(published_at)s)
                   ON CONFLICT (mrid, unit_id) DO UPDATE SET
                       revision = EXCLUDED.revision, status = EXCLUDED.status, kind = EXCLUDED.kind, unit_name = EXCLUDED.unit_name,
                       plant_name = EXCLUDED.plant_name, nominal_mw = EXCLUDED.nominal_mw, unavailable_mw = EXCLUDED.unavailable_mw,
                       ts_start = EXCLUDED.ts_start, ts_end = EXCLUDED.ts_end, periods = EXCLUDED.periods,
                       reason_code = EXCLUDED.reason_code, reason = EXCLUDED.reason, published_at = EXCLUDED.published_at,
                       fetched_at = now()
                   WHERE EXCLUDED.revision >= outages.revision
                     AND (outages.revision, outages.status, outages.kind, outages.ts_start, outages.ts_end, outages.unavailable_mw,
                          outages.periods, outages.reason)
                         IS DISTINCT FROM (EXCLUDED.revision, EXCLUDED.status, EXCLUDED.kind, EXCLUDED.ts_start, EXCLUDED.ts_end,
                          EXCLUDED.unavailable_mw, EXCLUDED.periods, EXCLUDED.reason)""",
                list(best.values()))
            return max(cur.rowcount, 0)


OUTAGE_FUTURE_DAYS = 60
OUTAGE_GROUPS = {"nuclear": {"nuclear"}, "gas": {"gas"}, "coal": {"hard coal", "lignite"}, "hydro": {"hydro"}}


def outage_series(zone: str, now: datetime | None = None) -> int:
    """Hourly unavailable capacity for one zone: all units, unplanned only, and per fuel.

    Each unit counts once per hour, with the largest gap any of its reports gives (two reports for the same unit
    often overlap). An hour counts when its middle falls inside an outage period."""
    now = now or datetime.now(UTC)
    start = _hour(now - timedelta(days=config.OUTAGE_BACKFILL_DAYS))
    # Only hours whose reports have all loaded: before that, a sum would be too low, and the change detectors would
    # take any recent value for a record. The history loads newest first, so coverage grows backwards.
    state = db.get_state(f"backfill:entsoe:outages:{zone}")
    if not state or not state["oldest"]:
        return 0
    if not state["done"]:
        start = max(start, _hour(state["oldest"]) + timedelta(hours=1))
    end = _hour(now + timedelta(days=OUTAGE_FUTURE_DAYS))
    n = int((end - start).total_seconds() // 3600)
    if n <= 0:
        return 0
    with db.pool.connection() as conn:
        rows = conn.execute(
            """SELECT unit_id, kind, fuel, nominal_mw, periods FROM outages
               WHERE zone = %s AND status = 'active' AND nominal_mw IS NOT NULL AND ts_end > %s AND ts_start < %s""",
            (zone, start, end)).fetchall()
    if not rows:
        return 0
    units: dict[str, tuple[str, np.ndarray, np.ndarray]] = {}

    def idx(t: datetime) -> int:
        return math.ceil((t - start).total_seconds() / 3600 - 0.5)

    for unit_id, kind, fuel, nominal, periods in rows:
        fuel_, all_, forced = units.setdefault(unit_id, (fuel, np.zeros(n), np.zeros(n)))
        for a, b, available in periods:
            gap = nominal - available
            if gap <= 0.5:
                continue
            i0, i1 = max(0, idx(_ts(a))), min(n, idx(_ts(b)))
            if i1 <= i0:
                continue
            np.maximum(all_[i0:i1], gap, out=all_[i0:i1])
            if kind == "forced":
                np.maximum(forced[i0:i1], gap, out=forced[i0:i1])
    z = zone.lower()
    series = {f"{z}.outage.total": sum(u[1] for u in units.values()),
              f"{z}.outage.forced": sum(u[2] for u in units.values())}
    for group, fuels in OUTAGE_GROUPS.items():
        arr = sum((u[1] for u in units.values() if u[0] in fuels), np.zeros(n))
        if arr.any():
            series[f"{z}.outage.{group}"] = arr
    out = []
    for sid, arr in series.items():
        out.extend((sid, start + timedelta(hours=h), round(float(v), 1), None) for h, v in enumerate(arr))
    return db.upsert_observations(out)


def sync_outages() -> tuple[int, list[str]]:
    """Reports created or changed since the last check (cancellations included), then the zone's hourly series.
    Once a day also every report overlapping the next OUTAGE_FUTURE_DAYS, so outages planned long ago are in view
    by the time they come close."""
    if not enabled():
        return 0, []
    now = datetime.now(UTC)
    total, errors = 0, []
    for zone in config.OUTAGE_ZONES:
        key, full_key = f"outages:{zone}", f"outages:{zone}:ahead"
        state, full = db.get_state(key), db.get_state(full_key)
        since = state["oldest"] - timedelta(hours=2) if state and state["oldest"] else now - timedelta(days=3)
        window = dict(PeriodStartUpdate=_fmt(since), PeriodEndUpdate=_fmt(now))
        try:
            rows = fetch_outages(zone, now - timedelta(days=200), now + timedelta(days=160), **window)
            rows += fetch_outages(zone, now - timedelta(days=200), now + timedelta(days=160), docStatus="A09", **window)
            if not full or not full["oldest"] or full["oldest"] < now - timedelta(days=1):
                rows += fetch_outages(zone, now - timedelta(days=1), now + timedelta(days=OUTAGE_FUTURE_DAYS))
                db.set_state(full_key, oldest=now, info="next days re-read")
            n = upsert_outages(rows)
            if n or not state:
                outage_series(zone, now)
            db.set_state(key, oldest=now, info=f"{len(rows)} reports checked, {n} new or changed")
            total += n
        except Exception as e:
            errors.append(f"{zone}: {e}")
    return total, errors


def backfill_outages(stop: threading.Event) -> tuple[int, list[str]]:
    """Every report overlapping the next OUTAGE_FUTURE_DAYS and the last OUTAGE_BACKFILL_DAYS, in 30-day windows from
    the newest back. Zones take turns, so every zone's current picture is complete early."""
    if not enabled():
        return 0, []
    total, errors = 0, []
    failed: set[str] = set()
    while not stop.is_set():
        progressed = False
        for zone in config.OUTAGE_ZONES:
            if stop.is_set() or zone in failed:
                continue
            key = f"backfill:entsoe:outages:{zone}"
            now = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            top, target = now + timedelta(days=OUTAGE_FUTURE_DAYS), now - timedelta(days=config.OUTAGE_BACKFILL_DAYS)
            state = db.get_state(key)
            if state and state["done"]:
                continue
            oldest = min(state["oldest"], top) if state and state["oldest"] else top
            if oldest <= target:
                db.set_state(key, oldest=oldest, target=target, done=True, info="complete")
                continue
            a = max(target, oldest - timedelta(days=30))
            try:
                rows = fetch_outages(zone, a, oldest)
                n = upsert_outages(rows)
                outage_series(zone)
            except Exception as e:
                errors.append(f"{zone}: {e}")
                failed.add(zone)   # retried at the next run (every 6 h)
                continue
            total += n
            progressed = True
            db.set_state(key, oldest=a, target=target, done=a <= target, info=f"{a:%Y-%m-%d}: {len(rows)} reports, {n} new")
            time.sleep(2)
        if not progressed:
            break
    return total, errors


# ---------------------------------------------------------------- neighbour generation (A75)

GEN_GROUPS = {"nuclear": {"B14"}, "gas": {"B04"}, "hard-coal": {"B05"}, "lignite": {"B02"}, "wind": {"B18", "B19"},
              "solar": {"B16"}, "hydro": {"B10", "B11", "B12"}, "biomass": {"B01"}}


def parse_generation(xml: bytes, zone: str) -> list[tuple]:
    """Actual generation per production type -> hourly averages per fuel group and in total (MW)."""
    root = ET.fromstring(xml)
    if _local(root.tag) == "Acknowledgement_MarketDocument":
        return []
    vals: dict[str, dict[datetime, float]] = {}
    for ts in root:
        if _local(ts.tag) != "TimeSeries":
            continue
        # Generation is reported with inBiddingZone; outBiddingZone series are consumption (pumping, storage charging).
        if not any(_local(c.tag) == "inBiddingZone_Domain.mRID" for c in ts):
            continue
        psr = None
        for c in ts:
            if _local(c.tag) == "MktPSRType":
                psr = _text(c, "psrType")
        if not psr:
            continue
        for period in ts:
            if _local(period.tag) != "Period":
                continue
            p_start = p_end = None
            res = 60
            pts: dict[int, float] = {}
            for el in period:
                name = _local(el.tag)
                if name == "timeInterval":
                    p_start, p_end = _ts(_text(el, "start")), _ts(_text(el, "end"))
                elif name == "resolution":
                    res = _minutes(el.text)
                elif name == "Point":
                    pos, q = _text(el, "position"), _text(el, "quantity")
                    if pos and q:
                        pts[int(pos)] = float(q)
            if not p_start or not p_end or not pts:
                continue
            # Curve type A03 leaves out points equal to the previous one: carry values forward to the end of the period.
            n_pos = int((p_end - p_start).total_seconds() // (res * 60))
            value = None
            series = vals.setdefault(psr, {})
            for pos in range(1, n_pos + 1):
                value = pts.get(pos, value)
                if value is not None:
                    series[p_start + timedelta(minutes=res * (pos - 1))] = value
    if not vals:
        return []
    groups = {g: psrs & vals.keys() for g, psrs in GEN_GROUPS.items()}
    groups = {g: p for g, p in groups.items() if p}
    groups["total"] = set(vals)
    out = []
    z = zone.lower()
    for g, psrs in groups.items():
        steps: dict[datetime, float] = {}
        for psr in psrs:
            for t, v in vals[psr].items():
                steps[t] = steps.get(t, 0.0) + v
        hours: dict[datetime, list[float]] = {}
        for t, v in steps.items():
            hours.setdefault(_hour(t), []).append(v)
        out.extend((f"{z}.gen.{g}", h, round(sum(v) / len(v), 1), None) for h, v in sorted(hours.items()))
    return out


def fetch_generation(zone: str, start: datetime, end: datetime) -> list[tuple]:
    content = _get(documentType="A75", processType="A16", in_Domain=ZONES[zone], periodStart=_fmt(start), periodEnd=_fmt(end))
    reason = _ack(content)
    if reason is not None:
        if _no_data(reason):
            return []
        raise http.FetchError(f"ENTSO-E A75 {zone}: {reason[:200]}")
    return parse_generation(content, zone)


def sync_generation() -> tuple[int, list[str]]:
    if not enabled():
        return 0, []
    now = datetime.now(UTC)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=2)
    total, errors = 0, []
    for zone in config.GEN_ZONES:
        try:
            total += db.upsert_observations(fetch_generation(zone, start, _hour(now) + timedelta(hours=1)))
        except Exception as e:
            errors.append(f"{zone}: {e}")
    return total, errors


def backfill_generation(stop: threading.Event) -> tuple[int, list[str]]:
    if not enabled():
        return 0, []
    total, errors = 0, []
    for zone in config.GEN_ZONES:
        key = f"backfill:entsoe:a75:{zone}"
        target = config.BACKFILL_START
        top = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=2)
        while not stop.is_set():
            state = db.get_state(key)
            if state and state["done"]:
                break
            oldest = state["oldest"] if state and state["oldest"] else top
            if oldest <= target:
                db.set_state(key, oldest=oldest, target=target, done=True, info="complete")
                break
            a = max(target, oldest - timedelta(days=31))
            try:
                n = db.upsert_observations(fetch_generation(zone, a, oldest))
            except Exception as e:
                errors.append(f"{zone}: {e}")
                break
            total += n
            db.set_state(key, oldest=a, target=target, done=a <= target, info=f"{a:%Y-%m-%d}: {n} rows")
            time.sleep(2)
    return total, errors
