"""More techniques for the change detectors (app/ai/detectors.py). Same contract as the first six: each computes one
statistic for every day of a graph's ~13 months, and a finding says how rare the latest value is in that history
("about once every N days"). Plain numpy (scipy for one tail probability); no LLM.

One graph
  cycle         Daily cycle: the swing between the average day's highest and lowest hour, last 7 days against the
                4 weeks before; also says when the peak hour moved.
  step          Lasting step: a change point in the daily average that has held for 4 to 14 days (two-sample t
                statistic at the best split of a 3-week window; weekends and holidays adjusted to working-day level).
  distribution  Spread of values: Wasserstein distance between the hourly values of the last 7 days and of the 4 weeks
                before, in units of the usual interquartile range; reports the 5th, 50th and 95th percentiles.
  band          Outside the usual range: one day's hours against the same hours of the week over the 8 weeks before
                (robust z: median and MAD of those 8 values).
  extremes      More extreme hours: hours beyond the 2.5% tails of the year before, counted over the last 7 days.
  persistence   Persistence: lag-1 autocorrelation of the deviations from the usual weekly pattern, last 7 days
                against the 4 weeks before (Fisher z difference).

Several graphs
  fundamentals  A day-ahead price against what its fundamentals explain: ridge regression of the daily average on
                residual load and neighbours' nuclear and wind output, fitted on the 90 days before the last 3.
                Also splits the change against the 4 weeks before into each driver's share.
  convergence   Market coupling: share of hours in which Belgium and a neighbour had the same day-ahead price.
  joint         Unusual combination: Mahalanobis distance of one day's averages over a field's graphs (a role pack)
                against the same kind of day in the 90 days before, as a chi-square tail probability; names the
                graphs that contribute most.
"""
from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as windows

from . import detectors as D

WEEK = 7
REF = D.REF
RECENT = D.RECENT
TAIL = 0.025

TECHNIQUES = {
    "cycle": ("Daily cycle changed", "The swing between the average day's highest and lowest hour over the last 7 days "
                                     "against the 4 weeks before."),
    "step": ("Lasting step", "A step in the daily average that has held for 4 to 14 days (change-point test over 3 weeks)."),
    "distribution": ("Different spread of values", "The hourly values of the last 7 days against the 4 weeks before "
                                                   "(Wasserstein distance between the two distributions)."),
    "band": ("Outside the usual range", "One day's hours against the same hours of the week over the 8 weeks before."),
    "extremes": ("More extreme hours", "Hours beyond the 2.5% tails of the year before, counted over the last 7 days."),
    "persistence": ("Persistence changed", "How much each hour's deviation from the usual weekly pattern carries into "
                                           "the next hour (autocorrelation), last 7 days against the 4 weeks before."),
    "fundamentals": ("Apart from fundamentals", "A day-ahead price against what residual load and neighbours' nuclear "
                                                "and wind output explain (regression over the 90 days before)."),
    "convergence": ("Price coupling changed", "Share of hours in which Belgium and a neighbour had the same day-ahead "
                                              "price, last 7 days against the 4 weeks before."),
    "joint": ("Unusual combination", "Several graphs of one field on one day together (Mahalanobis distance), against "
                                     "the same kind of day in the 90 days before."),
}
EPISODE_GAP = {"cycle": 3, "step": 4, "distribution": 3, "band": 1, "extremes": 3, "persistence": 3,
               "fundamentals": 2, "convergence": 3, "joint": 1}
ONE_WAY = {"distribution", "joint"}   # the statistic has no direction (calibrated on one tail)

NO_CYCLE = {"Outages", "FCR capacity"}
PERSISTENT = {"Imbalance", "Balancing (1 min)", "Prices", "Cross-border flows"}


def for_series(sid: str, category: str) -> tuple[str, ...]:
    """The new techniques that make sense for one graph."""
    if ".forecast" in sid:
        return ()
    out = ["step"]
    if category != "Outages":
        out += ["distribution", "band", "extremes"]
    if category not in NO_CYCLE:
        out.append("cycle")
    if category in PERSISTENT:
        out.append("persistence")
    return tuple(out)


FOR_ERROR = ("step", "distribution", "extremes", "persistence")
FOR_SPREAD = ("step", "distribution", "extremes")

# ---------------------------------------------------------------- role packs
# The graphs of one field, looked at together by the joint detector; each pack has a specialist agent (app/ai/agents.py).
ROLE_PACKS: dict[str, dict] = {
    "balancing": {"name": "Balancing", "agent": "balancing",
                  "series": ["be.imbalance.si", "be.imbalance.price", "be.imbalance.mip", "be.imbalance.mdp", "be.imbalance.ace"]},
    "dayahead": {"name": "Day-ahead prices", "agent": "prices",
                 "series": ["be.price.da", "nl.price.da", "fr.price.da", "de-lu.price.da"]},
    "renewables": {"name": "Renewables and load", "agent": "renewables",
                   "series": ["be.wind.measured", "be.solar.measured", "be.load.measured", "de-lu.gen.wind", "nl.gen.wind"]},
    "grid": {"name": "Cross-border flows", "agent": "grid",
             "series": ["be.flow.france", "be.flow.netherlands", "be.flow.germany", "be.flow.united-kingdom",
                        "be.flow.luxembourg"]},
    "reserves": {"name": "Reserves", "agent": "reserves",
                 "series": ["fcr.be.price", "fcr.cb.price", "fcr.be.demand", "be.balancing.afrr_up_1m",
                            "be.balancing.afrr_down_1m"]},
    "supply": {"name": "Neighbours' supply", "agent": "grid",
               "series": ["fr.gen.nuclear", "de-lu.gen.wind", "de-lu.gen.lignite", "de-lu.gen.gas", "nl.gen.gas",
                          "fr.gen.hydro"]},
}

# Day-ahead price against its fundamentals. Each driver is a sum of graphs with signs. Gas and carbon prices are not
# collected, so their moves show up as unexplained.
DRIVER_MODELS = [
    {"key": "be", "target": "be.price.da", "label": "Belgian day-ahead price", "drivers": [
        ("Residual load in Belgium", {"be.load.measured": 1, "be.wind.measured": -1, "be.solar.measured": -1}),
        ("French nuclear output", {"fr.gen.nuclear": 1}),
        ("German wind output", {"de-lu.gen.wind": 1}),
        ("Dutch wind output", {"nl.gen.wind": 1})]},
    {"key": "fr", "target": "fr.price.da", "label": "French day-ahead price", "drivers": [
        ("French nuclear output", {"fr.gen.nuclear": 1}),
        ("French wind and solar output", {"fr.gen.wind": 1, "fr.gen.solar": 1}),
        ("German wind output", {"de-lu.gen.wind": 1})]},
    {"key": "nl", "target": "nl.price.da", "label": "Dutch day-ahead price", "drivers": [
        ("Dutch wind and solar output", {"nl.gen.wind": 1, "nl.gen.solar": 1}),
        ("German wind output", {"de-lu.gen.wind": 1}),
        ("Residual load in Belgium", {"be.load.measured": 1, "be.wind.measured": -1, "be.solar.measured": -1})]},
]
COUPLING = [("be.price.da", "nl.price.da", "the Netherlands"), ("be.price.da", "fr.price.da", "France"),
            ("be.price.da", "de-lu.price.da", "Germany")]
SAME_PRICE = 0.05   # €/MWh: hourly averages this close count as the same price


def multi_signals(ok: dict[str, dict]) -> list[D.Signal]:
    """Signals over several graphs. ok: fresh graphs with enough history (id -> row with name, unit, category)."""
    out: list[D.Signal] = []
    for m in DRIVER_MODELS:
        if m["target"] not in ok:
            continue
        drivers = [(label, parts) for label, parts in m["drivers"] if all(s in ok for s in parts)]
        if len(drivers) < 2:
            continue
        members = tuple(sorted({s for _, parts in drivers for s in parts}))
        out.append(D.Signal(f"fund:{m['key']}", "model", m["target"], None, f"{m['label']} against its fundamentals",
                            ok[m["target"]]["unit"], "Prices", ("fundamentals",), members=members,
                            extra={"label": m["label"], "drivers": drivers}))
    for a, b, label in COUPLING:
        if a in ok and b in ok:
            out.append(D.Signal(f"conv:{a}~{b}", "coupling", a, b, f"Same day-ahead price in Belgium and {label}", "%",
                                "Prices", ("convergence",), extra={"label": label}))
    for key, p in ROLE_PACKS.items():
        members = tuple(s for s in p["series"] if s in ok)
        if len(members) >= 3:
            out.append(D.Signal(f"pack:{key}", "pack", members[0], None, p["name"], "sd",
                                ok[members[0]]["category"], ("joint",), members=members,
                                extra={"pack": key, "names": {s: ok[s]["name"] for s in members},
                                       "units": {s: ok[s]["unit"] for s in members},
                                       "categories": {s: ok[s]["category"] for s in members}}))
    return out


# ---------------------------------------------------------------- helpers

def _roll(a: np.ndarray, w: int) -> np.ndarray:
    """R[i] = sum of a[i-w+1 .. i]; NaN where the window does not fit."""
    c = np.concatenate([[0.0], np.cumsum(a, dtype=float)])
    out = np.full(len(a), np.nan)
    if len(a) >= w:
        out[w - 1:] = c[w:] - c[:-w]
    return out


def _lag(a: np.ndarray, k: int) -> np.ndarray:
    """Value at i is a[i-k]."""
    out = np.full(len(a), np.nan)
    if 0 < k < len(a):
        out[k:] = a[:-k]
    return out


def _day_sums(v: np.ndarray, ax: D.Axis) -> tuple[np.ndarray, np.ndarray]:
    n_days = len(ax.days)
    ok = np.isfinite(v)
    s, n = np.zeros(n_days), np.zeros(n_days)
    np.add.at(s, ax.day[: len(v)][ok], v[ok])
    np.add.at(n, ax.day[: len(v)][ok], 1)
    return s, n


def _nanq(Bs: np.ndarray, cnt: np.ndarray, q: float) -> np.ndarray:
    """Quantile q (linear interpolation) of each column of Bs, sorted along axis 0 with NaN last; cnt finite per column.
    Much faster than np.nanpercentile on many short columns."""
    pos = q * np.maximum(cnt - 1, 0)
    i0 = np.floor(pos).astype(int)
    i1 = np.minimum(i0 + 1, np.maximum(cnt - 1, 0))
    f = pos - i0
    a = np.take_along_axis(Bs, i0[None, :], axis=0)[0]
    b = np.take_along_axis(Bs, i1[None, :], axis=0)[0]
    out = a + f * (b - a)
    out[cnt == 0] = np.nan
    return out


def _weekly(c: D.Ctx) -> tuple[np.ndarray, ...]:
    """Per hour: median, MAD, 10th and 90th percentile of the same hour of the week over the 8 weeks before."""
    got = getattr(c, "_weekly", None)
    if got is not None:
        return got
    x, n = c.x, len(c.x)
    B = np.full((8, n), np.nan)
    for k in range(1, 9):
        s = 168 * k
        if s < n:
            B[k - 1, s:] = x[:-s]
    cnt = np.isfinite(B).sum(axis=0)
    Bs = np.sort(B, axis=0)   # NaN last
    with D._quiet():
        med = _nanq(Bs, cnt, 0.5)
        mad = _nanq(np.sort(np.abs(B - med), axis=0), cnt, 0.5) * 1.4826
        lo, hi = _nanq(Bs, cnt, 0.1), _nanq(Bs, cnt, 0.9)
    bad = cnt < 5
    for a in (med, mad, lo, hi):
        a[bad] = np.nan
    c._weekly = (med, mad, lo, hi)
    return c._weekly


def _signed(v: float, unit: str = "") -> str:
    return ("+" if v > 0 and D.num(v).strip("0.,−") else "") + D.num(v, unit)


def _pct(v: float) -> str:
    return f"{100 * v:.0f}%"


def _r3(a) -> list:
    return [None if x is None or not np.isfinite(x) else round(float(x), 3) for x in a]


def _day_label(d) -> str:
    return f"{d:%a} {d.day}"


def _bars(unit: str, categories: list[str], series: list[tuple[str, list]]) -> dict:
    return {"type": "bars", "unit": unit, "categories": categories,
            "series": [{"label": label, "v": _r3(v)} for label, v in series]}


def _what(c: D.Ctx) -> str:
    return c.sig.name.split(" (")[0] if c.sig.kind == "error" else c.sig.name


# ---------------------------------------------------------------- one graph

def cycle(c: D.Ctx) -> list[D.Hit]:
    n_days = len(c.ax.days)
    if n_days < REF + WEEK + 5:
        return []
    M = np.where(c.complete[:, None], c.M, np.nan)
    with D._quiet():
        P7 = np.nanmean(windows(M, WEEK, axis=0), axis=2)     # row j: days j .. j+6
        P28 = np.nanmean(windows(M, REF, axis=0), axis=2)     # row j: days j .. j+27
    n7, n28 = _roll(c.complete.astype(float), WEEK), _roll(c.complete.astype(float), REF)
    S, A7, A28 = (np.full(n_days, np.nan) for _ in range(3))
    for i in range(REF + WEEK - 1, n_days):
        if n7[i] < 5 or n28[i - WEEK] < 20:
            continue
        p7, p28 = P7[i - WEEK + 1], P28[i - WEEK - REF + 1]
        if np.isfinite(p7).sum() < 20 or np.isfinite(p28).sum() < 20:
            continue
        a7, a28 = float(np.nanmax(p7) - np.nanmin(p7)), float(np.nanmax(p28) - np.nanmin(p28))
        if a28 < 0.15 * c.range or a7 <= 0:
            continue
        S[i], A7[i], A28[i] = math.log(a7 / a28), a7, a28
    last = c.last_complete()
    out: list[D.Hit] = []
    if last is None:
        return out
    for i in c.eval_days(last):
        if not np.isfinite(S[i]) or abs(S[i]) < math.log(1.3):
            continue
        up = S[i] > 0
        every, beyond, n = D._every(S[:i - WEEK + 1], S[i], up)
        if every < D.KEEP:
            continue
        p7, p28 = P7[i - WEEK + 1], P28[i - WEEK - REF + 1]
        hi7, lo7, hi28, lo28 = (int(np.nanargmax(p7)), int(np.nanargmin(p7)), int(np.nanargmax(p28)), int(np.nanargmin(p28)))
        d0, d1 = c.ax.days[i - WEEK + 1], c.ax.days[i]
        u = c.sig.unit
        moved = (f" The highest hour moved from {hi28:02d}:00 to {hi7:02d}:00." if min(abs(hi7 - hi28), 24 - abs(hi7 - hi28)) >= 2
                 else "")
        title = f"{_what(c)}: daily swing {A7[i] / A28[i]:.1f}× the usual, {D._span(d0, d1)}"
        detail = (f"From {D._span(d0, d1)} the average day swung {D.num(A7[i], u)} between its lowest hour ({lo7:02d}:00) and "
                  f"its highest ({hi7:02d}:00), against {D.num(A28[i], u)} in the 4 weeks before ({lo28:02d}:00 to "
                  f"{hi28:02d}:00).{moved} A {'stronger' if up else 'weaker'} daily cycle like this "
                  f"{D.happens(every, beyond, n)}.")
        ref = M[i - WEEK - REF + 1:i - WEEK + 1]
        with D._quiet():
            lo, hi = np.nanpercentile(ref, 10, axis=0), np.nanpercentile(ref, 90, axis=0)
        chart = {"type": "profile", "unit": u, "lines": [
            {"label": "4 weeks before (average day)", "v": _r3(p28), "lo": _r3(lo), "hi": _r3(hi)},
            {"label": f"Last 7 days to {D._d(d1)}", "v": _r3(p7)}]}
        out.append(D.Hit("cycle", c.sig, 1 if up else -1, d0, d1, d1, float(A7[i]), float(A28[i]), every, beyond, n,
                         title, detail, chart))
    return out


STEP_W, STEP_AFTER, STEP_BEFORE = 21, (4, 14), 7


def _working_level(c: D.Ctx) -> np.ndarray:
    """Daily averages with weekends and holidays moved to the working-day level of the 8 weeks before."""
    m, off = c.m, c.ax.off
    adj = m.copy()
    fin = np.isfinite(m)
    for d in np.flatnonzero(fin & off):
        lo = max(0, d - 56)
        a = m[lo:d][fin[lo:d] & off[lo:d]]
        b = m[lo:d][fin[lo:d] & ~off[lo:d]]
        if len(a) >= 4 and len(b) >= 10:
            adj[d] = m[d] - (float(np.median(a)) - float(np.median(b)))
    return adj


def step(c: D.Ctx) -> list[D.Hit]:
    n_days = len(c.m)
    if n_days < STEP_W + D.MIN_HISTORY:
        return []
    adj = _working_level(c)
    fin = np.isfinite(adj)
    v = np.where(fin, adj, 0.0)
    cs = np.concatenate([[0.0], np.cumsum(v)])
    cq = np.concatenate([[0.0], np.cumsum(v * v)])
    cn = np.concatenate([[0.0], np.cumsum(fin.astype(float))])
    idx = np.arange(n_days)
    start = np.maximum(idx - STEP_W + 1, 0)
    floor = 0.02 * c.sd
    best_t = np.zeros(n_days)
    best_L = np.zeros(n_days, dtype=int)
    with D._quiet():
        for L in range(STEP_AFTER[0], STEP_AFTER[1] + 1):
            k = np.maximum(idx - L + 1, 0)
            s1, q1, n1 = cs[k] - cs[start], cq[k] - cq[start], cn[k] - cn[start]
            s2, q2, n2 = cs[idx + 1] - cs[k], cq[idx + 1] - cq[k], cn[idx + 1] - cn[k]
            m1, m2 = s1 / n1, s2 / n2
            sse = (q1 - n1 * m1 ** 2) + (q2 - n2 * m2 ** 2)
            sp = np.maximum(np.sqrt(np.maximum(sse, 0) / np.maximum(n1 + n2 - 2, 1)), floor)
            t = (m2 - m1) / sp * np.sqrt(n1 * n2 / (n1 + n2))
            ok = (idx >= STEP_W - 1) & (n1 >= STEP_W - L - 2) & (n1 >= STEP_BEFORE - 1) & (n2 >= L - 1) & np.isfinite(t)
            better = ok & (np.abs(t) > np.abs(best_t))
            best_t[better], best_L[better] = t[better], L
    S = np.where(best_L > 0, best_t, np.nan)
    last = c.last_complete()
    out: list[D.Hit] = []
    if last is None:
        return out
    for i in c.eval_days(last):
        if not np.isfinite(S[i]):
            continue
        L = int(best_L[i])
        k, s0 = i - L + 1, i - STEP_W + 1
        with D._quiet():
            before, after = float(np.nanmean(c.m[s0:k])), float(np.nanmean(c.m[k:i + 1]))
        if not (np.isfinite(before) and np.isfinite(after)) or abs(after - before) < 0.2 * c.sd \
                or np.sign(after - before) != np.sign(S[i]):
            continue
        up = S[i] > 0
        every, beyond, n = D._every(S[:i - STEP_W + 1], S[i], up)
        if every < D.KEEP:
            continue
        dk, d1, ds = c.ax.days[k], c.ax.days[i], c.ax.days[s0]
        u = c.sig.unit
        title = f"{_what(c)} {'stepped up' if up else 'stepped down'} {D.num(abs(after - before), u)} since {D._d(dk)}"
        detail = (f"Since {D._d(dk)} ({L} days to {D._d(d1)}) the daily average has been {D.num(after, u)}, against "
                  f"{D.num(before, u)} from {D._d(ds)} ({_signed(after - before, u)}). A change-point test over the 3 weeks "
                  f"(weekends and holidays adjusted to working-day level) puts the break on {D._d(dk)} (t = {abs(S[i]):.1f}). "
                  f"A step this clear {D.happens(every, beyond, n)}.")
        t0 = lambda j: c.ax.ts(j) + 43200  # noqa: E731
        segs = [{"label": "Average before", "t": [t0(s0), t0(k - 1)], "v": [round(before, 3)] * 2, "dash": True},
                {"label": "Average since", "t": [t0(k), t0(i)], "v": [round(after, 3)] * 2, "dash": True}]
        chart = c.daily_chart(c.m, i, "Daily average", u, [], (k, i), segs)
        out.append(D.Hit("step", c.sig, 1 if up else -1, dk, d1, d1, after, before, every, beyond, n, title, detail, chart))
    return out


QS = np.linspace(0.02, 0.98, 25)
SHOW_Q = [0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95]


def distribution(c: D.Ctx) -> list[D.Hit]:
    n_days = len(c.ax.days)
    if n_days < REF + WEEK + D.MIN_HISTORY:
        return []
    M = np.where(c.complete[:, None], c.M, np.nan)
    S, W1, SG = (np.full(n_days, np.nan) for _ in range(3))
    for i in range(REF + WEEK - 1, n_days):
        a = M[i - WEEK + 1:i + 1].ravel()
        b = M[i - WEEK - REF + 1:i - WEEK + 1].ravel()
        a, b = a[np.isfinite(a)], b[np.isfinite(b)]
        if len(a) < 120 or len(b) < 480:
            continue
        qa, qb = np.quantile(a, QS), np.quantile(b, QS)
        scale = max(float(qb[18] - qb[6]), 0.05 * c.range)
        W1[i] = float(np.mean(np.abs(qa - qb)))
        S[i] = W1[i] / scale
        SG[i] = float(np.mean(qa - qb))
    last = c.last_complete()
    out: list[D.Hit] = []
    if last is None:
        return out
    for i in c.eval_days(last):
        if not np.isfinite(S[i]) or S[i] < 0.25 or W1[i] < 0.05 * c.range:
            continue
        every, beyond, n = D._every(S[:i - WEEK + 1], S[i], True)
        if every < D.KEEP:
            continue
        a = M[i - WEEK + 1:i + 1].ravel()
        b = M[i - WEEK - REF + 1:i - WEEK + 1].ravel()
        a, b = a[np.isfinite(a)], b[np.isfinite(b)]
        qa, qb = np.quantile(a, SHOW_Q), np.quantile(b, SHOW_Q)
        iqr_a, iqr_b = qa[4] - qa[2], qb[4] - qb[2]
        d0, d1 = c.ax.days[i - WEEK + 1], c.ax.days[i]
        u = c.sig.unit
        if abs(SG[i]) >= 0.5 * W1[i]:
            how = "higher" if SG[i] > 0 else "lower"
        else:
            how = "wider" if iqr_a > iqr_b else "narrower"
        title = f"{_what(c)}: values {how} than usual, {D._span(d0, d1)}"
        detail = (f"Hourly values from {D._span(d0, d1)} against the 4 weeks before: 5th percentile {D.num(qb[0], u)} → "
                  f"{D.num(qa[0], u)}, median {D.num(qb[3], u)} → {D.num(qa[3], u)}, 95th percentile {D.num(qb[6], u)} → "
                  f"{D.num(qa[6], u)}; middle half {D.num(iqr_b, u)} wide → {D.num(iqr_a, u)}. Wasserstein distance "
                  f"{D.num(W1[i], u)}. A difference between the two distributions this large {D.happens(every, beyond, n)}.")
        chart = _bars(u, ["5%", "10%", "25%", "median", "75%", "90%", "95%"],
                      [("4 weeks before", list(qb)), (f"Last 7 days to {D._d(d1)}", list(qa))])
        out.append(D.Hit("distribution", c.sig, 1 if SG[i] >= 0 else -1, d0, d1, d1, float(W1[i]), None, every, beyond, n,
                         title, detail, chart))
    return out


def band(c: D.Ctx) -> list[D.Hit]:
    med, mad, lo, hi = _weekly(c)
    with D._quiet():
        scale = np.maximum(mad, 0.02 * c.range)
        z = np.clip((c.x - med) / scale, -8, 8)
        above = np.where(np.isfinite(z), (c.x > hi).astype(float), np.nan)
        below = np.where(np.isfinite(z), (c.x < lo).astype(float), np.nan)
    zs, zn = _day_sums(z, c.ax)
    ab, _ = _day_sums(above, c.ax)
    be, _ = _day_sums(below, c.ax)
    with D._quiet():
        S = np.where((zn >= 20) & c.complete, zs / np.maximum(zn, 1), np.nan)
    last = c.last_complete()
    out: list[D.Hit] = []
    if last is None:
        return out
    for i in c.eval_days(last):
        if not np.isfinite(S[i]) or abs(S[i]) < 1.0:
            continue
        up = S[i] > 0
        k = ab[i] if up else be[i]
        if k < 0.5 * zn[i]:
            continue
        every, beyond, n = D._every(S[:i], S[i], up)
        if every < D.KEEP:
            continue
        d, u = c.ax.days[i], c.sig.unit
        title = f"{_what(c)} {'above' if up else 'below'} its usual range for the time of week on {D._d(d)}"
        detail = (f"On {D._d(d)}, {int(k)} of {int(zn[i])} hours were {'above' if up else 'below'} the usual range for their "
                  f"hour of the week (10th to 90th percentile of the same hour in the 8 weeks before); on average "
                  f"{abs(S[i]):.1f} robust standard deviations {'above' if up else 'below'} the median. A day this far "
                  f"{'above' if up else 'below'} its weekly pattern {D.happens(every, beyond, n)}.")
        lo_d = max(0, i - 13)
        hs = [h for h in range(c.ax.n) if lo_d <= c.ax.day[h] <= i]
        ts = [int(c.ax.start.timestamp()) + 3600 * h for h in hs]
        pick = lambda arr: [(t, round(float(arr[h]), 3)) for t, h in zip(ts, hs) if np.isfinite(arr[h])]  # noqa: E731
        act, usual = pick(c.x), pick(med)
        chart = {"type": "time", "unit": u, "lines": [
            {"label": "Hourly average", "t": [t for t, _ in act], "v": [v for _, v in act]},
            {"label": "Usual for the hour of the week (median of 8 weeks)", "t": [t for t, _ in usual],
             "v": [v for _, v in usual], "dash": True}],
            "ref": [], "highlight": [c.ax.ts(i), c.ax.ts(i) + 86400]}
        out.append(D.Hit("band", c.sig, 1 if up else -1, d, d, d, float(S[i]), None, every, beyond, n, title, detail, chart))
    return out


def extremes(c: D.Ctx) -> list[D.Hit]:
    n_days = len(c.ax.days)
    M = c.M
    lo_t, hi_t = np.full(n_days, np.nan), np.full(n_days, np.nan)
    for i in range(0, n_days):
        if i % 7 and i > 0:
            lo_t[i], hi_t[i] = lo_t[i - 1], hi_t[i - 1]
            continue
        h = M[max(0, i - 372):max(0, i - WEEK + 1)].ravel()
        h = h[np.isfinite(h)]
        if len(h) >= 60 * 24:
            lo_t[i], hi_t[i] = np.quantile(h, [TAIL, 1 - TAIL])
    if not np.isfinite(hi_t).any():
        return []
    R = {1: np.full(n_days, np.nan), -1: np.full(n_days, np.nan)}
    K = {1: np.zeros(n_days), -1: np.zeros(n_days)}
    N = np.zeros(n_days)
    for i in range(WEEK - 1, n_days):
        if not np.isfinite(hi_t[i]):
            continue
        w = M[i - WEEK + 1:i + 1]
        n = int(np.isfinite(w).sum())
        if n < 120:
            continue
        with D._quiet():
            K[1][i], K[-1][i] = float((w > hi_t[i]).sum()), float((w < lo_t[i]).sum())
        N[i] = n
        R[1][i], R[-1][i] = K[1][i] / n, K[-1][i] / n
    last = c.last_complete()
    out: list[D.Hit] = []
    if last is None:
        return out
    for i in c.eval_days(last):
        for sgn in (1, -1):
            r, k = R[sgn][i], K[sgn][i]
            if not np.isfinite(r) or k < 8 or r < 3 * TAIL:
                continue
            every, beyond, n = D._every(R[sgn][:i - WEEK + 1], r, True)
            if every < D.KEEP:
                continue
            thr = hi_t[i] if sgn > 0 else lo_t[i]
            d0, d1 = c.ax.days[i - WEEK + 1], c.ax.days[i]
            u = c.sig.unit
            word = "above" if sgn > 0 else "below"
            w = M[i - WEEK + 1:i + 1]
            neg = ""
            if sgn < 0 and "€" in u and thr > 0:
                with D._quiet():
                    nn = int((w < 0).sum())
                if nn:
                    neg = f" ({nn} of them below zero)"
            title = f"{_what(c)}: {int(k)} hours {word} {D.num(thr, u)} in 7 days, to {D._d(d1)}"
            detail = (f"{int(k)} of {int(N[i])} hours from {D._span(d0, d1)} were {word} {D.num(thr, u)}{neg}. That level is the "
                      f"{'top' if sgn > 0 else 'bottom'} 2.5% of hourly values in the year before, so about "
                      f"{2.5 * N[i] / 100:.0f} such hours are expected in 7 days. A count this high "
                      f"{D.happens(every, beyond, n)}.")
            days = list(range(max(0, i - 27), i + 1))
            with D._quiet():
                counts = [float((M[j] > thr).sum()) if sgn > 0 else float((M[j] < thr).sum()) for j in days]
            chart = _bars("h", [_day_label(c.ax.days[j]) for j in days], [(f"Hours {word} {D.num(thr, u)}", counts)])
            out.append(D.Hit("extremes", c.sig, sgn, d0, d1, d1, float(k), float(TAIL * N[i]), every, beyond, n,
                             title, detail, chart))
    return out


def persistence(c: D.Ctx) -> list[D.Hit]:
    med = _weekly(c)[0]
    r = c.x - med
    a, b = r[:-1], r[1:]
    ok = np.isfinite(a) & np.isfinite(b)
    day = c.ax.day[:-1][ok]
    n_days = len(c.ax.days)
    sums = {}
    for name, v in (("n", np.ones(ok.sum())), ("a", a[ok]), ("b", b[ok]), ("aa", a[ok] ** 2), ("bb", b[ok] ** 2),
                    ("ab", a[ok] * b[ok])):
        s = np.zeros(n_days)
        np.add.at(s, day, v)
        sums[name] = s

    def corr(w: int, lag: int) -> tuple[np.ndarray, np.ndarray]:
        R = {k: _lag(_roll(v, w), lag) if lag else _roll(v, w) for k, v in sums.items()}
        with D._quiet():
            num = R["n"] * R["ab"] - R["a"] * R["b"]
            den = np.sqrt((R["n"] * R["aa"] - R["a"] ** 2) * (R["n"] * R["bb"] - R["b"] ** 2))
            return num / den, R["n"]
    r7, n7 = corr(WEEK, 0)
    r28, n28 = corr(REF, WEEK)
    with D._quiet():
        S = np.where((n7 >= 120) & (n28 >= 480), np.arctanh(np.clip(r7, -0.995, 0.995)) - np.arctanh(np.clip(r28, -0.995, 0.995)),
                     np.nan)
    last = c.last_complete()
    out: list[D.Hit] = []
    if last is None:
        return out
    for i in c.eval_days(last):
        if not np.isfinite(S[i]) or abs(r7[i] - r28[i]) < 0.15:
            continue
        up = S[i] > 0
        every, beyond, n = D._every(S[:i - WEEK + 1], S[i], up)
        if every < D.KEEP:
            continue
        d0, d1 = c.ax.days[i - WEEK + 1], c.ax.days[i]
        title = (f"{_what(c)}: deviations {'last longer' if up else 'fade faster'} than usual, {D._span(d0, d1)}")
        detail = (f"From {D._span(d0, d1)}, an hour's deviation from the usual pattern for that hour of the week carried into "
                  f"the next hour with autocorrelation {r7[i]:.2f}, against {r28[i]:.2f} in the 4 weeks before: deviations "
                  f"{'last longer (more persistent)' if up else 'fade faster (less persistent)'}. A change this large "
                  f"{D.happens(every, beyond, n)}.")
        lo = max(0, i - 59)
        t = [c.ax.ts(j) + 43200 for j in range(lo, i + 1) if np.isfinite(r7[j])]
        v = [round(float(r7[j]), 3) for j in range(lo, i + 1) if np.isfinite(r7[j])]
        chart = {"type": "time", "unit": "r", "lines": [{"label": "Hour-to-hour autocorrelation over 7 days", "t": t, "v": v}],
                 "ref": [{"value": round(float(r28[i]), 3), "label": "4 weeks before"}],
                 "highlight": [c.ax.ts(i - WEEK + 1), c.ax.ts(i) + 86400]}
        out.append(D.Hit("persistence", c.sig, 1 if up else -1, d0, d1, d1, float(r7[i]), float(r28[i]), every, beyond, n,
                         title, detail, chart))
    return out


SINGLE = {"cycle": cycle, "step": step, "distribution": distribution, "band": band, "extremes": extremes,
          "persistence": persistence}


# ---------------------------------------------------------------- several graphs

def _daily(x: np.ndarray, ax: D.Axis) -> np.ndarray:
    """Daily averages of complete days (at least 20 hours)."""
    s, n = _day_sums(x, ax)
    with D._quiet():
        return np.where(n >= 20, s / np.maximum(n, 1), np.nan)


FIT_DAYS = 90


def fit_drivers(y: np.ndarray, X: np.ndarray, rows: np.ndarray) -> tuple[np.ndarray, float, float, np.ndarray] | None:
    """Ridge regression of y on the columns of X over the given rows. Returns (coefficients incl. intercept first,
    residual standard deviation, R², columns used) or None."""
    used = np.array([np.isfinite(X[rows, j]).mean() >= 0.8 for j in range(X.shape[1])])
    if used.sum() < 1:
        return None
    Xu = X[:, used]
    ok = rows[np.isfinite(y[rows]) & np.isfinite(Xu[rows]).all(axis=1)]
    if len(ok) < 50:
        return None
    A, b = Xu[ok], y[ok]
    mu, sd = A.mean(axis=0), A.std(axis=0)
    sd[sd == 0] = 1.0
    Z = (A - mu) / sd
    lam = 0.05 * len(ok)
    beta_z = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (b - b.mean()))
    beta = beta_z / sd
    icpt = b.mean() - float(mu @ beta)
    res = b - (icpt + A @ beta)
    dof = max(len(ok) - Z.shape[1] - 1, 1)
    sres = float(math.sqrt((res ** 2).sum() / dof))
    r2 = 1 - float((res ** 2).sum()) / max(float(((b - b.mean()) ** 2).sum()), 1e-9)
    return np.concatenate([[icpt], beta]), sres, r2, used


def driver_matrix(sig: D.Signal, raw: dict[str, np.ndarray], ax: D.Axis) -> tuple[np.ndarray, list[str]]:
    cols, labels = [], []
    for label, parts in sig.extra["drivers"]:
        h = sum(w * raw[s] for s, w in parts.items())
        cols.append(_daily(h, ax))
        labels.append(label)
    return np.column_stack(cols), labels


def fundamentals(sig: D.Signal, raw: dict[str, np.ndarray], ax: D.Axis, today: int, n_eval: int) -> list[D.Hit]:
    y = _daily(raw[sig.a], ax)
    X, labels = driver_matrix(sig, raw, ax)
    n_days = len(y)
    S, ACT, PRED = (np.full(n_days, np.nan) for _ in range(3))
    fits: dict[int, tuple] = {}
    valid = np.flatnonzero(np.isfinite(y[:today + 2]))
    if not len(valid):
        return []
    last = int(valid[-1])
    first_eval = last - n_eval + 1
    for i in range(FIT_DAYS + RECENT, n_days):
        win = np.arange(i - RECENT + 1, i + 1)
        rows = np.arange(i - RECENT - FIT_DAYS + 1, i - RECENT + 1)
        f = fit_drivers(y, X, rows)
        if f is None:
            continue
        coef, sres, r2, used = f
        Xw = X[win][:, used]
        if not np.isfinite(y[win]).all() or not np.isfinite(Xw).all():
            continue
        pred = coef[0] + Xw @ coef[1:]
        ACT[i], PRED[i] = float(y[win].mean()), float(pred.mean())
        S[i] = (ACT[i] - PRED[i]) / max(sres, 1e-6)
        if i >= first_eval:
            fits[i] = (coef, sres, r2, used)
    with D._quiet():
        sd_y = float(np.nanstd(y)) or 1.0
    out: list[D.Hit] = []
    u = sig.unit
    for i in range(max(0, first_eval), last + 1):
        if i not in fits or not np.isfinite(S[i]) or abs(ACT[i] - PRED[i]) < 0.2 * sd_y:
            continue
        up = S[i] > 0
        every, beyond, n = D._every(S[:i - RECENT + 1], S[i], up)
        if every < D.KEEP:
            continue
        coef, sres, r2, used = fits[i]
        names = [lab for lab, k in zip(labels, used) if k]
        Xu = X[:, used]
        win = slice(i - RECENT + 1, i + 1)
        ref = slice(i - RECENT - REF + 1, i - RECENT + 1)
        with D._quiet():
            dx = np.nanmean(Xu[win], axis=0) - np.nanmean(Xu[ref], axis=0)
            dy = float(np.nanmean(y[win]) - np.nanmean(y[ref]))
        contrib = coef[1:] * dx
        parts = ", ".join(f"{nm} {_signed(float(cv), '')}" for nm, cv in sorted(zip(names, contrib), key=lambda t: -abs(t[1])))
        unexpl = dy - float(np.nansum(contrib))
        d0, d1 = ax.days[i - RECENT + 1], ax.days[i]
        lab = sig.extra["label"]
        gap = ACT[i] - PRED[i]
        title = f"{lab} {D.num(abs(gap), u)} {'above' if up else 'below'} what fundamentals explain, {D._span(d0, d1)}"
        detail = (f"The {lab} averaged {D.num(ACT[i], u)} from {D._span(d0, d1)}. A regression on {', '.join(names)} "
                  f"over the 90 days before (R² {r2:.2f}) puts it at {D.num(PRED[i], u)}: {D.num(abs(gap), u)} "
                  f"{'higher' if up else 'lower'} than these fundamentals explain. Against the 4 weeks before, the price "
                  f"{'rose' if dy > 0 else 'fell'} {D.num(abs(dy), u)}; by driver: {parts}; not explained {_signed(unexpl, '')} "
                  f"({u}). Gas and carbon prices are not in the model, so their moves show up as not explained. A gap this "
                  f"large {D.happens(every, beyond, n)}.")
        lo = max(0, i - 41)
        t_ = [ax.ts(j) + 43200 for j in range(lo, i + 1)]
        fitted = [float(coef[0] + Xu[j] @ coef[1:]) if np.isfinite(Xu[j]).all() else np.nan for j in range(lo, i + 1)]
        act = [y[j] for j in range(lo, i + 1)]
        keep = lambda vals: ([t for t, v in zip(t_, vals) if np.isfinite(v)], [round(float(v), 3) for v in vals if np.isfinite(v)])  # noqa: E731
        ta, va = keep(act)
        tf, vf = keep(fitted)
        chart = {"type": "time", "unit": u, "lines": [{"label": "Daily average", "t": ta, "v": va},
                                                      {"label": "Explained by fundamentals", "t": tf, "v": vf, "dash": True}],
                 "ref": [], "highlight": [ax.ts(i - RECENT + 1), ax.ts(i) + 86400]}
        out.append(D.Hit("fundamentals", sig, 1 if up else -1, d0, d1, d1, float(ACT[i]), float(PRED[i]), every, beyond, n,
                         title, detail, chart))
    return out


def convergence(sig: D.Signal, raw: dict[str, np.ndarray], ax: D.Axis, today: int, n_eval: int) -> list[D.Hit]:
    xa, xb = raw[sig.a], raw[sig.b]
    both = np.isfinite(xa) & np.isfinite(xb)
    same = np.where(both, (np.abs(xa - xb) <= SAME_PRICE).astype(float), np.nan)
    s, n = _day_sums(same, ax)
    s7, n7 = _roll(s, WEEK), _roll(n, WEEK)
    s28, n28 = _lag(_roll(s, REF), WEEK), _lag(_roll(n, REF), WEEK)
    with D._quiet():
        r7 = np.where(n7 >= 120, s7 / np.maximum(n7, 1), np.nan)
        r28 = np.where(n28 >= 480, s28 / np.maximum(n28, 1), np.nan)
        S = r7 - r28
    valid = np.flatnonzero(np.isfinite(r7[:today + 1]))
    if not len(valid):
        return []
    last = int(valid[-1])
    out: list[D.Hit] = []
    for i in range(max(0, last - n_eval + 1), last + 1):
        if not np.isfinite(S[i]) or abs(S[i]) < 0.15:
            continue
        up = S[i] > 0
        every, beyond, n_ = D._every(S[:i - WEEK + 1], S[i], up)
        if every < D.KEEP:
            continue
        d0, d1 = ax.days[i - WEEK + 1], ax.days[i]
        lab = sig.extra["label"]
        title = f"Belgium and {lab}: same day-ahead price in {_pct(r7[i])} of hours, usually {_pct(r28[i])}"
        detail = (f"From {D._span(d0, d1)}, Belgium and {lab} had the same day-ahead price (within {SAME_PRICE} €/MWh) in "
                  f"{_pct(r7[i])} of hours, against {_pct(r28[i])} in the 4 weeks before. "
                  + ("Different prices mean the market coupling could not equalise them: the interconnection or the "
                     "flow-based limits were binding in more hours. " if not up else
                     "The zones were coupled without binding limits in more hours than usual. ")
                  + f"A change this large {D.happens(every, beyond, n_)}.")
        lo = max(0, i - 59)
        t = [ax.ts(j) + 43200 for j in range(lo, i + 1) if np.isfinite(r7[j])]
        v = [round(100 * float(r7[j]), 1) for j in range(lo, i + 1) if np.isfinite(r7[j])]
        chart = {"type": "time", "unit": "%", "lines": [{"label": "Hours with the same price (7 days)", "t": t, "v": v}],
                 "ref": [{"value": round(100 * float(r28[i]), 1), "label": "4 weeks before"}],
                 "highlight": [ax.ts(i - WEEK + 1), ax.ts(i) + 86400]}
        out.append(D.Hit("convergence", sig, 1 if up else -1, d0, d1, d1, float(100 * r7[i]), float(100 * r28[i]), every,
                         beyond, n_, title, detail, chart))
    return out


JOINT_REF = 90


def joint(sig: D.Signal, raw: dict[str, np.ndarray], ax: D.Axis, today: int, n_eval: int) -> list[D.Hit]:
    from scipy.stats import chi2
    members = list(sig.members)
    Y = np.column_stack([_daily(raw[s], ax) for s in members])
    n_days = len(Y)
    off = ax.off
    S = np.full(n_days, np.nan)
    keep: dict[int, tuple] = {}
    fin_rows = np.isfinite(Y)
    valid = np.flatnonzero(fin_rows[:today + 1].sum(axis=1) >= 3)
    if not len(valid):
        return []
    last = int(valid[-1])
    first_eval = last - n_eval + 1
    for i in range(JOINT_REF, n_days):
        cols = np.flatnonzero(fin_rows[i])
        if len(cols) < 3:
            continue
        ref = np.arange(i - JOINT_REF, i)
        ref = ref[(off[ref] == off[i]) & fin_rows[ref][:, cols].all(axis=1)]
        if len(ref) < max(20, 3 * len(cols)):
            continue
        R = Y[np.ix_(ref, cols)]
        mu = R.mean(axis=0)
        C = np.cov(R, rowvar=False)
        C = 0.8 * C + 0.2 * np.diag(np.diag(C))
        sd = np.sqrt(np.diag(C))
        if (sd <= 0).any():
            continue
        z = Y[i, cols] - mu
        try:
            w = np.linalg.solve(C, z)
        except np.linalg.LinAlgError:
            continue
        d2 = float(z @ w)
        p = float(chi2.sf(d2, len(cols)))
        S[i] = -math.log10(max(p, 1e-300))
        if i >= first_eval:
            keep[i] = (cols, mu, sd, z * w, d2)
    out: list[D.Hit] = []
    names, units = sig.extra["names"], sig.extra["units"]
    for i in range(max(0, first_eval), last + 1):
        if i not in keep or not np.isfinite(S[i]):
            continue
        cols, mu, sd, contrib, d2 = keep[i]
        zs = (Y[i, cols] - mu) / sd
        if np.max(np.abs(zs)) < 1.5:
            continue
        every, beyond, n = D._every(S[:i], S[i], True)
        if every < D.KEEP:
            continue
        order = np.argsort(-contrib)[:3]
        top = [members[cols[j]] for j in order]
        d = ax.days[i]
        parts = "; ".join(f"{names[members[cols[j]]]} {D.num(Y[i, cols[j]], units[members[cols[j]]])} (usual "
                          f"{D.num(mu[j], units[members[cols[j]]])} ± {D.num(sd[j], '')}, {_signed(float(zs[j]), 'sd')})"
                          for j in order)
        kind = "weekend or holiday" if off[i] else "working day"
        title = f"{sig.name}: unusual combination on {D._d(d)}, led by {' and '.join(names[s] for s in top[:2])}"
        detail = (f"On {D._d(d)} the daily averages of {len(cols)} graphs in the {sig.name.lower()} group "
                  f"together were far from the usual combination for a {kind} in the 90 days before (Mahalanobis distance "
                  f"{math.sqrt(d2):.1f}). Contributing most: {parts}. A combination this unusual "
                  f"{D.happens(every, beyond, n)}.")
        lo = max(0, i - 41)
        lines = []
        for j in order:
            s = members[cols[j]]
            t = [ax.ts(k) + 43200 for k in range(lo, i + 1) if np.isfinite(Y[k, cols[j]])]
            v = [round(float((Y[k, cols[j]] - mu[j]) / sd[j]), 3) for k in range(lo, i + 1) if np.isfinite(Y[k, cols[j]])]
            lines.append({"label": names[s], "t": t, "v": v})
        chart = {"type": "time", "unit": "sd", "lines": lines, "ref": [{"value": 0, "label": "Usual (90 days)"}],
                 "highlight": [ax.ts(i), ax.ts(i) + 86400]}
        s_hit = replace(sig, a=top[0], b=top[1] if len(top) > 1 else None, category=sig.extra["categories"][top[0]])
        out.append(D.Hit("joint", s_hit, 1, d, d, d, float(math.sqrt(d2)), None, every, beyond, n, title, detail, chart))
    return out


MULTI = {"model": fundamentals, "coupling": convergence, "pack": joint}


# Register with the detector runner (also when this module is imported first).
D.DETECTORS.update(TECHNIQUES)
D.EPISODE_GAP.update(EPISODE_GAP)
D.SINGLE.update(SINGLE)
