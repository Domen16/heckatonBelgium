"""Which graphs move together.

For every pair of graphs: the correlation of their hourly changes over the last 90 days, after removing
each graph's usual daily pattern (otherwise solar and load would "move together" just because both follow
the clock). Lags of up to 3 hours are tried; a lag is kept only if it is clearly better than the same hour.

This shows co-movement, not cause: two graphs can move together because a third thing drives both.
"""
from __future__ import annotations

import logging
import warnings
from datetime import datetime, timedelta, timezone

import numpy as np

from .. import db

log = logging.getLogger(__name__)
UTC = timezone.utc
DAYS = 90
MAX_LAG = 3
MIN_OVERLAP = 24 * 14   # at least two weeks of common hourly changes
KEEP = 0.3              # store pairs with |r| at least this


def _matrix(days: int) -> tuple[list[str], np.ndarray, np.ndarray]:
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    with db.pool.connection() as conn:
        rows = conn.execute(
            """SELECT series_id, date_bin('1 hour', ts, timestamptz '2000-01-01 00:00:00+00') AS t, avg(value)
               FROM observations WHERE ts >= %s AND ts < %s AND value IS NOT NULL GROUP BY 1, 2""",
            (start, end)).fetchall()
    ids = sorted({r[0] for r in rows})
    col = {s: i for i, s in enumerate(ids)}
    n_hours = int((end - start).total_seconds() // 3600)
    m = np.full((len(ids), n_hours), np.nan, dtype=np.float64)
    for sid, t, v in rows:
        h = int((t - start).total_seconds() // 3600)
        if 0 <= h < n_hours:
            m[col[sid], h] = v
    hours = np.array([(start + timedelta(hours=h)).hour for h in range(n_hours)])
    return ids, m, hours


def _changes(m: np.ndarray, hours: np.ndarray) -> np.ndarray:
    d = m[:, 1:] - m[:, :-1]
    hod = hours[1:]
    for h in range(24):
        cols = hod == h
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)   # graphs with no data at this hour
            mean = np.nanmean(d[:, cols], axis=1, keepdims=True)
        d[:, cols] -= np.nan_to_num(mean)
    return d


def _corr(x: np.ndarray, y: np.ndarray) -> tuple[float, int]:
    ok = ~(np.isnan(x) | np.isnan(y))
    n = int(ok.sum())
    if n < MIN_OVERLAP:
        return float("nan"), n
    a, b = x[ok] - x[ok].mean(), y[ok] - y[ok].mean()
    den = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return (float((a * b).sum() / den) if den > 0 else float("nan")), n


def compute(days: int = DAYS) -> tuple[int, list[str]]:
    """Collector job: recompute all pairs and replace the table."""
    ids, m, hours = _matrix(days)
    d = _changes(m, hours)
    T = d.shape[1]
    found = []
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            best = None
            for lag in range(-MAX_LAG, MAX_LAG + 1):
                if lag >= 0:
                    r, n = _corr(d[i, :T - lag], d[j, lag:])
                else:
                    r, n = _corr(d[i, -lag:], d[j, :T + lag])
                if np.isnan(r):
                    continue
                cand = (r, lag, n)
                if best is None:
                    best = cand
                elif lag == 0:
                    if abs(r) >= abs(best[0]) - 0.05:   # prefer "same hour" unless a lag is clearly better
                        best = cand
                elif abs(r) > abs(best[0]) + (0.05 if best[1] == 0 else 0):
                    best = cand
            if best and abs(best[0]) >= KEEP:
                found.append((ids[i], ids[j], round(best[0], 3), best[1], best[2]))
    with db.pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM series_links")
            cur.executemany("INSERT INTO series_links (a, b, r, lag_hours, n, days) VALUES (%s, %s, %s, %s, %s, %s)",
                            [(*f, days) for f in found])
    log.info("series links: %d pairs kept of %d series", len(found), len(ids))
    return len(found), []


def for_series(series_id: str, min_r: float = 0.4, limit: int = 8) -> list[dict]:
    """Graphs that move with series_id, strongest first. lag_hours > 0: the other graph follows this one."""
    with db.pool.connection() as conn:
        rows = conn.execute(
            """SELECT CASE WHEN l.a = %(s)s THEN l.b ELSE l.a END AS other,
                      l.r, CASE WHEN l.a = %(s)s THEN l.lag_hours ELSE -l.lag_hours END AS lag, l.n, l.days, l.computed_at,
                      s.name, s.unit
               FROM series_links l JOIN series s ON s.id = CASE WHEN l.a = %(s)s THEN l.b ELSE l.a END
               WHERE (l.a = %(s)s OR l.b = %(s)s) AND abs(l.r) >= %(min)s
               ORDER BY abs(l.r) DESC LIMIT %(lim)s""",
            {"s": series_id, "min": min_r, "lim": limit}).fetchall()
    return [{"series": o, "name": name, "unit": unit, "r": r, "lag_hours": lag, "n": n, "days": days,
             "computed_at": at, "text": describe(r, lag)} for o, r, lag, n, days, at, name, unit in rows]


def describe(r: float, lag: int) -> str:
    strength = "strongly" if abs(r) >= 0.7 else "moderately" if abs(r) >= 0.5 else "weakly"
    way = "in the same direction" if r > 0 else "in opposite directions"
    when = "in the same hour" if lag == 0 else (f"{lag} h later" if lag > 0 else f"{-lag} h earlier")
    return f"moves {strength} {way}, {when} (r = {r:+.2f})"
