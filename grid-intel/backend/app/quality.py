"""Data quality of the live measurements: missing, frozen or out-of-range values. No ML, no LLM.

Writes events (rules dq_missing, dq_frozen, dq_range) like the anomaly rules, so they appear in the event list, in the
alert feed and in market-radar. An open problem keeps one event that grows (ts_end moves on); when it is solved the
event stays as history. ICCP link status is Elia-internal and not published, so it is not checked here.

Limits are generous on purpose: a usual publication delay (1-minute data ~2 min, 15-minute imbalance ~20 min, wind
~35 min, load ~50 min, measured 10 Dec 2026) must never raise an alert.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from psycopg.rows import dict_row

from . import db

log = logging.getLogger(__name__)
UTC = timezone.utc
WINDOW = timedelta(hours=6)
REOPEN = timedelta(minutes=30)     # a problem seen again within this time continues the same event


@dataclass(frozen=True)
class Check:
    series_id: str
    label: str
    unit: str
    late_after: timedelta           # no value newer than this: missing
    lo: float                       # physically plausible range
    hi: float
    frozen_points: int | None       # this many identical consecutive non-zero values: frozen (None = not checked)


CHECKS = [
    Check("be.imbalance.si_1m", "System imbalance (1 min)", "MW", timedelta(minutes=10), -4000, 4000, 15),
    Check("be.imbalance.ace_1m", "Area control error (1 min)", "MW", timedelta(minutes=10), -4000, 4000, 15),
    Check("be.balancing.afrr_up_1m", "aFRR activated, upward", "MW", timedelta(minutes=10), 0, 2000, 30),
    Check("be.balancing.afrr_down_1m", "aFRR activated, downward", "MW", timedelta(minutes=10), 0, 2000, 30),
    Check("be.balancing.igcc_up_1m", "IGCC volume, upward", "MW", timedelta(minutes=10), 0, 3000, 30),
    Check("be.balancing.igcc_down_1m", "IGCC volume, downward", "MW", timedelta(minutes=10), 0, 3000, 30),
    Check("be.imbalance.si", "System imbalance (15 min)", "MW", timedelta(minutes=50), -4000, 4000, 6),
    Check("be.imbalance.price", "Imbalance price", "€/MWh", timedelta(minutes=50), -15000, 15000, None),
    Check("be.load.measured", "Total load, measured", "MW", timedelta(hours=2), 3000, 20000, 6),
    Check("be.wind.measured", "Wind, measured", "MW", timedelta(hours=2), 0, 8000, 8),
    Check("be.solar.measured", "Solar, measured", "MW", timedelta(hours=2), 0, 15000, 8),
]


@dataclass
class Problem:
    rule: str
    series_id: str
    severity: str
    title: str
    detail: str
    ts_start: datetime
    ts_end: datetime
    peak_ts: datetime
    peak_value: float
    threshold: float | None
    n_points: int


def find_problems(check: Check, points: list[tuple[datetime, float]], now: datetime) -> list[Problem]:
    """Pure: the problems in one series' recent points (sorted by time, only past timestamps)."""
    out: list[Problem] = []
    latest = points[-1][0] if points else None
    late_min = (now - latest).total_seconds() / 60 if latest else None
    if latest is None or now - latest > check.late_after:
        since = f"since {latest:%Y-%m-%d %H:%M} UTC" if latest else f"in the last {WINDOW.total_seconds() / 3600:.0f} hours"
        out.append(Problem("dq_missing", check.series_id,
                           "serious" if latest is None or now - latest > 3 * check.late_after else "warning",
                           f"No new data: {check.label} {since}",
                           f"Expected a value at least every {check.late_after.total_seconds() / 60:.0f} minutes "
                           f"(usual publication delay included). Last value: "
                           f"{'none' if latest is None else f'{latest:%H:%M} UTC'}.",
                           latest or now - WINDOW, now, now, round(late_min or WINDOW.total_seconds() / 60),
                           check.late_after.total_seconds() / 60, 1))
    bad = [(t, v) for t, v in points if not check.lo <= v <= check.hi]
    if bad:
        peak = max(bad, key=lambda p: abs(p[1]))
        out.append(Problem("dq_range", check.series_id, "serious",
                           f"Out-of-range value: {check.label} {peak[1]:,.0f} {check.unit}",
                           f"{len(bad)} value(s) outside the plausible range {check.lo:,.0f} to {check.hi:,.0f} "
                           f"{check.unit}; most extreme at {peak[0]:%Y-%m-%d %H:%M} UTC.",
                           bad[0][0], bad[-1][0], peak[0], peak[1], check.hi, len(bad)))
    if check.frozen_points and len(points) >= check.frozen_points:
        run_start, run_len = len(points) - 1, 1
        while run_start > 0 and points[run_start - 1][1] == points[-1][1]:
            run_start, run_len = run_start - 1, run_len + 1
        if run_len >= check.frozen_points and points[-1][1] != 0:
            t0, v = points[run_start][0], points[-1][1]
            out.append(Problem("dq_frozen", check.series_id, "warning",
                               f"Frozen value: {check.label} stuck at {v:,.1f} {check.unit}",
                               f"The last {run_len} values are identical ({v:,.1f} {check.unit}) since "
                               f"{t0:%Y-%m-%d %H:%M} UTC. A live measurement rarely repeats exactly; the feed may be stale.",
                               t0, points[-1][0], points[-1][0], v, check.frozen_points, run_len))
    return out


def _save(cur, p: Problem) -> int:
    cur.execute("""SELECT id FROM events WHERE rule = %s AND series_id = %s AND ts_end >= %s
                   ORDER BY ts_end DESC LIMIT 1""", (p.rule, p.series_id, p.ts_start - REOPEN))
    row = cur.fetchone()
    values = dict(rule=p.rule, series_id=p.series_id, severity=p.severity, title=p.title, detail=p.detail,
                  ts_start=p.ts_start, ts_end=p.ts_end, peak_ts=p.peak_ts, peak_value=p.peak_value,
                  threshold=p.threshold, n_points=p.n_points)
    if row:
        cur.execute("""UPDATE events SET severity=%(severity)s, title=%(title)s, detail=%(detail)s,
                           ts_start=LEAST(ts_start, %(ts_start)s), ts_end=GREATEST(ts_end, %(ts_end)s), peak_ts=%(peak_ts)s,
                           peak_value=%(peak_value)s, threshold=%(threshold)s, n_points=%(n_points)s, updated_at=now()
                       WHERE id=%(id)s AND (title IS DISTINCT FROM %(title)s OR ts_end < %(ts_end)s
                           OR severity IS DISTINCT FROM %(severity)s)""", {**values, "id": row["id"]})
        return cur.rowcount
    cur.execute("""INSERT INTO events (rule, series_id, severity, title, detail, ts_start, ts_end, peak_ts, peak_value,
                       threshold, n_points, peak_quality)
                   VALUES (%(rule)s, %(series_id)s, %(severity)s, %(title)s, %(detail)s, %(ts_start)s, %(ts_end)s,
                       %(peak_ts)s, %(peak_value)s, %(threshold)s, %(n_points)s, 'data quality')""", values)
    return 1


def run() -> tuple[int, list[str]]:
    """Collector job."""
    now = datetime.now(UTC)
    changed, errors = 0, []
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            for check in CHECKS:
                try:
                    cur.execute("""SELECT ts, value FROM observations WHERE series_id = %s AND ts >= %s AND ts <= %s
                                   AND value IS NOT NULL ORDER BY ts""", (check.series_id, now - WINDOW, now))
                    points = [(r["ts"], float(r["value"])) for r in cur.fetchall()]
                    for p in find_problems(check, points, now):
                        changed += _save(cur, p)
                except Exception as e:
                    log.exception("quality check %s failed", check.series_id)
                    errors.append(f"{check.series_id}: {e}")
    return changed, errors
