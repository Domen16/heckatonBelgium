"""Specialist analysts: one per signal family, plain code, no LLM.

When a rule fires, the orchestrator runs the analysts that matter for that rule. Each one reads
its own series from the database and returns numbered facts: a sentence, the numbers in it, the
series it came from and the source link. The writer may only use these facts, and the verifier
checks every number it writes against them. Numbers therefore always come from code, never from
the language model.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

from .. import catalog, db

UTC = timezone.utc
BXL = ZoneInfo("Europe/Brussels")


@dataclass
class Fact:
    analyst: str
    text: str
    series: list[str]
    source: str
    url: str | None
    ts_from: datetime | None = None
    ts_to: datetime | None = None
    quality: str | None = None          # e.g. "provisional" when any value is not validated
    id: str = ""
    numbers: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        for k in ("ts_from", "ts_to"):
            d[k] = d[k].isoformat() if d[k] else None
        return d


# ---------------------------------------------------------------- formatting

def when(ts: datetime) -> str:
    t = ts.astimezone(BXL)
    return f"{t:%a} {t.day} {t:%b %Y %H:%M}"


def hm(ts: datetime) -> str:
    return f"{ts.astimezone(BXL):%H:%M}"


def day(ts: datetime) -> str:
    t = ts.astimezone(BXL)
    return f"{t:%a} {t.day} {t:%b %Y}"


def num(v: float, unit: str = "") -> str:
    a = abs(v)
    if unit in ("MW", "MWh"):
        s = f"{a:,.0f}"
    elif unit == "×":
        s = f"{a:.1f}"
    elif a >= 100:
        s = f"{a:,.0f}"
    else:
        s = f"{a:,.2f}"
    s = ("−" if v < 0 and s.strip("0.,") else "") + s
    if unit == "×":
        return f"{s}×"
    return f"{s} {unit}".strip()


def numbers_in(text: str) -> list[str]:
    """Numeric tokens in a sentence, normalised (thousands separators and sign glyphs removed)."""
    out = []
    for m in re.finditer(r"[−-]?\d[\d,]*(?:\.\d+)?|\d{1,2}:\d{2}", text):
        out.append(m.group(0).replace("−", "-").replace(",", ""))
    return out


# ---------------------------------------------------------------- data access

def _meta(series_id: str) -> tuple[str, str, str | None, str]:
    d = catalog.definition(series_id)
    if d is None:
        return series_id, "", None, ""
    return d.name, d.source, d.source_url, d.unit


def _step(series_id: str) -> timedelta:
    d = catalog.definition(series_id)
    m = re.fullmatch(r"PT(\d+)([MH])", (d.resolution if d else "") or "")
    if not m:
        return timedelta(minutes=15)
    n = int(m.group(1))
    return timedelta(minutes=n) if m.group(2) == "M" else timedelta(hours=n)


def _points(ids: list[str], start: datetime, end: datetime) -> dict[str, list[dict]]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT series_id, ts, value, quality FROM observations
                           WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s AND value IS NOT NULL
                           ORDER BY series_id, ts""", (ids, start, end))
            out: dict[str, list[dict]] = {i: [] for i in ids}
            for r in cur:
                out[r["series_id"]].append(r)
            return out


def _stats(points: list[dict]) -> dict | None:
    if not points:
        return None
    vals = [p["value"] for p in points]
    lo = min(points, key=lambda p: p["value"])
    hi = max(points, key=lambda p: p["value"])
    provisional = sum(1 for p in points if (p["quality"] or "").lower() not in ("validated", ""))
    return {"n": len(points), "mean": statistics.fmean(vals), "min": lo["value"], "min_ts": lo["ts"],
            "max": hi["value"], "max_ts": hi["ts"], "provisional": provisional}


def _q(st: dict) -> str | None:
    return "provisional" if st and st["provisional"] else None


def _fact(analyst: str, text: str, series: list[str], start=None, end=None, quality=None) -> Fact:
    name, source, url, _ = _meta(series[0])
    return Fact(analyst, text, series, source, url, start, end, quality)


# ---------------------------------------------------------------- analysts

def core(ev: dict, w: tuple[datetime, datetime]) -> list[Fact]:
    name, _, _, unit = _meta(ev["series_id"])
    dur = ev["ts_end"] - ev["ts_start"] + _step(ev["series_id"])
    minutes = int(dur.total_seconds() // 60)
    span = f"{minutes} minutes" if minutes < 120 else f"{minutes / 60:.1f} hours".replace(".0 ", " ")
    if ev["rule"].endswith("_jump"):
        peak = f"{num(ev['peak_value'], '×')} its trailing 30-day median"
        thr = f"{num(ev['threshold'], '×')} the median"
    elif ev["rule"].endswith("_miss"):
        peak = f"{num(ev['peak_value'], unit)} away from the day-ahead forecast"
        thr = num(ev["threshold"], unit)
    else:
        peak = num(ev["peak_value"], unit)
        thr = num(ev["threshold"], unit)
    q = (ev.get("peak_quality") or "").lower()
    status = "validated by Elia" if q == "validated" else "not yet validated (provisional)" if q else "as published"
    text = (f"{name} reached {peak} at {hm(ev['peak_ts'])} on {day(ev['peak_ts'])} (Brussels time). "
            f"The rule threshold is {thr}; it was crossed in {ev['n_points']} interval{'s' if ev['n_points'] != 1 else ''} from {hm(ev['ts_start'])} "
            f"to {hm(ev['ts_end'] + _step(ev['series_id']))} ({span}). The peak value is {status}.")
    return [_fact("Market watcher", text, [ev["series_id"]], ev["ts_start"], ev["ts_end"],
                  "provisional" if q and q != "validated" else None)]


def balancing(ev: dict, w: tuple[datetime, datetime]) -> list[Fact]:
    ids = ["be.imbalance.si", "be.imbalance.price", "be.imbalance.alpha", "be.balancing.afrr_up_1m", "be.balancing.afrr_down_1m"]
    p = _points(ids, *w)
    facts: list[Fact] = []
    si = _stats(p["be.imbalance.si"])
    if si:
        direction = "short (deficit, upward regulation)" if si["mean"] < 0 else "long (surplus, downward regulation)"
        spread = (f"; lowest {num(si['min'], 'MW')} at {hm(si['min_ts'])}, highest {num(si['max'], 'MW')} at {hm(si['max_ts'])}"
                  if si["n"] > 1 else "")
        facts.append(_fact("Balancing analyst",
                           f"System imbalance averaged {num(si['mean'], 'MW')} from {hm(w[0])} to {hm(w[1])}, so the system was "
                           f"{direction}{spread}.", ["be.imbalance.si"], *w, _q(si)))
    ip = _stats(p["be.imbalance.price"])
    if ip and ev["series_id"] != "be.imbalance.price":
        facts.append(_fact("Balancing analyst",
                           f"The imbalance price ranged from {num(ip['min'], '€/MWh')} to {num(ip['max'], '€/MWh')} "
                           f"between {hm(w[0])} and {hm(w[1])} (average {num(ip['mean'], '€/MWh')}).",
                           ["be.imbalance.price"], *w, _q(ip)))
    al = _stats(p["be.imbalance.alpha"])
    if al and al["max"] > 0:
        facts.append(_fact("Balancing analyst",
                           f"The alpha component of the imbalance price (added when the imbalance is large) reached "
                           f"{num(al['max'], '€/MWh')} at {hm(al['max_ts'])}.", ["be.imbalance.alpha"], *w, _q(al)))
    up, down = _stats(p["be.balancing.afrr_up_1m"]), _stats(p["be.balancing.afrr_down_1m"])
    if up or down:
        parts = []
        if up:
            parts.append(f"upward aFRR peaked at {num(up['max'], 'MW')} at {hm(up['max_ts'])}")
        if down:
            parts.append(f"downward aFRR peaked at {num(down['max'], 'MW')} at {hm(down['max_ts'])}")
        facts.append(_fact("Balancing analyst", f"Minute data: {' and '.join(parts)}.",
                           ["be.balancing.afrr_up_1m"], *w, "provisional"))
    return facts


def _vs_forecast(analyst: str, label: str, measured: str, forecast: str, w) -> Fact | None:
    p = _points([measured, forecast], *w)
    m = {r["ts"]: r for r in p[measured]}
    pairs = [(m[r["ts"]], r) for r in p[forecast] if r["ts"] in m]
    if not pairs:
        return None
    mv = statistics.fmean(a["value"] for a, _ in pairs)
    fv = statistics.fmean(b["value"] for _, b in pairs)
    if max(abs(mv), abs(fv)) < 10:  # e.g. solar at night: nothing to say
        return None
    prov = any((a["quality"] or "").lower() not in ("validated", "") for a, _ in pairs)
    return _fact(analyst, f"{label} averaged {num(mv, 'MW')} from {hm(w[0])} to {hm(w[1])}, against a day-ahead forecast of "
                          f"{num(fv, 'MW')} ({'+' if mv - fv >= 0 else ''}{num(mv - fv, 'MW')}).",
                 [measured, forecast], *w, "provisional" if prov else None)


def renewables(ev: dict, w) -> list[Fact]:
    out = [_vs_forecast("Renewables analyst", "Wind generation", "be.wind.measured", "be.wind.forecast_da", w),
           _vs_forecast("Renewables analyst", "Solar generation", "be.solar.measured", "be.solar.forecast_da", w)]
    return [f for f in out if f]


def load(ev: dict, w) -> list[Fact]:
    f = _vs_forecast("Load analyst", "Total load", "be.load.measured", "be.load.forecast_da", w)
    return [f] if f else []


def prices(ev: dict, w) -> list[Fact]:
    zones = [("be.price.da", "Belgium"), ("nl.price.da", "the Netherlands"), ("fr.price.da", "France"), ("de-lu.price.da", "Germany-Luxembourg")]
    p = _points([z for z, _ in zones], *w)
    st = {z: _stats(p[z]) for z, _ in zones}
    facts = []
    be = st["be.price.da"]
    if be and ev["series_id"] != "be.price.da":
        facts.append(_fact("Price analyst", f"The Belgian day-ahead price averaged {num(be['mean'], '€/MWh')} from {hm(w[0])} to "
                                             f"{hm(w[1])} (highest {num(be['max'], '€/MWh')} at {hm(be['max_ts'])}).",
                           ["be.price.da"], *w))
    others = [(label, st[z]) for z, label in zones[1:] if st[z]]
    if be and others:
        parts = ", ".join(f"{label} {num(s['mean'], '€/MWh')}" for label, s in others)
        facts.append(_fact("Price analyst", f"Average day-ahead prices over the same hours: Belgium {num(be['mean'], '€/MWh')}, {parts}.",
                           ["be.price.da"] + [z for z, _ in zones[1:] if st[z]], *w))
    return facts


def generation(ev: dict, w) -> list[Fact]:
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT series_id, avg(value) FROM observations
                               WHERE series_id LIKE 'be.gen.%%' AND ts >= %s AND ts < %s GROUP BY series_id""", w).fetchall()
    rows = sorted(((sid, v) for sid, v in rows if v is not None and v >= 50), key=lambda r: -r[1])
    if not rows:
        return []
    parts = ", ".join(f"{_meta(sid)[0].replace('Generation: ', '').lower()} {num(v, 'MW')}" for sid, v in rows[:6])
    return [_fact("Generation analyst", f"Average generation by fuel from {hm(w[0])} to {hm(w[1])}: {parts}.",
                  [rows[0][0]], *w, "provisional")]


def reserves(ev: dict, w) -> list[Fact]:
    start = ev["ts_start"] - timedelta(days=30)
    p = _points(["fcr.be.price", "fcr.be.demand", "fcr.cb.price"], start, ev["ts_end"] + timedelta(hours=4))
    facts = []
    hist = [r["value"] for r in p["fcr.be.price"] if r["ts"] < ev["ts_start"]]
    now = [r for r in p["fcr.be.price"] if r["ts"] >= ev["ts_start"]]
    if hist and now:
        med = statistics.median(hist)
        top = max(now, key=lambda r: r["value"])
        facts.append(_fact("Reserves analyst", f"The Belgian FCR capacity price was {num(top['value'], '€/MW')} for the block starting "
                                               f"{hm(top['ts'])} on {day(top['ts'])}; the median over the previous 30 days was {num(med, '€/MW')}.",
                           ["fcr.be.price"], ev["ts_start"], ev["ts_end"]))
    cb = [r for r in p["fcr.cb.price"] if r["ts"] >= ev["ts_start"]]
    if cb:
        facts.append(_fact("Reserves analyst", f"The cross-border FCR settlement price for the same blocks ranged from "
                                               f"{num(min(r['value'] for r in cb), '€/MW')} to {num(max(r['value'] for r in cb), '€/MW')}.",
                           ["fcr.cb.price"], ev["ts_start"], ev["ts_end"]))
    return facts


def history(ev: dict, w) -> list[Fact]:
    """Has this happened before? Same rule, same direction, in the collected history."""
    sign = 1 if (ev["peak_value"] or 0) >= 0 else -1
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT id, title, ts_start, peak_ts, peak_value FROM events
                           WHERE rule = %s AND ts_start < %s AND sign(peak_value) = %s
                           ORDER BY ts_start DESC""", (ev["rule"], ev["ts_start"], sign))
            prev = cur.fetchall()
            cur.execute("SELECT min(ts) AS first FROM observations WHERE series_id = %s", (ev["series_id"],))
            first = cur.fetchone()["first"]
    if first is None:
        return []
    since = f"since {day(first)} (start of the collected history)"
    year_ago = ev["ts_start"] - timedelta(days=365)
    n_year = sum(1 for e in prev if e["ts_start"] >= year_ago)
    facts = []
    if not prev:
        facts.append(_fact("History analyst", f"This is the first event of this kind {since}.", [ev["series_id"]]))
        return facts
    last = prev[0]
    facts.append(_fact("History analyst",
                       f"There were {len(prev)} earlier events of this kind {since}, {n_year} of them in the 365 days before this one. "
                       f"The previous one started {when(last['ts_start'])} (peak {num(last['peak_value'], _unit_for(ev))}).",
                       [ev["series_id"]], first, ev["ts_start"]))
    more_extreme = [e for e in prev if abs(e["peak_value"]) >= abs(ev["peak_value"])]
    if more_extreme and more_extreme[0]["id"] == last["id"]:
        pass  # the previous event was already at least as extreme; the sentence above covers it
    elif not more_extreme:
        facts.append(_fact("History analyst", f"No earlier event of this kind had a more extreme peak {since}.", [ev["series_id"]]))
    else:
        e = more_extreme[0]
        facts.append(_fact("History analyst", f"The last event with an equal or more extreme peak started {when(e['ts_start'])} "
                                              f"(peak {num(e['peak_value'], _unit_for(ev))}).", [ev["series_id"]]))
    return facts


def outages(ev: dict, w) -> list[Fact]:
    """Power plants reported unavailable (ENTSO-E, REMIT): how much capacity at the peak, and which outages."""
    from .. import outages as plants   # late import: analysts must load without the outages table
    facts: list[Fact] = []
    peak = ev["peak_ts"].replace(minute=0, second=0, microsecond=0)
    zones = [z for z in ("BE", "FR") if plants.covered(z, w[0])]
    for zone in zones:
        z = zone.lower()
        ids = [f"{z}.outage.total", f"{z}.outage.forced", f"{z}.outage.nuclear"]
        pts = _points(ids, peak, peak + timedelta(hours=1))
        if not pts[ids[0]]:
            continue
        total, forced = pts[ids[0]][0]["value"], (pts[ids[1]] or [{"value": 0.0}])[0]["value"]
        text = (f"At {hm(peak)} on {day(peak)}, power plants in {plants.ZONE_LABEL[zone]} reported "
                f"{num(total, 'MW')} of capacity unavailable, {num(forced, 'MW')} of it through unplanned outages")
        if zone == "FR" and pts[ids[2]]:
            text += f"; {num(pts[ids[2]][0]['value'], 'MW')} of it nuclear"
        facts.append(_fact("Outages analyst", text + ".", ids[:2], peak, peak + timedelta(hours=1)))
    if not facts:
        return facts
    items = plants.around(zones, w[0], w[1], limit=4)
    if items:
        facts.append(_fact("Outages analyst", "Outages around the event (unplanned ones active during it, planned ones that "
                           "began or ended within a day of it): " + "; ".join(plants.describe(o) for o in items) + ".",
                           list(dict.fromkeys(f"{o['zone'].lower()}.outage.{'forced' if o['kind'] == 'forced' else 'total'}"
                                              for o in items)), w[0], w[1]))
    else:
        names = " or ".join(plants.ZONE_LABEL[z] for z in zones)
        facts.append(_fact("Outages analyst", f"No unplanned outage of 100 MW or more was reported in {names} "
                           "during the event, and no planned outage began or ended within a day of it.",
                           [f"{z.lower()}.outage.forced" for z in zones], w[0], w[1]))
    return facts


def _unit_for(ev: dict) -> str:
    return "×" if ev["rule"].endswith("_jump") else _meta(ev["series_id"])[3]


# Which specialists run for which rule, and which products the event concerns (for news matching).
PLAN = {
    "imbalance_price_extreme": ([core, balancing, renewables, prices, outages, history], ["imbalance", "aFRR", "mFRR"]),
    "system_imbalance_large": ([core, balancing, renewables, load, outages, history], ["imbalance", "aFRR", "mFRR"]),
    "da_price_negative": ([core, prices, renewables, load, generation, history], ["market coupling", "flexibility", "storage"]),
    "da_price_high": ([core, prices, renewables, load, generation, outages, history], ["market coupling", "CRM"]),
    "da_price_jump": ([core, prices, renewables, load, generation, outages, history], ["market coupling", "CRM"]),
    "wind_forecast_miss": ([core, renewables, balancing, history], ["imbalance", "aFRR"]),
    "solar_forecast_miss": ([core, renewables, balancing, history], ["imbalance", "aFRR"]),
    "load_forecast_miss": ([core, load, balancing, history], ["imbalance", "aFRR"]),
    "fcr_price_jump": ([core, reserves, history], ["FCR"]),
    "forced_outage": ([core, outages, prices, balancing, history], ["CRM", "imbalance"]),
}


def window(ev: dict) -> tuple[datetime, datetime]:
    return ev["ts_start"], ev["ts_end"] + _step(ev["series_id"])


def analyse(ev: dict) -> tuple[list[Fact], list[str], list[str]]:
    """Run the specialists for this event. Returns (facts, analyst names that ran, products concerned)."""
    analysts, products = PLAN.get(ev["rule"], ([core, history], []))
    w = window(ev)
    facts: list[Fact] = []
    ran = []
    for a in analysts:
        ran.append(a.__name__)
        facts.extend(a(ev, w))
    for i, f in enumerate(facts, 1):
        f.id = f"F{i}"
        f.numbers = numbers_in(f.text)
    return facts, ran, products
