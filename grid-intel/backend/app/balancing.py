"""Balancing calculations for a control-room view, from public data only. No ML, no LLM.

What is measured and what is estimated (each series' description in catalog.py says the same):
  measured   Elia's 1-minute SI, ACE, aFRR and IGCC (ods169), 15-minute SI, price, MIP, MDP, α (ods134/ods162), load,
             wind and solar with their forecasts; aFRR / mFRR energy offered per quarter-hour (ENTSO-E A24).
  derived    partial NRV (aFRR + IGCC), the regulation that explains the rest of ACE − SI, forecast errors, typical values
             for the weekday and time. Arithmetic on the measured values.
  estimated  the 15-minute SI projection, reserve margins, the mFRR advisory and the in-quarter price estimate.

Sign convention as Elia: SI and ACE negative = system short (needs upward regulation). Elia defines SI = ACE − NRV;
on the 1-minute data since 7 Dec 2026 this fits better than any other combination (checked when this was written).

Two collector jobs:
  run_minute()   every minute, after the 1-minute Elia pull: NRV, projection, reserves, mFRR advisory
  run_quarter()  every 5 minutes: price estimate, forecast error, typical day
The first run of each reaches back further (history for the charts and the anomaly rules); later runs only the recent
hours. Only changed values are written (db.upsert_observations).
"""
from __future__ import annotations

import logging
import statistics
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db

log = logging.getLogger(__name__)
UTC = timezone.utc
BRUSSELS = ZoneInfo("Europe/Brussels")
MIN = timedelta(minutes=1)
QH = timedelta(minutes=15)

SI1, ACE1 = "be.imbalance.si_1m", "be.imbalance.ace_1m"
AFRR_UP, AFRR_DOWN = "be.balancing.afrr_up_1m", "be.balancing.afrr_down_1m"
IGCC_UP, IGCC_DOWN = "be.balancing.igcc_up_1m", "be.balancing.igcc_down_1m"
OFFERED = {(p, d): f"be.reserve.{p}_offered_{d}" for p in ("afrr", "mfrr") for d in ("up", "down")}
SI, PRICE, MIP, MDP, ALPHA = ("be.imbalance.si", "be.imbalance.price", "be.imbalance.mip", "be.imbalance.mdp",
                              "be.imbalance.alpha")
FORECASTS = {"load": ("be.load.measured", "be.load.forecast_da"),
             "wind": ("be.wind.measured", "be.wind.forecast_da"),
             "solar": ("be.solar.measured", "be.solar.forecast_da")}
TYPICAL = {"si": (SI, 50.0), "price": (PRICE, 10.0)}   # series, smallest p10–p90 width used for the score

PROJECTION_MIN = 15        # minutes of 1-minute SI averaged for the projection; also the mFRR lead time
# mFRR advisable when the projected need exceeds this multiple of the aFRR offered in that direction. Backtest 7-10 Dec
# 2026, against regulation not explained by aFRR + IGCC (> 150 MW in the next 15 min, mostly mFRR): 1.25x gave 74%
# precision and 51% recall, about 2 episodes a day; "aFRR ≥ 90% in use" as a trigger lowered precision to 56%.
AFRR_SHORT = 1.25
OFFER_CARRY = timedelta(hours=1)   # use the last quarter-hour's offer when the current one is not published yet
TYPICAL_WEEKS = 8
ALPHA_BAND = 100.0         # MW bands of |SI| for the α lookup
ALPHA_DAYS = 365

Series = dict[datetime, float]
DERIVED = None            # arithmetic on measured values: no quality flag of its own ("estimate" marks estimates)
_minute_done = False
_quarter_done = False


# ---------------------------------------------------------------- data access

def load(ids: list[str], start: datetime, end: datetime) -> dict[str, Series]:
    out: dict[str, Series] = {i: {} for i in ids}
    with db.pool.connection() as conn:
        for sid, ts, v in conn.execute(
                "SELECT series_id, ts, value FROM observations WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s "
                "AND value IS NOT NULL", (ids, start, end)):
            out[sid][ts] = float(v)
    return out


def _floor_qh(ts: datetime) -> datetime:
    return ts.replace(minute=ts.minute - ts.minute % 15, second=0, microsecond=0)


def _r(v: float, nd: int = 1) -> float:
    return round(v, nd)


# ---------------------------------------------------------------- 1-minute: NRV, projection, reserves, mFRR

def projection(points: list[tuple[datetime, float]]) -> float | None:
    """SI expected 15 minutes ahead: the mean of the last 15 minutes. None with fewer than two thirds of the window.
    Backtest on the 1-minute data of 7-10 Dec 2026 (error against the SI actually seen 15 minutes later):
    15-minute mean 127 MW, last value 138 MW, linear trend extended 250 MW. Trends do not last 15 minutes."""
    if len(points) < PROJECTION_MIN * 2 // 3:
        return None
    return sum(v for _, v in points) / len(points)


def _offer(series: Series, ts: datetime) -> float | None:
    q = _floor_qh(ts)
    t = q
    while t >= q - OFFER_CARRY:
        if t in series:
            return series[t]
        t -= QH
    return None


@dataclass
class Reserves:
    margin_up: float | None
    margin_down: float | None
    left_up_pct: float | None
    left_down_pct: float | None
    use_up_pct: float | None
    use_down_pct: float | None
    advice: int | None


def reserves(si_proj: float | None, afrr_up: float, afrr_down: float,
             off_afrr_up: float | None, off_afrr_down: float | None,
             off_mfrr_up: float | None, off_mfrr_down: float | None) -> Reserves:
    """Margins after the projected need, aFRR use, and the mFRR advisory (+1 up, −1 down, 0 none).
    Need up = −SI when short, need down = SI when long (SI is the imbalance before regulation: SI = ACE − NRV)."""
    use_up = 100 * afrr_up / off_afrr_up if off_afrr_up else None
    use_down = 100 * afrr_down / off_afrr_down if off_afrr_down else None
    margin_up = margin_down = left_up = left_down = advice = None
    if si_proj is not None:
        need_up, need_down = max(0.0, -si_proj), max(0.0, si_proj)
        if off_afrr_up is not None and off_mfrr_up is not None and off_afrr_up + off_mfrr_up > 0:
            total = off_afrr_up + off_mfrr_up
            margin_up, left_up = total - need_up, 100 * (total - need_up) / total
        if off_afrr_down is not None and off_mfrr_down is not None and off_afrr_down + off_mfrr_down > 0:
            total = off_afrr_down + off_mfrr_down
            margin_down, left_down = total - need_down, 100 * (total - need_down) / total
        up = off_afrr_up is not None and need_up > AFRR_SHORT * off_afrr_up
        down = off_afrr_down is not None and need_down > AFRR_SHORT * off_afrr_down
        if off_afrr_up is not None or off_afrr_down is not None:
            advice = (1 if need_up >= need_down else -1) if up and down else 1 if up else -1 if down else 0
    return Reserves(margin_up, margin_down, left_up, left_down, use_up, use_down, advice)


def minute_rows(d: dict[str, Series], start: datetime) -> list[tuple]:
    """Rows for every minute >= start that has Elia's full 1-minute record."""
    rows: list[tuple] = []
    si_ts = sorted(d[SI1])
    for i, ts in enumerate(si_ts):
        if ts < start:
            continue
        vals = [d[s].get(ts) for s in (SI1, ACE1, AFRR_UP, AFRR_DOWN, IGCC_UP, IGCC_DOWN)]
        if any(v is None for v in vals):
            continue
        si, ace, au, ad, iu, idn = vals
        nrv = au - ad + iu - idn
        rows += [("be.calc.nrv_partial_1m", ts, _r(nrv), DERIVED),
                 ("be.calc.nrv_other_1m", ts, _r((ace - si) - nrv), DERIVED)]
        j = bisect_left(si_ts, ts - (PROJECTION_MIN - 1) * MIN)
        proj = projection([(t, d[SI1][t]) for t in si_ts[j:i + 1]])
        if proj is not None:
            rows.append(("be.calc.si_proj15_1m", ts, _r(proj), "estimate"))
        off = {k: _offer(d[sid], ts) for k, sid in OFFERED.items()}
        res = reserves(proj, au, ad, off["afrr", "up"], off["afrr", "down"], off["mfrr", "up"], off["mfrr", "down"])
        for sid, v, q in (("be.calc.afrr_use_up_pct_1m", res.use_up_pct, DERIVED),
                          ("be.calc.afrr_use_down_pct_1m", res.use_down_pct, DERIVED),
                          ("be.calc.reserve_margin_up_1m", res.margin_up, "estimate"),
                          ("be.calc.reserve_margin_down_1m", res.margin_down, "estimate"),
                          ("be.calc.reserve_left_up_pct_1m", res.left_up_pct, "estimate"),
                          ("be.calc.reserve_left_down_pct_1m", res.left_down_pct, "estimate"),
                          ("be.calc.mfrr_advice_1m", res.advice, "estimate")):
            if v is not None:
                rows.append((sid, ts, _r(v), q))
    return rows


def run_minute() -> tuple[int, list[str]]:
    """Collector job. First run: the whole 1-minute history (it only exists since the collector started)."""
    global _minute_done
    now = datetime.now(UTC)
    start = now - (timedelta(days=60) if not _minute_done else timedelta(hours=3))
    ids = [SI1, ACE1, AFRR_UP, AFRR_DOWN, IGCC_UP, IGCC_DOWN, *OFFERED.values()]
    d = load(ids, start - timedelta(minutes=PROJECTION_MIN) - OFFER_CARRY, now + timedelta(days=1))
    n = db.upsert_observations(minute_rows(d, start))
    # Keep the long window until the offered bids (another job, ENTSO-E) are in, so the reserve history is filled too.
    _minute_done = all(d[sid] for sid in OFFERED.values())
    return n, []


# ---------------------------------------------------------------- 15-minute: price estimate

def alpha_table(si: Series, alpha: Series) -> dict[int, float]:
    """Median α per band of x = (|SI| + |SI of the previous quarter-hour|) / 2, as Elia applied it."""
    bands: dict[int, list[float]] = defaultdict(list)
    for ts, a in alpha.items():
        s, p = si.get(ts), si.get(ts - QH)
        if s is not None and p is not None:
            bands[int((abs(s) + abs(p)) / 2 // ALPHA_BAND)].append(a)
    return {b: statistics.median(v) for b, v in bands.items() if len(v) >= 5}


def alpha_for(table: dict[int, float], x: float) -> float:
    if not table:
        return 0.0
    b = int(x // ALPHA_BAND)
    if b in table:
        return table[b]
    return table[min(table, key=lambda k: abs(k - b))]


def price_estimate(si_q: float, si_prev: float | None, mip_prev: float, mdp_prev: float, table: dict[int, float]) -> float:
    """Elia's single imbalance price (MIP + α short, MDP − α long), with the previous quarter-hour's MIP / MDP."""
    a = alpha_for(table, (abs(si_q) + abs(si_prev if si_prev is not None else si_q)) / 2)
    return mip_prev + a if si_q < 0 else mdp_prev - a


def price_rows(d: dict[str, Series], si_1m: Series, table: dict[int, float], start: datetime, end: datetime) -> list[tuple]:
    by_q: dict[datetime, list[float]] = defaultdict(list)
    for ts, v in si_1m.items():
        by_q[_floor_qh(ts)].append(v)
    rows = []
    q = _floor_qh(start)
    while q < end:
        live = by_q.get(q, [])
        si_q = sum(live) / len(live) if len(live) >= 5 else d[SI].get(q)
        prev = q - QH
        mip, mdp = d[MIP].get(prev), d[MDP].get(prev)
        if si_q is not None and mip is not None and mdp is not None:
            si_prev = d[SI].get(prev)
            rows.append(("be.calc.imb_price_est", q, _r(price_estimate(si_q, si_prev, mip, mdp, table), 2), "estimate"))
        q += QH
    return rows


# ---------------------------------------------------------------- 15-minute: forecast error

def forecast_rows(kind: str, measured: Series, forecast: Series, start: datetime) -> list[tuple]:
    """Rolling mean absolute error and bias of measured − day-ahead forecast (24 h, and 7 days for the MAE)."""
    err = sorted((ts, measured[ts] - forecast[ts]) for ts in measured if ts in forecast)
    ts_list = [t for t, _ in err]
    cum, cum_abs = [0.0], [0.0]          # prefix sums: window means in O(1)
    for _, e in err:
        cum.append(cum[-1] + e)
        cum_abs.append(cum_abs[-1] + abs(e))
    rows = []
    for i, (ts, _) in enumerate(err):
        if ts < start:
            continue
        for label, span, need in (("24h", timedelta(hours=24), 48), ("7d", timedelta(days=7), 336)):
            j = bisect_left(ts_list, ts - span + timedelta(seconds=1))
            n = i + 1 - j
            if n < need:
                continue
            rows.append((f"be.calc.fc_err.{kind}.mae_{label}", ts, _r((cum_abs[i + 1] - cum_abs[j]) / n), DERIVED))
            if label == "24h":
                rows.append((f"be.calc.fc_err.{kind}.bias_24h", ts, _r((cum[i + 1] - cum[j]) / n), DERIVED))
    return rows


# ---------------------------------------------------------------- 15-minute: typical for this weekday and time

def _slot(ts: datetime) -> tuple[int, int]:
    loc = ts.astimezone(BRUSSELS)
    return loc.weekday(), loc.hour * 4 + loc.minute // 15


def typical_rows(kind: str, series: Series, start: datetime, min_width: float) -> list[tuple]:
    """p10 / p50 / p90 of the same weekday and quarter-hour ± 1 (Brussels time) over the previous 8 weeks, and the
    score (value − p50) / (p90 − p10). Needs at least 12 of the 24 possible values."""
    by_slot: dict[tuple[int, int], list[tuple[datetime, float]]] = defaultdict(list)
    for ts in sorted(series):
        by_slot[_slot(ts)].append((ts, series[ts]))
    rows = []
    for ts, v in series.items():
        if ts < start:
            continue
        wd, qh = _slot(ts)
        lo, sample = ts - timedelta(weeks=TYPICAL_WEEKS, hours=1), []
        for dq in (-1, 0, 1):
            k = qh + dq
            w = wd + (-1 if k < 0 else 1 if k > 95 else 0)
            for t, x in by_slot.get((w % 7, k % 96), []):
                if lo <= t < ts - timedelta(hours=1):
                    sample.append(x)
        if len(sample) < 12:
            continue
        p10, p50, p90 = (statistics.quantiles(sample, n=10, method="inclusive")[i] for i in (0, 4, 8))
        score = (v - p50) / max(p90 - p10, min_width)
        rows += [(f"be.calc.typical.{kind}.p10", ts, _r(p10), DERIVED),
                 (f"be.calc.typical.{kind}.p50", ts, _r(p50), DERIVED),
                 (f"be.calc.typical.{kind}.p90", ts, _r(p90), DERIVED),
                 (f"be.calc.typical.{kind}.score", ts, _r(score, 2), DERIVED)]
    return rows


def run_quarter() -> tuple[int, list[str]]:
    """Collector job. First run: 120 days back (charts, the backtest, the anomaly rules); later runs the last 2 days."""
    global _quarter_done
    now = datetime.now(UTC)
    start = now - (timedelta(days=120) if not _quarter_done else timedelta(days=2))
    total, errors = 0, []
    try:
        hist = load([SI, ALPHA], now - timedelta(days=ALPHA_DAYS), now)
        table = alpha_table(hist[SI], hist[ALPHA])
        d = load([SI, MIP, MDP], start - QH, now + timedelta(hours=1))
        si_1m = load([SI1], start, now + timedelta(hours=1))[SI1]
        total += db.upsert_observations(price_rows(d, si_1m, table, start, now + QH))
    except Exception as e:
        log.exception("price estimate failed")
        errors.append(f"price estimate: {e}")
    for kind, (m, f) in FORECASTS.items():
        try:
            d = load([m, f], start - timedelta(days=7), now)
            total += db.upsert_observations(forecast_rows(kind, d[m], d[f], start))
        except Exception as e:
            log.exception("forecast error %s failed", kind)
            errors.append(f"forecast error {kind}: {e}")
    for kind, (sid, width) in TYPICAL.items():
        try:
            s = load([sid], start - timedelta(weeks=TYPICAL_WEEKS, days=1), now + timedelta(hours=1))[sid]
            total += db.upsert_observations(typical_rows(kind, s, start, width))
        except Exception as e:
            log.exception("typical %s failed", kind)
            errors.append(f"typical {kind}: {e}")
    if not errors:
        _quarter_done = True
    return total, errors
