"""Rule-based anomaly detection (no ML, no LLM).

Each rule flags points; consecutive flagged points become one event (an "episode") with a
start, end and peak. Re-running a rule updates overlapping events instead of duplicating
them, and removes events whose data was revised away.
"""
from __future__ import annotations

import logging
import statistics
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from psycopg.rows import dict_row

from . import config, db

log = logging.getLogger(__name__)
UTC = timezone.utc


@dataclass
class Point:
    ts: datetime
    value: float
    quality: str | None = None


@dataclass
class Rule:
    id: str
    series_id: str
    label: str
    threshold: float
    unit: str
    flag: Callable[[float], bool]
    severity: Callable[[float], str]
    title: Callable[[float], str]
    gap: timedelta = timedelta(minutes=30)
    minus_series: str | None = None   # rule runs on series_id - minus_series
    relative_median_days: int = 0     # rule runs on value / trailing median


def _eur(v: float) -> str:
    return f"€{v:,.0f}/MWh" if v >= 0 else f"−€{abs(v):,.0f}/MWh"


def _mw(v: float) -> str:
    return f"{v:,.0f} MW" if v >= 0 else f"−{abs(v):,.0f} MW"


def _tier(v: float, serious: float, critical: float) -> str:
    v = abs(v)
    return "critical" if v >= critical else "serious" if v >= serious else "warning"


def rules() -> list[Rule]:
    imb, si, da = config.IMBALANCE_PRICE_ABS, config.SYSTEM_IMBALANCE_ABS, config.DA_PRICE_HIGH
    return [
        Rule("imbalance_price_extreme", "be.imbalance.price", "Imbalance price beyond ±threshold", imb, "€/MWh",
             flag=lambda v: abs(v) >= imb,
             severity=lambda v: _tier(v, imb, imb * 2),
             title=lambda v: f"Imbalance price {'spike' if v > 0 else 'dip'}: {_eur(v)}"),
        Rule("system_imbalance_large", "be.imbalance.si", "System imbalance beyond ±threshold", si, "MW",
             flag=lambda v: abs(v) >= si,
             severity=lambda v: _tier(v, si * 1.25, si * 1.75),
             title=lambda v: f"Large system imbalance: {_mw(v)} ({'short' if v < 0 else 'long'})"),
        Rule("da_price_negative", "be.price.da", "Negative day-ahead price", 0, "€/MWh",
             flag=lambda v: v < 0,
             severity=lambda v: "serious" if v <= -100 else "warning",
             title=lambda v: f"Negative day-ahead price: {_eur(v)}", gap=timedelta(hours=2)),
        Rule("da_price_high", "be.price.da", "Day-ahead price above threshold", da, "€/MWh",
             flag=lambda v: v >= da,
             severity=lambda v: _tier(v, da * 1.5, da * 2.5),
             title=lambda v: f"High day-ahead price: {_eur(v)}", gap=timedelta(hours=2)),
        Rule("da_price_jump", "be.price.da", "Day-ahead price vs trailing 30-day median", config.DA_PRICE_FACTOR, "× median",
             relative_median_days=30,
             flag=lambda r: r >= config.DA_PRICE_FACTOR,
             severity=lambda r: "serious" if r >= config.DA_PRICE_FACTOR * 1.5 else "warning",
             title=lambda r: f"Day-ahead price {r:.1f}× its 30-day median", gap=timedelta(hours=2)),
        Rule("wind_forecast_miss", "be.wind.measured", "Wind measured vs day-ahead forecast", config.WIND_FORECAST_MISS, "MW",
             minus_series="be.wind.forecast_da",
             flag=lambda v: abs(v) >= config.WIND_FORECAST_MISS,
             severity=lambda v: _tier(v, config.WIND_FORECAST_MISS * 1.5, config.WIND_FORECAST_MISS * 2),
             title=lambda v: f"Wind {_mw(abs(v))} {'above' if v > 0 else 'below'} day-ahead forecast", gap=timedelta(hours=1)),
        Rule("solar_forecast_miss", "be.solar.measured", "Solar measured vs day-ahead forecast", config.SOLAR_FORECAST_MISS, "MW",
             minus_series="be.solar.forecast_da",
             flag=lambda v: abs(v) >= config.SOLAR_FORECAST_MISS,
             severity=lambda v: _tier(v, config.SOLAR_FORECAST_MISS * 1.5, config.SOLAR_FORECAST_MISS * 2),
             title=lambda v: f"Solar {_mw(abs(v))} {'above' if v > 0 else 'below'} day-ahead forecast", gap=timedelta(hours=1)),
        Rule("load_forecast_miss", "be.load.measured", "Load measured vs day-ahead forecast", config.LOAD_FORECAST_MISS, "MW",
             minus_series="be.load.forecast_da",
             flag=lambda v: abs(v) >= config.LOAD_FORECAST_MISS,
             severity=lambda v: _tier(v, config.LOAD_FORECAST_MISS * 1.5, config.LOAD_FORECAST_MISS * 2),
             title=lambda v: f"Load {_mw(abs(v))} {'above' if v > 0 else 'below'} day-ahead forecast", gap=timedelta(hours=1)),
        Rule("fcr_price_jump", "fcr.be.price", "FCR price vs trailing 30-day median", config.FCR_PRICE_FACTOR, "× median",
             relative_median_days=30,
             flag=lambda r: r >= config.FCR_PRICE_FACTOR,
             severity=lambda r: "serious" if r >= config.FCR_PRICE_FACTOR * 2 else "warning",
             title=lambda r: f"FCR capacity price {r:.1f}× its 30-day median", gap=timedelta(hours=4)),
        # Needs ENTSOE_TOKEN: hourly capacity that Belgian plants report unavailable through unplanned outages.
        Rule("forced_outage", "be.outage.forced", "Unplanned outages in Belgium above threshold", config.FORCED_OUTAGE_MW, "MW",
             flag=lambda v: v >= config.FORCED_OUTAGE_MW,
             severity=lambda v: _tier(v, config.FORCED_OUTAGE_MW * 2, config.FORCED_OUTAGE_MW * 3.5),
             title=lambda v: f"Unplanned outages in Belgium: {_mw(v)} unavailable", gap=timedelta(hours=6)),
        # Balancing calculations (app/balancing.py; estimates from public data, see catalog descriptions)
        *[Rule(f"reserve_low_{d}", f"be.calc.reserve_left_{d}_pct_1m",
               f"{word.capitalize()} reserves left after the projected imbalance below threshold", config.RESERVE_LOW_PCT, "%",
               flag=lambda v: v < config.RESERVE_LOW_PCT,
               severity=lambda v: "critical" if v < 0 else "serious" if v < config.RESERVE_LOW_PCT / 2 else "warning",
               title=lambda v, word=word: (f"{word.capitalize()} reserves cannot cover the projected imbalance ({v:.0f}%)"
                                           if v < 0 else f"{word.capitalize()} reserves low: {v:.0f}% left after the "
                                           "projected imbalance"),
               gap=timedelta(minutes=15))
          for d, word in (("up", "upward"), ("down", "downward"))],
        Rule("mfrr_advice", "be.calc.mfrr_advice_1m", "mFRR advisable: projected need beyond 1.25× the aFRR offered", 1,
             "flag", flag=lambda v: v != 0, severity=lambda v: "serious",
             title=lambda v: f"mFRR advisable ({'upward' if v > 0 else 'downward'}): aFRR projected to run short "
                             "within 15 min", gap=timedelta(minutes=15)),
        *[Rule(f"{k}_unusual_for_time", f"be.calc.typical.{k}.score", f"{label} unusual for this weekday and time",
               config.TYPICAL_SCORE, "× typical range",
               flag=lambda v: abs(v) >= config.TYPICAL_SCORE,
               severity=lambda v: _tier(v, config.TYPICAL_SCORE * 2, config.TYPICAL_SCORE * 4),
               title=lambda v, label=label: f"{label} unusual for this weekday and time: "
                                            f"{abs(v):.1f}× the usual range {'above' if v > 0 else 'below'} the median",
               gap=timedelta(minutes=45))
          for k, label in (("si", "System imbalance"), ("price", "Imbalance price"))],
    ]


# ---------------------------------------------------------------- data access

def _points(rule: Rule, start: datetime, end: datetime) -> list[Point]:
    with db.pool.connection() as conn:
        with conn.cursor() as cur:
            if rule.minus_series:
                cur.execute(
                    """SELECT a.ts, a.value - b.value, a.quality FROM observations a
                       JOIN observations b ON b.series_id = %s AND b.ts = a.ts
                       WHERE a.series_id = %s AND a.ts >= %s AND a.ts < %s
                         AND a.value IS NOT NULL AND b.value IS NOT NULL ORDER BY a.ts""",
                    (rule.minus_series, rule.series_id, start, end))
            else:
                lookback = timedelta(days=rule.relative_median_days)
                cur.execute(
                    """SELECT ts, value, quality FROM observations
                       WHERE series_id = %s AND ts >= %s AND ts < %s AND value IS NOT NULL ORDER BY ts""",
                    (rule.series_id, start - lookback, end))
            return [Point(ts, float(v), q) for ts, v, q in cur.fetchall()]


def _relative(points: list[Point], days: int, start: datetime) -> list[tuple[Point, float]]:
    """(point, value / baseline) for points >= start, where the baseline is the median of the
    `days` calendar days before the point's day (UTC). Days with too little history are skipped."""
    by_day: dict = {}
    for p in points:
        by_day.setdefault(p.ts.date(), []).append(p.value)
    day_list = sorted(by_day)
    baseline: dict = {}
    for i, d in enumerate(day_list):
        j = bisect_left(day_list, d - timedelta(days=days))
        window = [v for dd in day_list[j:i] for v in by_day[dd]]
        if len(window) >= days * 2:
            med = statistics.median(window)
            if med > 0:
                baseline[d] = med
    return [(p, p.value / baseline[p.ts.date()]) for p in points if p.ts >= start and p.ts.date() in baseline]


def _episodes(flagged: list[tuple[Point, float]], gap: timedelta) -> list[list[tuple[Point, float]]]:
    eps: list[list[tuple[Point, float]]] = []
    for item in flagged:
        if eps and item[0].ts - eps[-1][-1][0].ts <= gap:
            eps[-1].append(item)
        else:
            eps.append([item])
    return eps


# ---------------------------------------------------------------- run

def _existing(rule: Rule, start: datetime, end: datetime) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT id, ts_start, ts_end FROM events WHERE rule = %s AND ts_end >= %s AND ts_start < %s",
                        (rule.id, start - rule.gap, end + rule.gap))
            return cur.fetchall()


def run_rule(rule: Rule, start: datetime, end: datetime) -> int:
    existing = _existing(rule, start, end)
    # An event that began before the window is rescanned from its own start, so it is not truncated.
    start = min([start] + [e["ts_start"] for e in existing])
    pts = _points(rule, start, end)
    if rule.relative_median_days:
        scored = _relative(pts, rule.relative_median_days, start)
    else:
        scored = [(p, p.value) for p in pts]
    flagged = [(p, s) for p, s in scored if rule.flag(s)]
    episodes = _episodes(flagged, rule.gap)

    with db.pool.connection() as conn:
        with conn.cursor() as cur:
            matched: set[int] = set()
            changed = 0
            for ep in episodes:
                peak_p, peak_s = max(ep, key=lambda x: abs(x[1]))
                ts_start, ts_end = ep[0][0].ts, ep[-1][0].ts
                detail = (f"{len(ep)} flagged point(s). Peak {peak_s:,.1f} {rule.unit} at {peak_p.ts:%Y-%m-%d %H:%M} UTC"
                          f" (series value {peak_p.value:,.1f}). Rule: {rule.label} ({rule.threshold:g} {rule.unit}).")
                if peak_p.quality and peak_p.quality.lower() not in ("validated",):
                    detail += f" Peak data quality: {peak_p.quality}; the value may still be revised."
                values = dict(rule=rule.id, series_id=rule.series_id, severity=rule.severity(peak_s),
                              title=rule.title(peak_s), detail=detail, ts_start=ts_start, ts_end=ts_end,
                              peak_ts=peak_p.ts, peak_value=peak_s, threshold=rule.threshold, n_points=len(ep),
                              peak_quality=peak_p.quality)
                hit = next((e for e in existing if e["id"] not in matched
                            and e["ts_start"] <= ts_end + rule.gap and e["ts_end"] >= ts_start - rule.gap), None)
                if hit:
                    matched.add(hit["id"])
                    cur.execute(
                        """UPDATE events SET severity=%(severity)s, title=%(title)s, detail=%(detail)s,
                               ts_start=%(ts_start)s, ts_end=%(ts_end)s, peak_ts=%(peak_ts)s, peak_value=%(peak_value)s,
                               threshold=%(threshold)s, n_points=%(n_points)s, peak_quality=%(peak_quality)s, updated_at=now()
                           WHERE id=%(id)s AND (ts_end IS DISTINCT FROM %(ts_end)s OR peak_value IS DISTINCT FROM %(peak_value)s
                               OR ts_start IS DISTINCT FROM %(ts_start)s OR peak_quality IS DISTINCT FROM %(peak_quality)s
                               OR threshold IS DISTINCT FROM %(threshold)s OR title IS DISTINCT FROM %(title)s)""",
                        {**values, "id": hit["id"]})
                    changed += cur.rowcount
                else:
                    cur.execute(
                        """INSERT INTO events (rule, series_id, severity, title, detail, ts_start, ts_end, peak_ts,
                               peak_value, threshold, n_points, peak_quality)
                           VALUES (%(rule)s, %(series_id)s, %(severity)s, %(title)s, %(detail)s, %(ts_start)s, %(ts_end)s,
                               %(peak_ts)s, %(peak_value)s, %(threshold)s, %(n_points)s, %(peak_quality)s)""", values)
                    changed += 1
            # Events fully inside the scanned window that no longer match (data revised): remove.
            stale = [e["id"] for e in existing if e["id"] not in matched
                     and e["ts_start"] >= start + rule.gap and e["ts_end"] < end - rule.gap]
            if stale:
                cur.execute("DELETE FROM events WHERE id = ANY(%s)", (stale,))
                changed += len(stale)
    return changed


def run(full: bool = False) -> tuple[int, list[str]]:
    now = datetime.now(UTC)
    start = datetime(2000, 1, 1, tzinfo=UTC) if full else now - timedelta(days=3)
    end = now + timedelta(days=2)
    total, errors = 0, []
    for rule in rules():
        try:
            total += run_rule(rule, start, end)
        except Exception as e:
            log.exception("rule %s failed", rule.id)
            errors.append(f"{rule.id}: {e}")
    return total, errors
