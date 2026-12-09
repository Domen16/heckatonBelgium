"""Evidence products: statistics and plots computed on request for one change (a "story"), for Laya to hand to the
specialist agents and for the inbox to show. Each product returns

    {"product", "title", "text", "numbers", "charts": [ChartSpec, ...]}

`text` states every number an agent may use (the verifier checks the agents' numbers against these texts); `charts`
use the chat's chart format (line, bar, histogram, profile), so the UI draws them with the same components. Plain
statistics: numpy, statsmodels (MSTL, ACF, PACF), ruptures (PELT), scipy (KS test). No LLM.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import numpy as np
from psycopg.rows import dict_row

from .. import db, outages as plants
from . import detectors as D, newsmatch, techniques as T
from .analysts import BXL

log = logging.getLogger(__name__)
UTC = timezone.utc
LOAD_DAYS = 130

PRODUCTS: dict[str, tuple[str, str]] = {
    "window": ("The graph around the change", "Hourly values over the days of the change and the 2 weeks before, against "
                                              "the 4 weeks before."),
    "decomposition": ("Trend and cycles (MSTL)", "The last 8 weeks split into trend, daily cycle, weekly cycle and the rest; "
                                                 "says which part changed."),
    "acf": ("Autocorrelation (ACF and PACF)", "How each hour depends on earlier hours (1 to 168 hours back), last 14 days "
                                              "against the 8 weeks before: persistence, daily and weekly cycle."),
    "distribution": ("Distribution of values", "Percentiles and histogram of hourly values, last 7 days against the 4 weeks "
                                               "before; Kolmogorov-Smirnov test."),
    "daily_profile": ("Average day", "Average value by hour of day, last 7 days against the 4 weeks before."),
    "changepoints": ("Change points (PELT)", "Where the daily average changed level over the last 120 days, with the "
                                             "level of each segment."),
    "band": ("Usual range for the time of week", "The last 14 days against the 10th to 90th percentile of the same hour "
                                                 "of the week over the 8 weeks before."),
    "correlations": ("Linked graphs", "Graphs that usually move with this one: correlation of hourly changes over the last "
                                      "7 days against 90 days, and which one leads."),
    "drivers": ("Drivers (regression)", "What explains the graph: for day-ahead prices residual load and neighbours' "
                                        "nuclear and wind output; otherwise its most linked graphs. Each driver's share "
                                        "of the change."),
    "related_changes": ("Other changes in those days", "What the detectors found on other graphs in the same days."),
    "outages": ("Power plant outages", "Unplanned outages, and planned ones that began or ended, in Belgium and its "
                                       "neighbours in those days (ENTSO-E)."),
    "news": ("News from those days", "Energy news about the topic from those days."),
    "history": ("Earlier episodes", "Earlier changes found on this graph in the last 13 months: when, which kind, how rare."),
}


def catalogue() -> list[dict]:
    return [{"id": k, "title": t, "text": d} for k, (t, d) in PRODUCTS.items()]


def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def _midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=BXL).astimezone(UTC)


@dataclass
class Target:
    """What a story is about: one graph (or a graph minus another), and its days."""
    a: str
    b: str | None
    kind: str                 # series | error | spread | pair | model | coupling | pack
    name: str
    unit: str
    category: str | None
    day_from: date
    day_to: date
    findings: list[int] = field(default_factory=list)
    signal: str = ""

    @property
    def minus(self) -> str | None:
        return self.b if self.kind in ("error", "spread") else None

    def as_dict(self) -> dict:
        return {"a": self.a, "b": self.b, "kind": self.kind, "name": self.name, "unit": self.unit, "category": self.category,
                "day_from": self.day_from.isoformat(), "day_to": self.day_to.isoformat(), "findings": self.findings,
                "signal": self.signal}


def target_from(f: dict, findings: list[int] | None = None, series: str | None = None) -> Target:
    """A Target from a finding row (the story's lead); `series` points it at another graph of the story instead."""
    a, b, kind = f["series_id"], f.get("other_series"), f.get("signal_kind") or "series"
    if series and series not in (a, b):
        a, b, kind = series, None, "series"
    meta = {r["id"]: r for r in _rows("SELECT id, name, unit, category FROM series WHERE id = ANY(%s)", ([a] + ([b] if b else []),))}
    m = meta.get(a, {"name": a, "unit": "", "category": None})
    name = m["name"]
    if kind == "error":
        name = f"{m['name']} minus its day-ahead forecast"
    elif kind == "spread" and b:
        name = f"{m['name']} minus {meta.get(b, {}).get('name', b)}"
    day_from, day_to = f["day_from"], f["day_to"]
    return Target(a, b, kind, name, m["unit"] or "", m["category"], day_from, day_to,
                  findings or ([f["id"]] if f.get("id") else []), f.get("signal") or a)


class Data:
    """Hourly values of the target (and of other graphs on request) over the LOAD_DAYS days to the story's end."""

    def __init__(self, t: Target):
        self.t = t
        end_day = max(t.day_to, t.day_from) + timedelta(days=1)
        start = _midnight(end_day - timedelta(days=LOAD_DAYS))
        end = _midnight(end_day)
        self.ax = D._axis(start, end)
        self.raw: dict[str, np.ndarray] = {}
        self.load([t.a] + ([t.b] if t.b else []))
        self.x = self.raw[t.a] - self.raw[t.b] if t.minus else self.raw[t.a]
        self.i_from = self.ax.days.index(t.day_from) if t.day_from in self.ax.days else len(self.ax.days) - 1
        self.i_to = self.ax.days.index(t.day_to) if t.day_to in self.ax.days else len(self.ax.days) - 1
        self.M = D._matrix(self.x, self.ax)

    def load(self, ids: list[str]) -> None:
        need = [i for i in ids if i not in self.raw]
        if need:
            self.raw.update(D._hourly(need, self.ax))

    def hours(self, d0: int, d1: int) -> np.ndarray:
        """Hour indices of local days d0..d1."""
        return np.flatnonzero((self.ax.day >= d0) & (self.ax.day <= d1))

    def ts(self, h: np.ndarray) -> list[int]:
        return [int(self.ax.start.timestamp()) + 3600 * int(k) for k in h]

    def daily(self, x: np.ndarray | None = None) -> np.ndarray:
        return T._daily(self.x if x is None else x, self.ax)


# ---------------------------------------------------------------- chart helpers

def _window(d: Data, d0: int, d1: int) -> list[str]:
    return [_midnight(d.ax.days[max(d0, 0)]).isoformat(), (_midnight(d.ax.days[min(d1, len(d.ax.days) - 1)]) + timedelta(days=1)).isoformat()]


def _r(v, k: int = 3):
    return None if v is None or not np.isfinite(v) else round(float(v), k)


def line(title: str, unit: str, window: list[str], series: list[dict], refs: list[float] | None = None) -> dict:
    out = []
    for i, s in enumerate(series):
        t, v = s["t"], s["v"]
        keep = [k for k in range(len(t)) if v[k] is not None and np.isfinite(v[k])]
        lo, hi = s.get("lo"), s.get("hi")
        out.append({"id": s.get("id", str(i)), "label": s["label"], "t": [int(t[k]) for k in keep],
                    "v": [_r(v[k]) for k in keep],
                    "lo": [_r(lo[k]) for k in keep] if lo is not None else None,
                    "hi": [_r(hi[k]) for k in keep] if hi is not None else None, "aggregated": lo is not None})
    return {"kind": "line", "n": 0, "title": title, "cite": "", "window": window, "unit": unit, "bucket_minutes": 60,
            "reference_lines": [float(x) for x in (refs or []) if x is not None and np.isfinite(x)][:3], "series": out}


def bar(title: str, unit: str, window: list[str], categories: list[str], series: list[tuple[str, list]], agg: str,
        group_by: str, refs: list[float] | None = None) -> dict:
    return {"kind": "bar", "n": 0, "title": title, "cite": "", "window": window, "unit": unit, "agg": agg, "group_by": group_by,
            "categories": categories, "series": [{"id": str(i), "label": lab, "v": [_r(x) for x in v]}
                                                 for i, (lab, v) in enumerate(series)],
            "reference_lines": [float(x) for x in (refs or [])]}


def profile(title: str, unit: str, window: list[str], series: list[tuple[str, list, list | None, list | None]]) -> dict:
    return {"kind": "profile", "n": 0, "title": title, "cite": "", "window": window, "unit": unit, "band": "10th to 90th percentile",
            "series": [{"id": str(i), "label": lab, "v": [_r(x) for x in v],
                        "lo": [_r(x) for x in lo] if lo is not None else [None] * 24,
                        "hi": [_r(x) for x in hi] if hi is not None else [None] * 24} for i, (lab, v, lo, hi) in enumerate(series)]}


def _span(d: Data, d0: int, d1: int) -> str:
    return D._span(d.ax.days[d0], d.ax.days[d1])


def _q(a: np.ndarray, qs) -> np.ndarray:
    a = a[np.isfinite(a)]
    return np.quantile(a, qs) if len(a) else np.full(len(qs), np.nan)


def _filled(x: np.ndarray) -> np.ndarray | None:
    """Linear interpolation over gaps of up to 6 hours; None if too much is missing."""
    ok = np.isfinite(x)
    if ok.mean() < 0.85:
        return None
    idx = np.arange(len(x))
    return np.interp(idx, idx[ok], x[ok])


# ---------------------------------------------------------------- products

def p_window(d: Data) -> dict:
    t, u = d.t, d.t.unit
    a, b = max(0, d.i_from - 14), d.i_to
    h = d.hours(a, b)
    story = d.hours(d.i_from, d.i_to)
    ref = d.hours(max(0, d.i_from - 28), d.i_from - 1)
    xs, xr = d.x[story], d.x[ref]
    with D._quiet():
        mean_s, mean_r = float(np.nanmean(xs)), float(np.nanmean(xr))
    p10, p50, p90 = _q(xr, [0.1, 0.5, 0.9])
    i_hi, i_lo = (int(story[np.nanargmax(xs)]), int(story[np.nanargmin(xs)])) if np.isfinite(xs).any() else (None, None)
    when = lambda k: datetime.fromtimestamp(d.ts([k])[0], UTC).astimezone(BXL).strftime("%a %d %b %H:00")  # noqa: E731
    text = (f"{t.name} from {_span(d, d.i_from, d.i_to)}: average {D.num(mean_s, u)}"
            + (f", highest {D.num(d.x[i_hi], u)} ({when(i_hi)}), lowest {D.num(d.x[i_lo], u)} ({when(i_lo)})" if i_hi is not None else "")
            + f". The 4 weeks before: average {D.num(mean_r, u)}, median {D.num(p50, u)}, 10th to 90th percentile "
              f"{D.num(p10, u)} to {D.num(p90, u)}.")
    chart = line(f"{t.name}: hourly", u, _window(d, a, b), [{"label": t.name, "t": d.ts(h), "v": list(d.x[h])}], [p50])
    return {"text": text, "numbers": {"mean": mean_s, "mean_before": mean_r, "p10_before": p10, "p50_before": p50,
                                      "p90_before": p90}, "charts": [chart]}


def p_decomposition(d: Data) -> dict:
    from statsmodels.tsa.seasonal import MSTL
    t, u = d.t, d.t.unit
    a = max(0, d.i_to - 55)
    h = d.hours(a, d.i_to)
    x = _filled(d.x[h])
    if x is None or len(x) < 24 * 28:
        return {"text": "Not enough data in the last 8 weeks for a decomposition (more than 15% missing).", "numbers": {},
                "charts": []}
    res = MSTL(x, periods=(24, 168), stl_kwargs={"robust": True}).fit()
    trend, resid = np.asarray(res.trend), np.asarray(res.resid)
    seas = np.asarray(res.seasonal)
    s24, s168 = seas[:, 0], seas[:, 1]
    day = d.ax.day[h]
    story = day >= d.i_from
    before = (day < d.i_from) & (day >= d.i_from - 28)
    if not story.any() or not before.any():
        return {"text": "The change is too close to the start of the data for a decomposition.", "numbers": {}, "charts": []}

    def amp(s, mask):
        days = np.unique(day[mask])
        vals = [np.ptp(s[day == k]) for k in days if (day == k).sum() >= 20]
        return float(np.mean(vals)) if vals else float("nan")
    tr_s, tr_b = float(trend[story].mean()), float(trend[before].mean())
    a24_s, a24_b = amp(s24, story), amp(s24, before)
    r_s, r_b = float(np.std(resid[story])), float(np.std(resid[before]))
    var = lambda v: float(np.var(v))  # noqa: E731
    f_s = max(0.0, 1 - var(resid) / max(var(s24 + s168 + resid), 1e-9))
    f_t = max(0.0, 1 - var(resid) / max(var(trend + resid), 1e-9))
    text = (f"MSTL decomposition of {t.name} over the 8 weeks to {D._d(t.day_to)} (daily and weekly cycles). Trend: "
            f"{D.num(tr_s, u)} on average during {_span(d, d.i_from, d.i_to)}, against {D.num(tr_b, u)} over the 4 weeks before "
            f"({T._signed(tr_s - tr_b, u)}). Daily cycle (peak to trough): {D.num(a24_s, u)} against {D.num(a24_b, u)}. "
            f"Rest after trend and cycles (standard deviation): {D.num(r_s, u)} against {D.num(r_b, u)}. Strength over the "
            f"8 weeks (0 to 1): trend {f_t:.2f}, cycles {f_s:.2f}.")
    ts = d.ts(h)
    w = _window(d, a, d.i_to)
    charts = [line(f"{t.name}: observed and trend (MSTL)", u, w, [{"label": "Observed", "t": ts, "v": list(x)},
                                                                   {"label": "Trend", "t": ts, "v": list(trend)}]),
              line(f"{t.name}: daily and weekly cycle, last 14 days", u, _window(d, d.i_to - 13, d.i_to),
                   [{"label": "Daily cycle", "t": ts[-336:], "v": list(s24[-336:])},
                    {"label": "Weekly cycle", "t": ts[-336:], "v": list(s168[-336:])}]),
              line(f"{t.name}: rest after trend and cycles", u, w, [{"label": "Rest", "t": ts, "v": list(resid)}], [0])]
    return {"text": text, "numbers": {"trend": tr_s, "trend_before": tr_b, "daily_cycle": a24_s, "daily_cycle_before": a24_b,
                                      "rest_sd": r_s, "rest_sd_before": r_b, "trend_strength": f_t, "cycle_strength": f_s},
            "charts": charts}


ACF_LAGS = [1, 2, 3, 6, 12, 24, 48, 72, 96, 120, 144, 168]


def p_acf(d: Data) -> dict:
    from statsmodels.tsa.stattools import acf, pacf
    t = d.t
    rec = _filled(d.x[d.hours(max(0, d.i_to - 13), d.i_to)])
    old = _filled(d.x[d.hours(max(0, d.i_to - 69), d.i_to - 14)])
    if rec is None or old is None or len(rec) < 24 * 10 or len(old) < 24 * 28:
        return {"text": "Not enough data for autocorrelation (more than 15% missing).", "numbers": {}, "charts": []}
    a_rec = acf(rec - rec.mean(), nlags=168, fft=True)
    a_old = acf(old - old.mean(), nlags=168, fft=True)
    p_rec = pacf(rec, nlags=26, method="ywm")
    conf = 1.96 / math.sqrt(len(rec))
    strong = [k for k in range(1, 27) if abs(p_rec[k]) > conf]
    pick = lambda arr, k: float(arr[k])  # noqa: E731
    text = (f"Autocorrelation of {t.name} (hourly), last 14 days to {D._d(t.day_to)} against the 8 weeks before: lag 1 hour "
            f"{pick(a_rec, 1):.2f} (before {pick(a_old, 1):.2f}), lag 24 hours {pick(a_rec, 24):.2f} (before {pick(a_old, 24):.2f}), "
            f"lag 168 hours {pick(a_rec, 168):.2f} (before {pick(a_old, 168):.2f}). Lag 1 measures persistence from hour to hour, "
            f"lag 24 the daily cycle, lag 168 the weekly cycle. Partial autocorrelation (last 14 days) beyond ±{conf:.2f} "
            f"(95% band) at lags {', '.join(str(k) for k in strong[:10]) or 'none'}.")
    w = _window(d, d.i_to - 69, d.i_to)
    charts = [bar(f"{t.name}: autocorrelation (ACF)", "r", w, [str(k) for k in ACF_LAGS],
                  [("8 weeks before", [a_old[k] for k in ACF_LAGS]), ("Last 14 days", [a_rec[k] for k in ACF_LAGS])],
                  "autocorrelation", "lag (hours)"),
              bar(f"{t.name}: partial autocorrelation (PACF), last 14 days", "r", _window(d, d.i_to - 13, d.i_to),
                  [str(k) for k in range(1, 27)], [("Last 14 days", list(p_rec[1:27]))], "partial autocorrelation",
                  "lag (hours)", [conf, -conf])]
    return {"text": text, "numbers": {f"acf{k}": float(a_rec[k]) for k in (1, 24, 168)}
            | {f"acf{k}_before": float(a_old[k]) for k in (1, 24, 168)} | {"pacf_band": conf}, "charts": charts}


def p_distribution(d: Data) -> dict:
    from scipy.stats import ks_2samp, skew
    t, u = d.t, d.t.unit
    a = d.x[d.hours(d.i_to - 6, d.i_to)]
    b = d.x[d.hours(d.i_to - 34, d.i_to - 7)]
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if len(a) < 48 or len(b) < 200:
        return {"text": "Not enough data for the distribution.", "numbers": {}, "charts": []}
    qs = [0.05, 0.25, 0.5, 0.75, 0.95]
    qa, qb = np.quantile(a, qs), np.quantile(b, qs)
    ks = ks_2samp(a, b)
    neg = ""
    if "€" in u:
        neg = f" Hours below zero: {int((a < 0).sum())} of {len(a)} (before {int((b < 0).sum())} of {len(b)})."
    text = (f"Hourly values of {t.name}, last 7 days to {D._d(t.day_to)} against the 4 weeks before: 5th percentile "
            f"{D.num(qa[0], u)} (before {D.num(qb[0], u)}), median {D.num(qa[2], u)} ({D.num(qb[2], u)}), 95th percentile "
            f"{D.num(qa[4], u)} ({D.num(qb[4], u)}); mean {D.num(a.mean(), u)} ({D.num(b.mean(), u)}), standard deviation "
            f"{D.num(a.std(), u)} ({D.num(b.std(), u)}), skewness {skew(a):.2f} ({skew(b):.2f}).{neg} Kolmogorov-Smirnov "
            f"statistic {ks.statistic:.2f}; hours are not independent, so its p-value ({ks.pvalue:.2g}) overstates certainty.")
    lo, hi = np.quantile(np.concatenate([a, b]), [0.01, 0.99])
    if hi <= lo:
        hi = lo + 1
    edges = np.linspace(lo, hi, 13)
    ha, _ = np.histogram(np.clip(a, lo, hi), edges)
    hb, _ = np.histogram(np.clip(b, lo, hi), edges)
    cats = [f"{D.num(edges[k])}–{D.num(edges[k + 1])}" for k in range(12)]
    w = _window(d, d.i_to - 34, d.i_to)
    charts = [bar(f"{t.name}: share of hours by value", "%", w, cats,
                  [("4 weeks before", list(100 * hb / hb.sum())), ("Last 7 days", list(100 * ha / ha.sum()))],
                  "share of hours", f"value ({u})")]
    return {"text": text, "numbers": {"p5": qa[0], "p50": qa[2], "p95": qa[4], "p5_before": qb[0], "p50_before": qb[2],
                                      "p95_before": qb[4], "ks": float(ks.statistic)}, "charts": charts}


def p_daily_profile(d: Data) -> dict:
    t, u = d.t, d.t.unit
    M = d.M
    rec = M[max(0, d.i_to - 6):d.i_to + 1]
    old = M[max(0, d.i_to - 34):max(0, d.i_to - 6)]
    with D._quiet():
        pr, po = np.nanmean(rec, axis=0), np.nanmean(old, axis=0)
        lo, hi = np.nanpercentile(old, 10, axis=0), np.nanpercentile(old, 90, axis=0)
    if np.isfinite(pr).sum() < 20 or np.isfinite(po).sum() < 20:
        return {"text": "Not enough data for the average day.", "numbers": {}, "charts": []}
    hr, lr, ho, lo_ = (int(np.nanargmax(pr)), int(np.nanargmin(pr)), int(np.nanargmax(po)), int(np.nanargmin(po)))
    text = (f"Average day of {t.name} (Brussels hours), last 7 days to {D._d(t.day_to)}: highest at {hr:02d}:00 "
            f"({D.num(pr[hr], u)}), lowest at {lr:02d}:00 ({D.num(pr[lr], u)}), swing {D.num(pr[hr] - pr[lr], u)}. The 4 weeks "
            f"before: highest at {ho:02d}:00 ({D.num(po[ho], u)}), lowest at {lo_:02d}:00 ({D.num(po[lo_], u)}), swing "
            f"{D.num(po[ho] - po[lo_], u)}. Largest difference by hour: {int(np.nanargmax(np.abs(pr - po))):02d}:00 "
            f"({T._signed(float((pr - po)[np.nanargmax(np.abs(pr - po))]), u)}).")
    chart = profile(f"{t.name}: average day", u, _window(d, d.i_to - 34, d.i_to),
                    [("4 weeks before", list(po), list(lo), list(hi)), ("Last 7 days", list(pr), None, None)])
    return {"text": text, "numbers": {"peak": pr[hr], "low": pr[lr], "peak_before": po[ho], "low_before": po[lo_]},
            "charts": [chart]}


def p_changepoints(d: Data) -> dict:
    import ruptures as rpt
    t, u = d.t, d.t.unit
    m = d.daily()[: d.i_to + 1]
    idx = np.flatnonzero(np.isfinite(m))
    if len(idx) < 30:
        return {"text": "Not enough daily data for change points.", "numbers": {}, "charts": []}
    y = m[idx]
    sigma = float(np.median(np.abs(np.diff(y))) / (0.6745 * math.sqrt(2))) or float(np.std(y)) or 1.0
    bkps = rpt.Pelt(model="l2", min_size=3, jump=1).fit(y.reshape(-1, 1)).predict(pen=3 * sigma ** 2 * math.log(len(y)))
    segs, s0 = [], 0
    for e in bkps:
        segs.append((s0, e, float(y[s0:e].mean())))
        s0 = e
    parts = []
    for a, b, mean in segs[-5:]:
        parts.append(f"{D._d(d.ax.days[idx[a]])} to {D._d(d.ax.days[idx[b - 1]])}: {D.num(mean, u)}")
    text = (f"Change points in the daily average of {t.name} over the last {len(y)} days (PELT, penalty 3σ²·log n): "
            f"{len(segs) - 1} change{'s' if len(segs) != 2 else ''}. Latest segments: " + "; ".join(parts) + ".")
    ts = [d.ax.ts(int(k)) + 43200 for k in idx]
    level = np.concatenate([[mean] * (b - a) for a, b, mean in segs])
    chart = line(f"{t.name}: daily average and change points", u, _window(d, int(idx[0]), d.i_to),
                 [{"label": "Daily average", "t": ts, "v": list(y)}, {"label": "Segment level (PELT)", "t": ts, "v": list(level)}])
    last = segs[-1]
    return {"text": text, "numbers": {"segments": len(segs), "last_level": last[2],
                                      "previous_level": segs[-2][2] if len(segs) > 1 else None}, "charts": [chart]}


def p_band(d: Data) -> dict:
    t, u = d.t, d.t.unit

    class _C:  # what techniques._weekly needs
        x = d.x
    med, _mad, lo, hi = T._weekly(_C())
    a = max(0, d.i_to - 13)
    h = d.hours(a, d.i_to)
    rows = []
    for k in range(max(a, d.i_to - 6), d.i_to + 1):
        hk = d.hours(k, k)
        ok = np.isfinite(d.x[hk]) & np.isfinite(lo[hk])
        if ok.sum() < 12:
            continue
        up, dn = int((d.x[hk][ok] > hi[hk][ok]).sum()), int((d.x[hk][ok] < lo[hk][ok]).sum())
        rows.append(f"{D._d(d.ax.days[k])} {up} above, {dn} below (of {int(ok.sum())})")
    text = (f"{t.name} against the usual range for each hour of the week (10th to 90th percentile of the same hour in the "
            f"8 weeks before; about 2 or 3 hours a day fall outside each side by chance). Hours outside, by day: "
            + ("; ".join(rows) if rows else "not enough data") + ".")
    chart = line(f"{t.name}: against the usual range for the time of week", u, _window(d, a, d.i_to),
                 [{"label": "Usual (median of the same hour, 8 weeks)", "t": d.ts(h), "v": list(med[h]), "lo": list(lo[h]),
                   "hi": list(hi[h])}, {"label": t.name, "t": d.ts(h), "v": list(d.x[h])}])
    return {"text": text, "numbers": {}, "charts": [chart]}


def _deseason(x: np.ndarray, hour: np.ndarray) -> np.ndarray:
    dx = np.diff(x)
    hh = hour[1:]
    for k in range(24):
        sel = hh == k
        with D._quiet():
            mu = np.nanmean(dx[sel])
        if np.isfinite(mu):
            dx[sel] -= mu
    return dx


def _corr(a: np.ndarray, b: np.ndarray) -> tuple[float, int]:
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 24:
        return float("nan"), int(ok.sum())
    a, b = a[ok] - a[ok].mean(), b[ok] - b[ok].mean()
    den = math.sqrt(float((a * a).sum() * (b * b).sum()))
    return (float((a * b).sum()) / den if den > 0 else float("nan")), int(ok.sum())


def p_correlations(d: Data) -> dict:
    t = d.t
    links = _rows("""SELECT l.a, l.b, l.r, l.lag_hours, s.name FROM series_links l JOIN series s ON s.id = CASE WHEN l.a = %(x)s
                     THEN l.b ELSE l.a END WHERE (l.a = %(x)s OR l.b = %(x)s) AND abs(l.r) >= 0.3 AND NOT (l.r >= 0.98 AND l.lag_hours = 0)
                     ORDER BY abs(l.r) DESC LIMIT 6""",
                  {"x": t.a})
    if t.b and t.kind in ("pair", "coupling") and not any(t.b in (r["a"], r["b"]) for r in links):
        nm = _rows("SELECT name FROM series WHERE id = %s", (t.b,))
        links.insert(0, {"a": t.a, "b": t.b, "r": float("nan"), "lag_hours": 0, "name": nm[0]["name"] if nm else t.b})
    if not links:
        return {"text": f"No graphs are linked to {t.name} (correlation of hourly changes of at least 0.3 over 90 days).",
                "numbers": {}, "charts": []}
    others = [r["b"] if r["a"] == t.a else r["a"] for r in links]
    d.load(others)
    hour = d.ax.hour
    dx = _deseason(d.raw[t.a], hour)
    rec = d.ax.day[1:] >= d.i_to - 6
    lines, cats, usual, now = [], [], [], []
    for r, o in zip(links, others):
        do = _deseason(d.raw[o], hour)
        r7, n7 = _corr(dx[rec], do[rec])
        r90, _ = _corr(dx, do)
        best, best_r = 0, r7
        for lag in range(-6, 7):
            if lag == 0:
                continue
            a_, b_ = (dx[:-lag], do[lag:]) if lag > 0 else (dx[-lag:], do[:lag])
            rr, _ = _corr(a_[rec[:len(a_)]], b_[rec[:len(b_)]])
            if np.isfinite(rr) and np.isfinite(best_r) and abs(rr) > abs(best_r) + 0.05:
                best, best_r = lag, rr
        lead = "" if best == 0 else (f"; strongest when {r['name']} is {abs(best)} h later" if best > 0
                                     else f"; strongest when {r['name']} is {abs(best)} h earlier")
        lines.append(f"{r['name']}: r = {r7:+.2f} over the last 7 days, {r90:+.2f} over {LOAD_DAYS} days{lead}")
        cats.append(r["name"])
        usual.append(r90)
        now.append(r7)
    text = (f"Correlation of hourly changes (daily pattern removed) between {t.name} and its linked graphs. "
            + "; ".join(lines) + ". Correlation shows co-movement, not cause.")
    chart = bar(f"{t.name}: correlation with linked graphs", "r", _window(d, d.i_to - 6, d.i_to), cats,
                [(f"{LOAD_DAYS} days", usual), ("Last 7 days", now)], "correlation of hourly changes", "graph")
    return {"text": text, "numbers": {c: n for c, n in zip(cats, now)}, "charts": [chart]}


ERRORS = {"Wind forecast error": {"be.wind.measured": 1, "be.wind.forecast_da": -1},
          "Solar forecast error": {"be.solar.measured": 1, "be.solar.forecast_da": -1},
          "Load forecast error": {"be.load.measured": 1, "be.load.forecast_da": -1}}
# Hourly driver models for graphs other than day-ahead prices (fitted on the 28 days before the change).
HOURLY_MODELS = {
    "be.imbalance.si": list(ERRORS.items()),
    "be.imbalance.si_1m": list(ERRORS.items()),
    "be.imbalance.ace": list(ERRORS.items()),
    "be.imbalance.price": [("System imbalance", {"be.imbalance.si": 1})],
    "be.flow.france": [("Day-ahead spread Belgium minus France", {"be.price.da": 1, "fr.price.da": -1})],
    "be.flow.netherlands": [("Day-ahead spread Belgium minus the Netherlands", {"be.price.da": 1, "nl.price.da": -1})],
    "be.flow.germany": [("Day-ahead spread Belgium minus Germany", {"be.price.da": 1, "de-lu.price.da": -1})],
}


def p_drivers(d: Data) -> dict:
    t, u = d.t, d.t.unit
    model = next((m for m in T.DRIVER_MODELS if m["target"] == t.a), None) if not t.minus else None
    hourly = model is None
    drivers = model["drivers"] if model else HOURLY_MODELS.get(t.a) if not t.minus else None
    if not drivers:
        return {"text": f"No driver model is set up for {t.name} (there are models for day-ahead prices, system imbalance, "
                        "the imbalance price and cross-border flows).", "numbers": {}, "charts": []}
    d.load(sorted({s for _, parts in drivers for s in parts}))
    labels = [lab for lab, _ in drivers]
    if hourly:
        X = np.column_stack([sum(w * d.raw[s] for s, w in parts.items()) for _, parts in drivers])
        y = d.x
        win = d.hours(d.i_from, d.i_to)
        rows = d.hours(max(0, d.i_from - 28), d.i_from - 1)
    else:
        X = np.column_stack([d.daily(sum(w * d.raw[s] for s, w in parts.items())) for _, parts in drivers])
        y = d.daily()
        win = np.arange(d.i_from, d.i_to + 1)
        rows = np.arange(max(0, d.i_from - 90), d.i_from)
    f = T.fit_drivers(y, X, rows)
    if f is None:
        return {"text": "Not enough overlapping daily data to fit the driver regression.", "numbers": {}, "charts": []}
    coef, sres, r2, used = f
    Xu = X[:, used]
    names = [lab for lab, k in zip(labels, used) if k]
    with D._quiet():
        act = float(np.nanmean(y[win]))
        fit = np.array([coef[0] + Xu[j] @ coef[1:] if np.isfinite(Xu[j]).all() else np.nan for j in range(len(y))])
        pred = float(np.nanmean(fit[win]))
        ref = d.hours(max(0, d.i_from - 28), d.i_from - 1) if hourly else np.arange(max(0, d.i_from - 28), d.i_from)
        dx = np.nanmean(Xu[win], axis=0) - np.nanmean(Xu[ref], axis=0)
        dy = float(np.nanmean(y[win]) - np.nanmean(y[ref]))
    contrib = coef[1:] * dx
    per = "; ".join(f"{nm}: {T._signed(float(c) * 1000, u)} per 1,000 MW" for nm, c in zip(names, coef[1:])) \
        if "€" in u and "€" not in "".join(names) else "; ".join(
            f"{nm}: {float(c):+.2f} {u} per {'€/MWh' if '€' in nm or 'spread' in nm.lower() else 'MW'}"
            for nm, c in zip(names, coef[1:]))
    share = ", ".join(f"{nm} {T._signed(float(c), u)}" for nm, c in sorted(zip(names, contrib), key=lambda z: -abs(z[1])))
    explained = (f"the drivers explain {D.num(pred, u)}" if np.isfinite(pred)
                 else "the drivers have no data for those days yet, so the model cannot say how much they explain")
    text = (f"Regression of the {'hourly values' if hourly else 'daily average'} of {t.name} on {', '.join(names)} over the "
            f"{'28' if hourly else '90'} days before {D._d(t.day_from)} "
            f"(R² {r2:.2f}, residual standard deviation {D.num(sres, u)}). Effects: {per}. During {_span(d, d.i_from, d.i_to)} "
            f"the average was {D.num(act, u)}; {explained}. Against the 4 weeks before it changed "
            f"{T._signed(dy, u)}: {share}; not explained {T._signed(dy - float(np.nansum(contrib)), u)}."
            + (" Gas and carbon prices are not in the model." if "€" in u else ""))
    if hourly:
        a = max(0, d.i_from - 13)
        h = d.hours(a, d.i_to)
        chart = line(f"{t.name}: hourly values and what the drivers explain", u, _window(d, a, d.i_to),
                     [{"label": t.name, "t": d.ts(h), "v": list(y[h])}, {"label": "Explained by drivers", "t": d.ts(h), "v": list(fit[h])}])
    else:
        a = max(0, d.i_from - 41)
        ts = [d.ax.ts(j) + 43200 for j in range(a, d.i_to + 1)]
        chart = line(f"{t.name}: daily average and what the drivers explain", u, _window(d, a, d.i_to),
                     [{"label": "Daily average", "t": ts, "v": list(y[a:d.i_to + 1])},
                      {"label": "Explained by drivers", "t": ts, "v": list(fit[a:d.i_to + 1])}])
    return {"text": text, "numbers": {"r2": r2, "actual": act, "explained": pred, "change": dy}
            | {f"share {nm}": float(c) for nm, c in zip(names, contrib)}, "charts": [chart]}


def p_related(d: Data) -> dict:
    t = d.t
    rows = _rows("""SELECT id, detector, signal, title, every_days, beyond, history_days FROM findings
                    WHERE day_to >= %s AND day_from <= %s AND every_days >= 10 AND NOT (id = ANY(%s)) AND signal <> %s
                    ORDER BY every_days DESC LIMIT 12""",
                 (t.day_from - timedelta(days=1), t.day_to + timedelta(days=1), t.findings or [0], t.signal))
    if not rows:
        return {"text": "No other change rarer than about once every 10 days was found on other graphs in those days.",
                "numbers": {}, "charts": []}
    lines = [f"{r['title']} ({D.rarity(r['every_days'], r['beyond'], r['history_days'])})" for r in rows]
    return {"text": "Other changes found in the same days, rarest first: " + "; ".join(lines) + ".",
            "numbers": {}, "charts": [], "refs": [{"id": r["id"], "detector": r["detector"], "title": r["title"],
                                                   "every_days": r["every_days"], "beyond": r["beyond"]} for r in rows]}


def p_outages(d: Data) -> dict:
    t = d.t
    zones = plants.zones_for([t.a] + ([t.b] if t.b else []), t.category)
    items = plants.around(zones, _midnight(t.day_from), _midnight(t.day_to) + timedelta(days=1), limit=8)
    covered = [z for z in zones if plants.covered(z, _midnight(t.day_from))]
    if not items:
        return {"text": f"No unplanned outage of at least {plants.MIN_MW} MW, and no planned one beginning or ending, was "
                        f"reported in {', '.join(plants.ZONE_LABEL.get(z, z) for z in covered) or 'the zones covered'} in those days.",
                "numbers": {}, "charts": []}
    lines = [plants.describe(o) for o in items]
    return {"text": "Power plant outages reported in those days (ENTSO-E): " + "; ".join(lines) + ".", "numbers": {},
            "charts": [], "items": [plants.as_dict(o) for o in items]}


def p_news(d: Data) -> dict:
    from .notify import CATEGORY_NEWS
    t = d.t
    topics, products = CATEGORY_NEWS.get(t.category or "", (["belgium"], []))
    start = _midnight(max(t.day_from, t.day_to - timedelta(days=3)))
    ranked = newsmatch.rank({"ts_start": start, "ts_end": _midnight(t.day_to) + timedelta(days=1)}, products, top=6,
                            topics=topics)["items"]
    news = [n for n in ranked if n["score"] > 1.0 and any(w.startswith(("products", "keywords")) for w in n["why"])]
    if not news:
        return {"text": "No news about this topic was found from those days.", "numbers": {}, "charts": []}
    lines = [f"\"{n['title']}\" ({n['source']}, {n['published_at']:%d %b})" if n.get("published_at") else f"\"{n['title']}\" ({n['source']})"
             for n in news]
    return {"text": "News from those days: " + "; ".join(lines) + ".", "numbers": {}, "charts": [],
            "items": [{"id": n["id"], "title": n["title"], "url": n["url"], "source": n["source"],
                       "published_at": n["published_at"].isoformat() if n.get("published_at") else None} for n in news]}


def p_history(d: Data) -> dict:
    t = d.t
    rows = _rows("""SELECT detector, count(*) AS n, max(every_days) AS rarest, max(day_to) AS last
                    FROM findings WHERE (series_id = %s OR other_series = %s) AND day_to < %s AND every_days >= 10
                    GROUP BY 1 ORDER BY 2 DESC""", (t.a, t.a, t.day_from))
    top = _rows("""SELECT title, day_from, every_days, beyond, history_days FROM findings WHERE (series_id = %s OR other_series = %s)
                   AND day_to < %s ORDER BY every_days DESC LIMIT 4""", (t.a, t.a, t.day_from))
    if not rows:
        return {"text": f"No earlier change rarer than about once every 10 days was found on {t.name} before "
                        f"{D._d(t.day_from)}.", "numbers": {}, "charts": []}
    per = ", ".join(f"{D.DETECTORS.get(r['detector'], (r['detector'],))[0].lower()} {r['n']}×" for r in rows)
    rare = "; ".join(f"{r['title']} ({r['day_from']:%d %b %Y}, {D.rarity(r['every_days'], r['beyond'], r['history_days'])})"
                     for r in top)
    return {"text": f"Earlier changes on {t.name} (rarer than about once every 10 days): {per}. Rarest: {rare}.",
            "numbers": {}, "charts": []}


FUNCS = {"window": p_window, "decomposition": p_decomposition, "acf": p_acf, "distribution": p_distribution,
         "daily_profile": p_daily_profile, "changepoints": p_changepoints, "band": p_band, "correlations": p_correlations,
         "drivers": p_drivers, "related_changes": p_related, "outages": p_outages, "news": p_news, "history": p_history}


class Bundle:
    """Evidence for one story, computed once per product and graph."""

    def __init__(self, t: Target):
        self.t = t
        self._data: dict[str, Data] = {}
        self.done: dict[str, dict] = {}

    def data(self, series: str | None = None) -> Data:
        key = series or self.t.a
        if key not in self._data:
            t = self.t if key == self.t.a else Target(key, None, "series", key, "", None, self.t.day_from, self.t.day_to,
                                                      self.t.findings, self.t.signal)
            if key != self.t.a:
                meta = _rows("SELECT name, unit, category FROM series WHERE id = %s", (key,))
                if not meta:
                    raise UnknownSeries(f"there is no series {key}; use list_series to find the right id")
                t.name, t.unit, t.category = meta[0]["name"], meta[0]["unit"] or "", meta[0]["category"]
            self._data[key] = Data(t)
        return self._data[key]

    def get(self, product: str, series: str | None = None) -> dict:
        if product not in FUNCS:
            raise ValueError(f"unknown product {product}; one of {sorted(FUNCS)}")
        key = f"{product}:{series or self.t.a}"
        if key in self.done:
            return self.done[key]
        try:
            out = FUNCS[product](self.data(series))
        except UnknownSeries as e:  # an agent guessed an id: tell it, no traceback in the log
            out = {"text": f"Could not compute: {e}", "numbers": {}, "charts": [], "error": True}
        except Exception as e:
            log.exception("evidence %s failed", key)
            out = {"text": f"Could not compute: {type(e).__name__}: {e}", "numbers": {}, "charts": [], "error": True}
        title = PRODUCTS[product][0]
        d = self._data.get(series or self.t.a)
        if d and (series and series != self.t.a):
            title = f"{title}: {d.t.name}"
        out = {"key": key, "product": product, "series": series or self.t.a, "title": title,
               **{k: _clean(v) for k, v in out.items()}}
        self.done[key] = out
        return out


class UnknownSeries(ValueError):
    pass


def _clean(v):
    """JSON-safe: numpy scalars to floats, NaN to None."""
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, (np.floating, float)):
        return None if not np.isfinite(v) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v
