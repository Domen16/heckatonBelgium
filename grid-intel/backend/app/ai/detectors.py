"""Change detectors: what changed in the graphs over the past days, beyond fixed alert levels. Plain statistics, no LLM.

An alert level answers "is it above X?". Colleagues also want to hear when a graph behaves differently from its recent
self. Six detectors, one question each:

  shift       Is the average of the last 3 days different from the 4 weeks before?
  volatility  Are the hour-to-hour swings of the last 3 days wider than in the 4 weeks before?
  trend       Has it risen or fallen steadily for 14 days? (Theil-Sen slope; most pairs of days must agree)
  shape       Was one day's pattern over the hours unusual, compared with the same kind of day in the 4 weeks before?
  record      Is this the highest or lowest value in N days?
  decouple    Do two graphs that normally move together (90 days) no longer do so (last 3 days)?

They run on single graphs, on forecast errors (measured minus day-ahead forecast) and on day-ahead price spreads between
Belgium and its neighbours.

More techniques (daily cycle, lasting steps, distributions, weekly bands, extreme hours, persistence, prices against
their fundamentals, market coupling, and several graphs at once) live in app/ai/techniques.py and follow the same contract.

Calibration. Every statistic is computed for every day of the last ~13 months of the same graph, and a finding says how
rare the current value is in that history: "about once every 45 days". This puts every graph and every detector on one
scale, so a profile chooses how rare something must be before it is told, and the number can be checked. A finding
describes what changed; it does not explain why. Explanations come from the chat on request, with sources.
"""
from __future__ import annotations

import logging
import math
import warnings
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as windows
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .. import db
from .analysts import BXL

log = logging.getLogger(__name__)
UTC = timezone.utc

HISTORY_DAYS = 400   # calibration history
RECENT = 3           # days in the recent window (shift, volatility, decouple)
REF = 28             # reference days before the recent window
TREND = 14           # days in the trend window
EVAL_DAYS = 21       # days (re)evaluated on every run
KEEP = 7.0           # store findings rarer than about once a week; each profile sets its own cut-off above this
MIN_HISTORY = 45     # calibration days needed before a detector speaks
STALE = timedelta(days=7)

DETECTORS = {
    "shift": ("Level shift", "The average of the last 3 days against the 4 weeks before."),
    "volatility": ("Wider swings", "Hour-to-hour changes over the last 3 days against the 4 weeks before."),
    "trend": ("Steady trend", "A steady rise or fall over 14 days."),
    "shape": ("Unusual daily pattern", "One day's pattern over the hours against the same kind of day in the 4 weeks before."),
    "record": ("Highest or lowest in a long time", "The highest or lowest value in N days."),
    "decouple": ("Usual link broke", "Two graphs that move together over 90 days stopped doing so over the last 3 days."),
}
# Consecutive days on which a detector fires belong to one finding if they are at most this many days apart.
EPISODE_GAP = {"shift": 2, "volatility": 2, "trend": 3, "decouple": 2, "shape": 1, "record": 3}

FORECAST_ERRORS = [("be.wind.measured", "be.wind.forecast_da", "Wind"), ("be.solar.measured", "be.solar.forecast_da", "Solar"),
                   ("be.load.measured", "be.load.forecast_da", "Load")]
SPREADS = [("be.price.da", "nl.price.da", "the Netherlands"), ("be.price.da", "fr.price.da", "France"),
           ("be.price.da", "de-lu.price.da", "Germany")]
# Copies of a graph from a second source, kept as a cross-check: watching them too would send every change twice.
NOT_WATCHED = {"be.price.da_entsoe"}
NOT_WATCHED_PREFIXES = ("be.calc.",)   # derived from watched series (app/balancing.py): their own rules raise the alerts
DECOUPLE_CATEGORIES = {"Prices", "Imbalance"}   # pairs elsewhere are mostly one quantity from two sources
SERIES_DETECTORS = ("shift", "volatility", "trend", "shape", "record")


@dataclass
class Signal:
    key: str
    kind: str                 # series | error | spread | pair
    a: str
    b: str | None
    name: str
    unit: str
    category: str
    detectors: tuple[str, ...]
    r_norm: float | None = None   # pair: usual correlation of hourly changes
    lag: int = 0                  # pair: b follows a by this many hours
    members: tuple[str, ...] = ()  # model, coupling, pack: every graph the signal reads
    extra: dict | None = field(default=None, repr=False)


@dataclass
class Hit:
    detector: str
    signal: Signal
    direction: int
    day_from: date
    day_to: date
    peak_day: date
    value: float
    baseline: float | None
    every: float
    beyond: bool
    history: int
    title: str
    detail: str
    chart: dict | None


# ---------------------------------------------------------------- helpers

def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()


@contextmanager
def _quiet():
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)
        yield


def num(v: float, unit: str = "") -> str:
    a = abs(v)
    s = f"{a:,.0f}" if a >= 10 else f"{a:,.1f}" if a >= 1 else f"{a:,.2f}"
    s = ("−" if v < 0 and s.strip("0.,") else "") + s
    return f"{s} {unit}".strip()


def _d(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def _span(a: date, b: date) -> str:
    if a == b:
        return _d(a)
    if a.month == b.month:
        return f"{a:%a} {a.day} to {_d(b)}"
    return f"{_d(a)} to {_d(b)}"


def nice_days(n: float) -> int:
    for step, below in ((1, 20), (5, 60), (10, 180), (30, 10 ** 9)):
        if n < below:
            return max(1, int(round(n / step) * step))
    return int(n)


def rarity(every: float, beyond: bool, history: int) -> str:
    if beyond:
        return f"not seen before in the {history} days compared against"
    return f"about once every {nice_days(every)} days"


def happens(every: float, beyond: bool, history: int, plural: bool = False) -> str:
    """End of 'A rise this large ...': 'happens about once every 45 days' or 'was not seen in the 366 days ...'."""
    if beyond:
        return f"{'were' if plural else 'was'} not seen in the {history} days compared against"
    return f"{'happen' if plural else 'happens'} about once every {nice_days(every)} days"


def _every(hist: np.ndarray, x: float, up: bool) -> tuple[float, bool, int]:
    """About once every N days: 1 / (share of history at least as extreme as x), with +1 smoothing."""
    h = hist[np.isfinite(hist)]
    if len(h) < MIN_HISTORY or not np.isfinite(x):
        return 0.0, False, len(h)
    k = int((h >= x).sum()) if up else int((h <= x).sum())
    return (len(h) + 1) / (k + 1), k == 0, len(h)


def _easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    return date(y, month, (h + l_ - 7 * m + 114) % 31 + 1)


def _holidays(years: set[int]) -> set[date]:
    out = set()
    for y in years:
        e = _easter(y)
        out |= {date(y, 1, 1), e + timedelta(days=1), date(y, 5, 1), e + timedelta(days=39), e + timedelta(days=50),
                date(y, 7, 21), date(y, 8, 15), date(y, 11, 1), date(y, 11, 11), date(y, 12, 25)}
    return out


# ---------------------------------------------------------------- data

@dataclass
class Axis:
    start: datetime          # UTC, on the hour
    n: int                   # hours
    day: np.ndarray          # local day index of each hour
    hour: np.ndarray         # local hour of each hour
    days: list[date]
    off: np.ndarray          # weekend or Belgian public holiday, per day
    midnight: np.ndarray     # epoch seconds of each local midnight

    def ts(self, i: int) -> int:
        return int(self.midnight[i])


def _axis(start: datetime, end: datetime) -> Axis:
    n = int((end - start).total_seconds() // 3600)
    first = start.astimezone(BXL).date()
    days = [first + timedelta(days=i) for i in range((end.astimezone(BXL).date() - first).days + 1)]
    di, hr = np.zeros(n, dtype=np.int64), np.zeros(n, dtype=np.int64)
    for h in range(n):
        loc = (start + timedelta(hours=h)).astimezone(BXL)
        di[h] = (loc.date() - first).days
        hr[h] = loc.hour
    hol = _holidays({d.year for d in days})
    off = np.array([d.weekday() >= 5 or d in hol for d in days])
    midnight = np.array([datetime(d.year, d.month, d.day, tzinfo=BXL).timestamp() for d in days])
    return Axis(start, n, di, hr, days, off, midnight)


def _hourly(ids: list[str], ax: Axis) -> dict[str, np.ndarray]:
    end = ax.start + timedelta(hours=ax.n)
    out = {i: np.full(ax.n, np.nan) for i in ids}
    with db.pool.connection() as conn:
        cur = conn.execute(
            """SELECT series_id, ((extract(epoch FROM date_bin('1 hour', ts, %(s)s)) - extract(epoch FROM %(s)s)) / 3600)::int,
                      avg(value)
               FROM observations WHERE series_id = ANY(%(ids)s) AND ts >= %(s)s AND ts < %(e)s AND value IS NOT NULL
               GROUP BY 1, 2""", {"s": ax.start, "e": end, "ids": ids})
        for sid, h, v in cur:
            if 0 <= h < ax.n:
                out[sid][h] = v
    return out


def _matrix(x: np.ndarray, ax: Axis) -> np.ndarray:
    """Days x 24 local hours (two values in the autumn's repeated hour are averaged)."""
    s = np.zeros((len(ax.days), 24))
    c = np.zeros((len(ax.days), 24))
    ok = np.isfinite(x)
    np.add.at(s, (ax.day[ok], ax.hour[ok]), x[ok])
    np.add.at(c, (ax.day[ok], ax.hour[ok]), 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(c > 0, s / np.maximum(c, 1), np.nan)


def signals(now: datetime) -> list[Signal]:
    rows = _rows("""SELECT s.id, s.name, s.unit, s.category, x.first, x.last FROM series s
                    JOIN LATERAL (SELECT min(ts) AS first, max(ts) AS last FROM observations o WHERE o.series_id = s.id) x ON true""")
    ok = {r["id"]: r for r in rows if r["last"] and r["last"] > now - STALE and r["first"] < now - timedelta(days=60)
          and not r["id"].endswith(".capacity") and r["id"] not in NOT_WATCHED
          and not r["id"].startswith(NOT_WATCHED_PREFIXES)}
    out: list[Signal] = []
    for sid, r in ok.items():
        forecast = ".forecast" in sid
        out.append(Signal(sid, "series", sid, None, r["name"], r["unit"], r["category"],
                          ("record",) if forecast else SERIES_DETECTORS + _T.for_series(sid, r["category"])))
    for a, b, label in FORECAST_ERRORS:
        if a in ok and b in ok:
            out.append(Signal(f"{a}-{b}", "error", a, b, f"{label} forecast error (measured minus day-ahead)", "MW",
                              ok[a]["category"], ("shift", "volatility", "record") + _T.FOR_ERROR))
    for a, b, label in SPREADS:
        if a in ok and b in ok:
            out.append(Signal(f"{a}-{b}", "spread", a, b, f"Day-ahead price spread, Belgium minus {label}", "€/MWh", "Prices",
                              ("shift", "record") + _T.FOR_SPREAD))
    for r in _rows("SELECT a, b, r, lag_hours FROM series_links WHERE abs(r) >= 0.5"):
        a, b = ok.get(r["a"]), ok.get(r["b"])
        if a and b and a["category"] == b["category"] and a["category"] in DECOUPLE_CATEGORIES \
                and ".forecast" not in r["a"] + r["b"]:
            out.append(Signal(f"{r['a']}~{r['b']}", "pair", r["a"], r["b"], f"{a['name']} and {b['name']}", "r", a["category"],
                              ("decouple",), r_norm=float(r["r"]), lag=int(r["lag_hours"])))
    return out + _T.multi_signals(ok)


# ---------------------------------------------------------------- detectors

class Ctx:
    """One signal's data, with the statistics the detectors share."""

    def __init__(self, sig: Signal, x: np.ndarray, ax: Axis, today: int, n_eval: int = EVAL_DAYS):
        self.sig, self.x, self.ax, self.today, self.n_eval = sig, x, ax, today, n_eval
        self.M = _matrix(x, ax)
        cnt = np.isfinite(self.M).sum(axis=1)
        recent = cnt[max(0, today - 60):today + 1]
        typical = float(np.median(recent[recent > 0])) if (recent > 0).any() else 24.0
        self.complete = cnt >= max(1, round(0.8 * typical))
        self.any = cnt > 0
        with _quiet():
            self.m = np.where(self.complete, np.nanmean(self.M, axis=1), np.nan)
            self.sd = float(np.nanstd(self.m)) or 1.0
            self.sd_h = float(np.nanstd(self.M)) or 1.0
            q = np.nanpercentile(self.M, [1, 99]) if np.isfinite(self.M).any() else np.array([0.0, 1.0])
        self.range = float(q[1] - q[0]) or 1.0

    def eval_days(self, last: int) -> range:
        return range(max(0, last - self.n_eval + 1), last + 1)

    def last_complete(self) -> int | None:
        idx = np.flatnonzero(self.complete[:self.today + 2])
        return int(idx[-1]) if len(idx) else None

    def last_any(self) -> int | None:
        idx = np.flatnonzero(self.any[:self.today + 2])
        return int(idx[-1]) if len(idx) else None

    def daily_chart(self, values: np.ndarray, i: int, label: str, unit: str, ref: list[dict], window: tuple[int, int],
                    extra: list[dict] | None = None, days: int = 42) -> dict:
        lo = max(0, i - days + 1)
        t = [self.ax.ts(j) + 43200 for j in range(lo, i + 1) if np.isfinite(values[j])]
        v = [round(float(values[j]), 3) for j in range(lo, i + 1) if np.isfinite(values[j])]
        return {"type": "time", "unit": unit, "lines": [{"label": label, "t": t, "v": v}] + (extra or []), "ref": ref,
                "highlight": [self.ax.ts(window[0]), self.ax.ts(window[1]) + 86400]}


def _window_stats(v: np.ndarray, need_ref: int = 20) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For each day i: mean of the RECENT days ending at i, median and MAD of the REF days before them."""
    D = len(v)
    A, B, S = (np.full(D, np.nan) for _ in range(3))
    if D < REF + RECENT:
        return A, B, S
    idx = np.arange(REF + RECENT - 1, D)
    W = windows(v, RECENT)[idx - RECENT + 1]
    R = windows(v, REF)[idx - RECENT - REF + 1]
    with _quiet():
        a = np.where(np.isfinite(W).all(axis=1), W.mean(axis=1), np.nan)
        b = np.where(np.isfinite(R).sum(axis=1) >= need_ref, np.nanmedian(R, axis=1), np.nan)
        mad = np.nanmedian(np.abs(R - b[:, None]), axis=1) * 1.4826
    A[idx], B[idx], S[idx] = a, b, mad
    return A, B, S


def shift(c: Ctx) -> list[Hit]:
    A, B, mad = _window_stats(c.m)
    scale = np.maximum(mad, 0.05 * c.sd)
    S = (A - B) / scale
    last = c.last_complete()
    out = []
    if last is None:
        return out
    for i in c.eval_days(last):
        if not np.isfinite(S[i]) or abs(A[i] - B[i]) < 0.15 * c.sd:
            continue
        up = S[i] > 0
        every, beyond, n = _every(S[:i - RECENT + 1], S[i], up)
        if every < KEEP:
            continue
        d0, d1 = c.ax.days[i - RECENT + 1], c.ax.days[i]
        diff = A[i] - B[i]
        sig, u = c.sig, c.sig.unit
        if sig.kind == "error":
            what = sig.name.split(" forecast")[0]
            title = (f"{what} day-ahead forecast {'too low' if A[i] > 0 else 'too high'} by {num(abs(A[i]), u)} on average, "
                     f"{_span(d0, d1)}")
            detail = (f"Measured minus day-ahead forecast averaged {num(A[i], u)} from {_span(d0, d1)}, against a median of "
                      f"{num(B[i], u)} per day over the 4 weeks before (a negative value means the forecast was too high). "
                      f"A {'rise' if up else 'fall'} in the error this large {happens(every, beyond, n)}.")
        else:
            title = f"{sig.name} {'up' if up else 'down'} {num(abs(diff), u)}, {_span(d0, d1)}"
            detail = (f"The daily average was {num(A[i], u)} from {_span(d0, d1)}, against a median of {num(B[i], u)} over the "
                      f"4 weeks before ({'+' if diff > 0 else ''}{num(diff, u)}). A {'rise' if up else 'fall'} this large "
                      f"{happens(every, beyond, n)}.")
        chart = c.daily_chart(c.m, i, "Daily average", u, [{"value": round(float(B[i]), 3), "label": "4-week median"}],
                              (i - RECENT + 1, i))
        out.append(Hit("shift", sig, 1 if up else -1, d0, d1, d1, float(A[i]), float(B[i]), every, beyond, n, title, detail, chart))
    return out


def volatility(c: Ctx) -> list[Hit]:
    D = len(c.ax.days)
    v = np.full(D, np.nan)
    for i in range(D):
        if c.complete[i]:
            row = c.M[i][np.isfinite(c.M[i])]
            if len(row) >= 4:
                v[i] = float(np.std(np.diff(row)))
    A, B, _ = _window_stats(v)
    with np.errstate(invalid="ignore", divide="ignore"):
        S = np.log(A / B)
    last = c.last_complete()
    out = []
    if last is None:
        return out
    for i in c.eval_days(last):
        if not np.isfinite(S[i]) or A[i] < 1.4 * B[i]:
            continue
        every, beyond, n = _every(S[:i - RECENT + 1], S[i], True)
        if every < KEEP:
            continue
        d0, d1 = c.ax.days[i - RECENT + 1], c.ax.days[i]
        u = c.sig.unit
        title = f"{c.sig.name}: swings {A[i] / B[i]:.1f}× wider than usual, {_span(d0, d1)}"
        detail = (f"Hour-to-hour changes had a standard deviation of {num(A[i], u)} from {_span(d0, d1)}, against a median of "
                  f"{num(B[i], u)} over the 4 weeks before. Swings this much wider {happens(every, beyond, n, plural=True)}.")
        chart = c.daily_chart(v, i, "Hour-to-hour swing (standard deviation)", u,
                              [{"value": round(float(B[i]), 3), "label": "4-week median"}], (i - RECENT + 1, i))
        out.append(Hit("volatility", c.sig, 1, d0, d1, d1, float(A[i]), float(B[i]), every, beyond, n, title, detail, chart))
    return out


_I, _J = np.triu_indices(TREND, k=1)


def trend(c: Ctx) -> list[Hit]:
    D = len(c.m)
    if D < TREND + MIN_HISTORY:
        return []
    Y = windows(c.m, TREND)                       # Y[j] covers days j .. j+TREND-1
    dif = (Y[:, _J] - Y[:, _I]) / (_J - _I)
    with _quiet():
        slope = np.nanmedian(dif, axis=1)
        agree = np.nanmean(np.sign(dif), axis=1)
    enough = np.isfinite(Y).sum(axis=1) >= TREND - 2
    stat_w = np.where(enough & (np.abs(agree) >= 0.5), slope * (TREND - 1) / c.sd, 0.0)
    stat_w = np.where(enough, stat_w, np.nan)
    S = np.full(D, np.nan)
    S[TREND - 1:] = stat_w
    SL = np.full(D, np.nan)
    SL[TREND - 1:] = slope
    AG = np.full(D, np.nan)
    AG[TREND - 1:] = agree
    NV = np.full(D, np.nan)   # days with data in the window, for the Mann-Kendall test
    NV[TREND - 1:] = np.isfinite(Y).sum(axis=1)
    last = c.last_complete()
    out = []
    if last is None:
        return out
    for i in c.eval_days(last):
        if not np.isfinite(S[i]) or S[i] == 0 or abs(SL[i] * (TREND - 1)) < 0.3 * c.sd:
            continue
        up = S[i] > 0
        every, beyond, n = _every(S[:i - TREND + 1], S[i], up)
        if every < KEEP:
            continue
        d0, d1 = c.ax.days[i - TREND + 1], c.ax.days[i]
        y = c.m[i - TREND + 1:i + 1]
        xs = np.arange(TREND)
        ok = np.isfinite(y)
        icpt = float(np.median(y[ok] - SL[i] * xs[ok]))
        start_v, end_v = icpt, icpt + SL[i] * (TREND - 1)
        with _quiet():
            first3, last3 = float(np.nanmean(y[:3])), float(np.nanmean(y[-3:]))
        u = c.sig.unit
        pct = int(round(abs(AG[i]) * 50 + 50))
        p_mk = mann_kendall(AG[i], int(NV[i]))
        title = (f"{c.sig.name} {'rising' if up else 'falling'} for two weeks: from {num(first3, u)} to {num(last3, u)} "
                 f"(daily average)")
        detail = (f"From {_span(d0, d1)} the daily average {'rose' if up else 'fell'} by about {num(abs(SL[i]), u)} a day: "
                  f"{num(first3, u)} over the first 3 days, {num(last3, u)} over the last 3. {pct}% of pairs of days agree on "
                  f"the direction (Mann-Kendall test: p {p_mk}). A trend this steep {happens(every, beyond, n)}.")
        fit = {"label": "Trend (Theil-Sen)", "t": [c.ax.ts(i - TREND + 1) + 43200, c.ax.ts(i) + 43200],
               "v": [round(start_v, 3), round(end_v, 3)], "dash": True}
        chart = c.daily_chart(c.m, i, "Daily average", u, [], (i - TREND + 1, i), [fit])
        out.append(Hit("trend", c.sig, 1 if up else -1, d0, d1, d1, float(SL[i]), None, every, beyond, n, title, detail, chart))
    return out


def mann_kendall(agree: float, n: int) -> str:
    """p-value of the Mann-Kendall trend test from the share of agreeing pairs (S = agree x pairs), as text."""
    if n < 4:
        return "not computed"
    pairs = n * (n - 1) / 2
    s = agree * pairs
    var = n * (n - 1) * (2 * n + 5) / 18
    z = (abs(s) - 1) / math.sqrt(var)
    p = math.erfc(max(z, 0) / math.sqrt(2))
    return "< 0.001" if p < 0.001 else f"= {p:.3f}"


def shape(c: Ctx) -> list[Hit]:
    D = len(c.ax.days)
    with _quiet():
        C = c.M - np.nanmean(c.M, axis=1, keepdims=True)
    full = c.complete & (np.isfinite(c.M).sum(axis=1) >= 20)
    S = np.full(D, np.nan)
    keep: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    last = c.last_complete()
    if last is None:
        return []
    first_eval = last - c.n_eval + 1
    for i in range(REF, D):
        if not full[i]:
            continue
        ref = [j for j in range(i - REF, i) if full[j] and c.ax.off[j] == c.ax.off[i]]
        if len(ref) < 4:
            continue
        with _quiet():
            R = np.nanmedian(C[ref], axis=0)
            devs = np.sqrt(np.nanmean((C[ref] - R) ** 2, axis=1))
            T = float(np.median(devs))
            if T <= 0:
                continue
            S[i] = float(np.sqrt(np.nanmean((C[i] - R) ** 2))) / T
        if i >= first_eval:
            with _quiet():
                keep[i] = (R, np.nanpercentile(C[ref], 10, axis=0), np.nanpercentile(C[ref], 90, axis=0))
    out = []
    for i in c.eval_days(last):
        if i not in keep or not np.isfinite(S[i]):
            continue
        R, lo, hi = keep[i]
        dev = C[i] - R
        if np.nanmax(np.abs(dev)) < 0.15 * c.sd_h:
            continue
        every, beyond, n = _every(S[:i], S[i], True)
        if every < KEEP:
            continue
        u, d = c.sig.unit, c.ax.days[i]
        h_hi, h_lo = int(np.nanargmax(dev)), int(np.nanargmin(dev))
        kind = "weekends and holidays" if c.ax.off[i] else "working days"
        title = f"{c.sig.name}: unusual daily pattern on {_d(d)}"
        detail = (f"Compared with the usual pattern of {kind} in the 4 weeks before, at the day's own average level: "
                  f"{h_hi:02d}:00 was {num(abs(dev[h_hi]), u)} higher than usual and {h_lo:02d}:00 {num(abs(dev[h_lo]), u)} lower. "
                  f"A day this different {happens(every, beyond, n)}.")
        mean = float(np.nanmean(c.M[i]))
        r3 = lambda a: [None if not np.isfinite(x) else round(float(x), 3) for x in a]  # noqa: E731
        chart = {"type": "profile", "unit": u, "lines": [
            {"label": f"Usual for {kind}, at this day's level", "v": r3(R + mean), "lo": r3(lo + mean), "hi": r3(hi + mean)},
            {"label": _d(d), "v": r3(c.M[i])}]}
        out.append(Hit("shape", c.sig, 1, d, d, d, float(S[i]), None, every, beyond, n, title, detail, chart))
    return out


def record(c: Ctx) -> list[Hit]:
    with _quiet():
        MX = np.where(c.any, np.nanmax(np.where(np.isfinite(c.M), c.M, -np.inf), axis=1), np.nan)
        MN = np.where(c.any, np.nanmin(np.where(np.isfinite(c.M), c.M, np.inf), axis=1), np.nan)
    valid = np.flatnonzero(c.any)
    last = c.last_any()
    if last is None or not len(valid):
        return []
    first = int(valid[0])
    out = []
    forecast = ".forecast" in c.sig.a
    for i in c.eval_days(last):
        if not c.any[i] or i - first < MIN_HISTORY or (forecast and i <= c.today):
            continue
        for up, arr in ((True, MX), (False, MN)):
            x = arr[i]
            prev = arr[first:i]
            hit = np.flatnonzero(prev >= x) if up else np.flatnonzero(prev <= x)
            beyond = not len(hit)
            since = (i - (first + int(hit[-1]))) if len(hit) else (i - first)
            if since < KEEP:
                continue
            with _quiet():
                near = np.nanmax(arr[max(first, i - 30):i]) if up else np.nanmin(arr[max(first, i - 30):i])
            if abs(x - near) < 0.02 * c.range:
                continue
            h = int(np.nanargmax(c.M[i]) if up else np.nanargmin(c.M[i]))
            d = c.ax.days[i]
            u = c.sig.unit
            word = "highest" if up else "lowest"
            partial = not c.complete[i] and i >= c.today
            when = f"{'so far ' if partial else ''}on {_d(d)} at {h:02d}:00"
            if c.sig.kind == "error":
                what = c.sig.name.split(" forecast")[0]
                title = (f"Largest {what.lower()} forecast miss in {since} days: measured {num(abs(x), u)} "
                         f"{'above' if up else 'below'} forecast {when}")
            else:
                title = f"{c.sig.name}: {word} in {since} days, {num(x, u)} {when}"
            if beyond:
                prev_txt = f"It is the {word} hourly value in the {since} days of history compared against."
            else:
                k = first + int(hit[-1])
                prev_txt = f"The last time it was this {'high' if up else 'low'} was {_d(c.ax.days[k])} {c.ax.days[k].year} ({num(arr[k], u)})."
            detail = f"Hourly average {num(x, u)} {when}. {prev_txt}"
            lo = max(0, i - 13)
            t = [int(c.ax.start.timestamp()) + 3600 * h_ for h_ in range(c.ax.n)
                 if lo <= c.ax.day[h_] <= i and np.isfinite(c.x[h_])]
            v = [round(float(c.x[h_]), 3) for h_ in range(c.ax.n) if lo <= c.ax.day[h_] <= i and np.isfinite(c.x[h_])]
            chart = {"type": "time", "unit": u, "lines": [{"label": "Hourly average", "t": t, "v": v}],
                     "ref": [{"value": round(float(near), 3), "label": f"{'Highest' if up else 'Lowest'} of the 30 days before"}],
                     "highlight": [c.ax.ts(i), c.ax.ts(i) + 86400]}
            out.append(Hit("record", c.sig, 1 if up else -1, d, d, d, float(x), float(near), float(since), beyond, i - first,
                           title, detail, chart))
    return out


def decouple(sig: Signal, xa: np.ndarray, xb: np.ndarray, ax: Axis, today: int, n_eval: int = EVAL_DAYS) -> list[Hit]:
    if sig.r_norm is None:
        return []
    da, db_ = np.diff(xa), np.diff(xb)
    hod = ax.hour[1:]
    for dx in (da, db_):
        for h in range(24):
            sel = hod == h
            with _quiet():
                mu = np.nanmean(dx[sel])
            dx[sel] -= 0 if not np.isfinite(mu) else mu
    lag = sig.lag
    if lag > 0:
        da, db_ = da[:-lag], db_[lag:]
    elif lag < 0:
        da, db_ = da[-lag:], db_[:lag]
    day = ax.day[1:][:len(da)]
    D = len(ax.days)
    S = np.full(D, np.nan)
    sign = 1.0 if sig.r_norm >= 0 else -1.0
    starts = np.searchsorted(day, np.arange(D + 1))
    for i in range(RECENT - 1, D):
        a0, a1 = starts[i - RECENT + 1], starts[i + 1]
        x, y = da[a0:a1], db_[a0:a1]
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 48:
            continue
        x, y = x[ok] - x[ok].mean(), y[ok] - y[ok].mean()
        den = math.sqrt(float((x * x).sum() * (y * y).sum()))
        if den > 0:
            S[i] = sign * float((x * y).sum()) / den
    valid = np.flatnonzero(np.isfinite(S[:today + 2]))
    if not len(valid):
        return []
    last = int(valid[-1])
    out = []
    for i in range(max(0, last - n_eval + 1), last + 1):
        if not np.isfinite(S[i]) or abs(sig.r_norm) - S[i] < 0.3:
            continue
        every, beyond, n = _every(S[:i - RECENT + 1], S[i], False)
        if every < KEEP:
            continue
        d0, d1 = ax.days[i - RECENT + 1], ax.days[i]
        r_now = S[i] * sign
        title = f"{sig.name}: usual link broke, {_span(d0, d1)}"
        detail = (f"Over 90 days their hourly changes {'move together' if sig.r_norm > 0 else 'move in opposite directions'} "
                  f"(r = {sig.r_norm:+.2f}). From {_span(d0, d1)} the correlation was r = {r_now:+.2f}. A break this large "
                  f"{happens(every, beyond, n)}. Correlation shows co-movement, not cause.")
        lo = max(0, i - 59)
        t = [ax.ts(j) + 43200 for j in range(lo, i + 1) if np.isfinite(S[j])]
        v = [round(float(S[j] * sign), 3) for j in range(lo, i + 1) if np.isfinite(S[j])]
        chart = {"type": "time", "unit": "r", "lines": [{"label": "Correlation over 3 days", "t": t, "v": v}],
                 "ref": [{"value": round(sig.r_norm, 2), "label": "Usual (90 days)"}],
                 "highlight": [ax.ts(i - RECENT + 1), ax.ts(i) + 86400]}
        out.append(Hit("decouple", sig, -1, d0, d1, d1, float(r_now), sig.r_norm, every, beyond, n, title, detail, chart))
    return out


SINGLE = {"shift": shift, "volatility": volatility, "trend": trend, "shape": shape, "record": record}


def detect(now: datetime | None = None, only: list[str] | None = None, n_eval: int = EVAL_DAYS) -> tuple[list[Hit], dict]:
    """Run every detector on every signal. Returns the hits (one per signal, detector, direction and day) and timings."""
    now = now or datetime.now(UTC)
    t0 = datetime.now(UTC)
    end = (now + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    start = (now - timedelta(days=HISTORY_DAYS)).replace(minute=0, second=0, microsecond=0)
    ax = _axis(start, end)
    today = ax.days.index(now.astimezone(BXL).date())
    sigs = [s for s in signals(now) if not only or s.key in only or s.a in only]
    ids = sorted({i for s in sigs for i in (s.a, s.b, *s.members) if i})
    raw = _hourly(ids, ax)
    t_load = (datetime.now(UTC) - t0).total_seconds()
    hits: list[Hit] = []
    for s in sigs:
        try:
            if s.kind == "pair":
                hits += decouple(s, raw[s.a], raw[s.b], ax, today, n_eval)
                continue
            if s.kind in _T.MULTI:
                hits += _T.MULTI[s.kind](s, raw, ax, today, n_eval)
                continue
            x = raw[s.a] - raw[s.b] if s.kind in ("error", "spread") else raw[s.a]
            c = Ctx(s, x, ax, today, n_eval)
        except Exception:
            log.exception("detectors failed on %s", s.key)
            continue
        for d in s.detectors:
            try:
                hits += SINGLE[d](c)
            except Exception:
                log.exception("detector %s failed on %s", d, s.key)
    return hits, {"signals": len(sigs), "load_s": round(t_load, 2), "total_s": round((datetime.now(UTC) - t0).total_seconds(), 2)}


# ---------------------------------------------------------------- storage

def _episodes(hits: list[Hit]) -> list[Hit]:
    """Days on which the same detector fires on the same signal in the same direction become one finding; it keeps
    the text of its rarest day and the span of all its days."""
    groups: dict[tuple, list[Hit]] = {}
    for h in hits:
        groups.setdefault((h.detector, h.signal.key, h.direction), []).append(h)
    out = []
    for (det, _, _), hs in groups.items():
        hs.sort(key=lambda h: h.peak_day)
        run: list[Hit] = []
        for h in hs + [None]:  # type: ignore[list-item]
            if h is not None and run and (h.peak_day - run[-1].peak_day).days <= EPISODE_GAP[det]:
                run.append(h)
                continue
            if run:
                peak = max(run, key=lambda x: (x.every, x.peak_day))
                peak.day_from = min(x.day_from for x in run)
                peak.day_to = max(x.day_to for x in run)
                out.append(peak)
            run = [h] if h is not None else []
    return out


def _json_safe(v):
    """NaN or infinity is not JSON (Postgres rejects the whole run): store null instead."""
    if isinstance(v, dict):
        return {k: _json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_safe(x) for x in v]
    if isinstance(v, (float, np.floating)):
        return float(v) if np.isfinite(v) else None
    return v


def store(hits: list[Hit]) -> int:
    changed = 0
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            for h in _episodes(hits):
                gap = timedelta(days=EPISODE_GAP[h.detector])
                cur.execute("""SELECT id, every_days, day_from, day_to, peak_day, title FROM findings
                               WHERE detector = %s AND signal = %s AND direction = %s AND day_to >= %s AND day_from <= %s
                               ORDER BY day_to DESC LIMIT 1""",
                            (h.detector, h.signal.key, h.direction, h.day_from - gap, h.day_to + gap))
                old = cur.fetchone()
                vals = dict(detector=h.detector, signal=h.signal.key, kind=h.signal.kind, a=h.signal.a, b=h.signal.b,
                            dir=h.direction, d0=h.day_from, d1=h.day_to, pk=h.peak_day, value=h.value, base=h.baseline,
                            every=round(h.every, 2), beyond=h.beyond, hist=h.history, title=h.title, detail=h.detail,
                            chart=Jsonb(_json_safe(h.chart)) if h.chart else None, cat=h.signal.category)
                if old is None:
                    cur.execute("""INSERT INTO findings (detector, signal, signal_kind, series_id, other_series, category, direction,
                                       day_from, day_to, peak_day, value, baseline, every_days, beyond, history_days, title, detail, chart)
                                   VALUES (%(detector)s, %(signal)s, %(kind)s, %(a)s, %(b)s, %(cat)s, %(dir)s, %(d0)s, %(d1)s, %(pk)s,
                                       %(value)s, %(base)s, %(every)s, %(beyond)s, %(hist)s, %(title)s, %(detail)s, %(chart)s)""", vals)
                    changed += 1
                    continue
                d0, d1 = min(old["day_from"], h.day_from), max(old["day_to"], h.day_to)
                if h.every >= old["every_days"] or h.peak_day == old["peak_day"]:
                    # Rarer than before, or the same day recomputed with newer data: take the new text.
                    cur.execute("""UPDATE findings SET day_from=%(d0)s, day_to=%(d1)s, peak_day=%(pk)s, value=%(value)s,
                                       baseline=%(base)s, every_days=%(every)s, beyond=%(beyond)s, history_days=%(hist)s,
                                       title=%(title)s, detail=%(detail)s, chart=%(chart)s, updated_at=now()
                                   WHERE id=%(id)s AND (title IS DISTINCT FROM %(title)s OR day_to IS DISTINCT FROM %(d1)s
                                       OR day_from IS DISTINCT FROM %(d0)s OR every_days IS DISTINCT FROM %(every)s::real)""",
                                {**vals, "d0": d0, "d1": d1, "id": old["id"]})
                    changed += cur.rowcount
                elif d0 != old["day_from"] or d1 != old["day_to"]:
                    cur.execute("UPDATE findings SET day_from=%s, day_to=%s, updated_at=now() WHERE id=%s", (d0, d1, old["id"]))
                    changed += cur.rowcount
    return changed


FIRST_RUN_DAYS = 45   # the first run looks further back, so setups can preview a month of alerts


def run() -> tuple[int, list[str]]:
    """Collector job."""
    empty = not _rows("SELECT 1 FROM findings LIMIT 1")
    hits, info = detect(n_eval=FIRST_RUN_DAYS if empty else EVAL_DAYS)
    n = store(hits)
    log.info("detectors: %d signals, %d hits, %d findings changed (load %.1fs, total %.1fs)", info["signals"], len(hits), n,
             info["load_s"], info["total_s"])
    return n, []


def calibration(days: int = 180) -> dict:
    """Is 'about once every N days' honest? Evaluates every day of the last `days` days and compares how often each
    detector fired at each cut-off with what the cut-off promises (signals x directions x days / N).
    A ratio near 1 is calibrated; below 1 the detector is quieter than promised (its minimum-size rules)."""
    hits, _ = detect(n_eval=days)
    now = datetime.now(UTC)
    n_sig: dict[str, int] = {}
    for s in signals(now):
        for d in s.detectors:
            n_sig[d] = n_sig.get(d, 0) + 1
    rows = []
    for det in DETECTORS:
        dirs = 1 if det in ("volatility", "shape", "decouple") or det in _T.ONE_WAY else 2
        for cut in (10, 30, 90):
            fired = sum(1 for h in hits if h.detector == det and h.every >= cut)
            promised = n_sig.get(det, 0) * dirs * days / cut
            rows.append({"detector": det, "cut": cut, "fired": fired, "promised": round(promised),
                         "ratio": round(fired / promised, 2) if promised else 0.0})
    return {"days": days, "computed_at": now.isoformat(), "rows": rows}


# The other techniques register themselves into DETECTORS, EPISODE_GAP and SINGLE when this import completes.
from . import techniques as _T  # noqa: E402
