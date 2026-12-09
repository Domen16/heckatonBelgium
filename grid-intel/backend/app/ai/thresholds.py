"""Personal thresholds ("watches"): back-tests and data-based suggestions.

The LLM never picks a number. It picks a direction and a sensitivity (rare, weekly or daily), and this
module turns that into a level from the last 90 days of data. The colleague then sees how often the
level would have fired, and can change it.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import numpy as np

from .. import db

UTC = timezone.utc
DAYS = 90
OPS = ["above", "below", "outside"]
SENSITIVITY = {"rare": 4, "weekly": 13, "daily": 60}   # target alert episodes in 90 days
# Forecast-miss watches: measured minus day-ahead forecast.
FORECAST_PAIRS = {"be.wind.measured": "be.wind.forecast_da", "be.solar.measured": "be.solar.forecast_da",
                  "be.load.measured": "be.load.forecast_da"}


def values(series_id: str, minus_series: str | None, start: datetime, end: datetime) -> tuple[np.ndarray, np.ndarray]:
    """(timestamps as epoch seconds, values) for series_id, or series_id - minus_series."""
    with db.pool.connection() as conn:
        if minus_series:
            rows = conn.execute(
                """SELECT extract(epoch FROM a.ts), a.value - b.value FROM observations a
                   JOIN observations b ON b.series_id = %s AND b.ts = a.ts
                   WHERE a.series_id = %s AND a.ts >= %s AND a.ts < %s AND a.value IS NOT NULL AND b.value IS NOT NULL
                   ORDER BY a.ts""", (minus_series, series_id, start, end)).fetchall()
        else:
            rows = conn.execute(
                """SELECT extract(epoch FROM ts), value FROM observations
                   WHERE series_id = %s AND ts >= %s AND ts < %s AND value IS NOT NULL ORDER BY ts""",
                (series_id, start, end)).fetchall()
    if not rows:
        return np.array([]), np.array([])
    a = np.array(rows, dtype=np.float64)
    return a[:, 0], a[:, 1]


def gap_seconds(ts: np.ndarray) -> float:
    """Two crossings closer than this belong to one episode: twice the data step, at least 30 minutes."""
    step = float(np.median(np.diff(ts))) if len(ts) > 2 else 900.0
    return max(1800.0, 2 * step)


def _score(v: np.ndarray, op: str) -> np.ndarray:
    return v if op == "above" else -v if op == "below" else np.abs(v)


def _level_score(level: float, op: str) -> float:
    return level if op == "above" else -level if op == "below" else abs(level)


def episodes(ts: np.ndarray, v: np.ndarray, op: str, level: float, gap: float | None = None) -> list[tuple[int, int, int]]:
    """[(first index, last index, peak index)] of runs beyond the level."""
    if not len(v):
        return []
    s = _score(v, op)
    idx = np.flatnonzero(s > _level_score(level, op))
    if not len(idx):
        return []
    gap = gap or gap_seconds(ts)
    breaks = np.flatnonzero(np.diff(ts[idx]) > gap)
    starts = np.concatenate(([0], breaks + 1))
    ends = np.concatenate((breaks, [len(idx) - 1]))
    out = []
    for a, b in zip(starts, ends):
        run = idx[a:b + 1]
        out.append((int(run[0]), int(run[-1]), int(run[np.argmax(s[run])])))
    return out


def _count(ts: np.ndarray, s: np.ndarray, threshold: float, gap: float) -> int:
    idx = np.flatnonzero(s > threshold)
    return 0 if not len(idx) else int((np.diff(ts[idx]) > gap).sum()) + 1


def nice(x: float) -> float:
    """Round to two significant figures (1,234 -> 1,200; 87.3 -> 87; 0.456 -> 0.46)."""
    if x == 0 or not math.isfinite(x):
        return 0.0
    mag = 10 ** (math.floor(math.log10(abs(x))) - 1)
    return round(round(x / mag) * mag, 6)


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat()


def backtest(series_id: str, op: str, level: float, minus_series: str | None = None, days: int = DAYS) -> dict:
    end = datetime.now(UTC)
    ts, v = values(series_id, minus_series, end - timedelta(days=days), end)
    if not len(v):
        return {"days": days, "points": 0, "episodes": 0, "per_week": 0, "last": None, "examples": [],
                "data_from": None, "note": "no data in this period"}
    eps = episodes(ts, v, op, level)
    span_days = max(1.0, (ts[-1] - ts[0]) / 86400)
    return {
        "days": days, "points": int(len(v)), "data_from": _iso(ts[0]), "data_to": _iso(ts[-1]),
        "episodes": len(eps), "per_week": round(len(eps) / span_days * 7, 1),
        "last": _iso(ts[eps[-1][0]]) if eps else None,
        "examples": [{"start": _iso(ts[a]), "end": _iso(ts[b]), "peak": round(float(v[p]), 2), "peak_at": _iso(ts[p])}
                     for a, b, p in eps[-3:][::-1]],
        "range": {"min": round(float(v.min()), 2), "p50": round(float(np.median(v)), 2), "max": round(float(v.max()), 2)},
        "note": None if span_days >= days * 0.8 else f"only {span_days:.0f} days of data",
    }


def suggest_level(series_id: str, op: str, sensitivity: str, minus_series: str | None = None, days: int = DAYS) -> dict:
    """The level whose number of alert episodes in the last `days` is closest to the sensitivity's target."""
    target = SENSITIVITY.get(sensitivity, SENSITIVITY["weekly"])
    end = datetime.now(UTC)
    ts, v = values(series_id, minus_series, end - timedelta(days=days), end)
    if len(v) < 50:
        return {"level": None, "backtest": backtest(series_id, op, 0, minus_series, days), "sensitivity": sensitivity}
    s, gap = _score(v, op), gap_seconds(ts)
    # Scale the target to the data actually available (a 1-minute series may hold only a few days).
    span = max(1.0, (ts[-1] - ts[0]) / 86400)
    target = max(1, round(target * min(1.0, span / days)))
    best = None
    for q in np.concatenate((np.linspace(0.5, 0.99, 50), np.linspace(0.991, 0.99995, 30))):
        thr = float(np.quantile(s, q))
        n = _count(ts, s, thr, gap)
        if best is None or abs(n - target) < abs(best[1] - target) or (abs(n - target) == abs(best[1] - target) and n < best[1]):
            best = (thr, n)
    thr = best[0]
    level = nice(thr if op == "above" else -thr if op == "below" else abs(thr))
    return {"level": level, "sensitivity": sensitivity, "target_episodes": target,
            "backtest": backtest(series_id, op, level, minus_series, days)}
