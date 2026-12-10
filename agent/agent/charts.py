"""Charts for the Q&A agent: the model picks WHAT to draw, code fetches and shapes the data.

The model calls the tool `make_chart` with: series (1-2 of the Elia imbalance metrics), start/end day, chart type
(line | daily_bars | distribution | day_comparison) and aggregation (quarter_hour | hour | day). It never sees or
writes SQL and never invents a point:
  - points come from approved_claims only (latest-learned version per quarter-hour), each with claim_id,
    source_id, happened_at, published_at and learned_at
  - markers on the same timeline: alerts from approved_changes (spikes, negative prices, revisions ...) and
    documents / verified graph facts published in the period
  - a summary per series (min, max with their claim ids; average with its sources) goes back to the model, so the
    caption it writes can cite them and pass the same number check and verifier as every answer
The chart is stored (table charts) and returned as a block: {type: chart, id, spec, data, markers, sources, summary}.
"""
from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal

from . import citations
from .tools import CATALOGUE, PREDICATES, PREDICATE_HELP, Seen, _hm

TYPES = ("line", "daily_bars", "distribution", "day_comparison")
AGGS = ("quarter_hour", "hour", "day")
LABEL = {"imbalance_price": "Imbalance price", "system_imbalance": "System imbalance",
         "marginal_incremental_price": "Marginal incremental price (MIP)",
         "marginal_decremental_price": "Marginal decremental price (MDP)",
         **{p: d.rsplit(" (", 1)[0] for p, d in CATALOGUE.items() if p.startswith("gi_")}}
MAX_DAYS = 31
DATA_RULES = ("price_spike", "negative_price", "daily_move", "imbalance_extreme", "revision", "validation")

SCHEMA = {"type": "function", "function": {
    "name": "make_chart",
    "description": ("Draw a chart for the user (the app shows it next to your text). Use when the user asks to "
                    "see, plot, chart, compare or show a trend/distribution. You only choose what to draw; code "
                    "fetches the data and returns a summary (min, max, average with citations, and alerts on the "
                    "timeline). Then write 1-3 sentences describing the chart, citing the summary's citations. "
                    "chart_type: line = values over time; daily_bars = one bar per day (avg, with min/max); "
                    "distribution = how often values fall in each range; day_comparison = several days overlaid "
                    "by time of day."),
    "parameters": {"type": "object", "properties": {
        "series": {"type": "array", "items": {"type": "string", "enum": PREDICATES}, "minItems": 1, "maxItems": 2,
                   "description": "1 or 2 metrics, e.g. ['imbalance_price'] or ['imbalance_price','system_imbalance']"},
        "start_date": {"type": "string", "description": "YYYY-MM-DD (UTC day)"},
        "end_date": {"type": "string", "description": "YYYY-MM-DD inclusive; omit for one day"},
        "chart_type": {"type": "string", "enum": list(TYPES)},
        "aggregation": {"type": "string", "enum": list(AGGS),
                        "description": "for line charts: quarter_hour (default for 1-2 days) or hour"},
        "title": {"type": "string", "description": "short chart title"}},
        "required": ["series", "start_date", "chart_type"]}}}


def _f(v):
    return float(v) if isinstance(v, Decimal) else v


def _iso(v):
    return v.isoformat() if isinstance(v, (dt.datetime, dt.date)) else v


def _points(cur, pred: str, start: dt.date, end: dt.date) -> list[dict]:
    # Elia's own claims (imbalance_price ...) have subject 'BE imbalance'; Grid Intel's gi_* claims carry the series
    # name as subject, and their predicate alone identifies the series.
    cur.execute("""
        SELECT DISTINCT ON (happened_at) id, source_id, value_num, unit, happened_at, published_at, learned_at
        FROM approved_claims
        WHERE predicate = %s AND (subject = 'BE imbalance' OR %s LIKE 'gi\\_%%')
          AND happened_at >= %s::date AND happened_at < %s::date + 1
        ORDER BY happened_at, learned_at DESC, id DESC""", (pred, pred, start, end))
    return [{"t": h.isoformat(), "value": _f(v), "unit": u, "claim_id": i, "source_id": s,
             "published_at": _iso(p), "learned_at": _iso(l)} for i, s, v, u, h, p, l in cur.fetchall()]


def _group(points: list[dict], key) -> list[dict]:
    groups: dict = {}
    for p in points:
        groups.setdefault(key(p), []).append(p)
    out = []
    for k, ps in groups.items():
        lo, hi = min(ps, key=lambda p: p["value"]), max(ps, key=lambda p: p["value"])
        out.append({"t": k, "value": round(sum(p["value"] for p in ps) / len(ps), 2), "n": len(ps),
                    "min": lo["value"], "min_claim_id": lo["claim_id"], "max": hi["value"],
                    "max_claim_id": hi["claim_id"], "source_ids": sorted({p["source_id"] for p in ps}),
                    "learned_at": max(p["learned_at"] for p in ps)})
    return out


def _bins(points: list[dict], n: int = 12) -> list[dict]:
    vals = [p["value"] for p in points]
    lo, hi = min(vals), max(vals)
    width = (hi - lo) / n or 1
    bins = [{"from": round(lo + i * width, 2), "to": round(lo + (i + 1) * width, 2), "count": 0, "claim_ids": []}
            for i in range(n)]
    for p in points:
        b = bins[min(int((p["value"] - lo) / width), n - 1)]
        b["count"] += 1
        b["claim_ids"].append(p["claim_id"])
    return bins


def _markers(cur, start: dt.date, end: dt.date, preds: list[str]) -> list[dict]:
    cur.execute("""
        SELECT id, rule, severity, happened_from, happened_to, summary, source_ids, claim_ids
        FROM approved_changes
        WHERE rule = ANY(%s) AND happened_from < %s::date + 1 AND coalesce(happened_to, happened_from) >= %s::date
          AND (predicate IS NULL OR predicate = ANY(%s))
        ORDER BY happened_from""", (list(DATA_RULES), end, start, preds))
    out = [{"kind": "alert", "rule": r, "severity": sev, "from": _iso(f), "to": _iso(t),
            "label": (s or "")[:140], "change_id": i, "source_ids": list(src or []), "claim_ids": list(cl or [])[:20]}
           for i, r, sev, f, t, s, src, cl in cur.fetchall()]
    cur.execute("""
        SELECT s.id, s.publisher, s.title, s.url, s.published_at
        FROM approved_sources s
        WHERE s.publisher IN ('CREG', 'ACER') AND s.published_at >= %s::date AND s.published_at < %s::date + 1
        ORDER BY s.published_at""", (start - dt.timedelta(days=3), end))
    docs: dict = {}
    for i, pub, t, u, p in cur.fetchall():          # one marker per document (newest fetched version)
        docs[(pub, t)] = {"kind": "document", "from": _iso(p), "to": None, "label": f"{pub}: {(t or '')[:110]}",
                          "source_ids": [i], "url": u, "publisher": pub}
    return out + list(docs.values())


def build(conn, a: dict) -> dict:
    """Validate the model's choice, fetch the points, shape them for the chart type. Raises ValueError on bad input."""
    series = [s for s in (a.get("series") or []) if s in PREDICATES][:2]
    if not series:
        raise ValueError(f"series must be 1-2 of {PREDICATES}")
    ctype = a.get("chart_type")
    if ctype not in TYPES:
        raise ValueError(f"chart_type must be one of {TYPES}")
    start = dt.date.fromisoformat(a["start_date"])
    end = dt.date.fromisoformat(a.get("end_date") or a["start_date"])
    if end < start or (end - start).days >= MAX_DAYS:
        raise ValueError(f"end_date must be on/after start_date and at most {MAX_DAYS} days later")
    agg = a.get("aggregation") or ("day" if ctype == "daily_bars" else
                                   "quarter_hour" if (end - start).days <= 1 else "hour")
    if ctype == "daily_bars":
        agg = "day"
    elif ctype in ("distribution", "day_comparison"):
        agg = "quarter_hour"        # every quarter-hour counts / is overlaid
    if agg not in AGGS:
        raise ValueError(f"aggregation must be one of {AGGS}")

    with conn.cursor() as cur:
        raw = {s: _points(cur, s, start, end) for s in series}
        markers = _markers(cur, start, end, series)
        src_ids = sorted({p["source_id"] for ps in raw.values() for p in ps}
                         | {s for m in markers for s in m["source_ids"]})
        cur.execute("""SELECT id, publisher, url, title, published_at, fetched_at FROM approved_sources
                       WHERE id = ANY(%s) ORDER BY id""", (src_ids,))
        sources = [{"id": i, "publisher": p, "url": u, "title": t, "published_at": _iso(pa), "fetched_at": _iso(f)}
                   for i, p, u, t, pa, f in cur.fetchall()]
    conn.rollback()

    data, summary = {}, {}
    for s, ps in raw.items():
        if not ps:
            continue
        unit = ps[0]["unit"]
        lo, hi = min(ps, key=lambda p: p["value"]), max(ps, key=lambda p: p["value"])
        summary[s] = {"label": LABEL[s], "unit": unit, "points": len(ps),
                      "min": lo["value"], "min_at": lo["t"], "min_claim_id": lo["claim_id"],
                      "max": hi["value"], "max_at": hi["t"], "max_claim_id": hi["claim_id"],
                      "avg": round(sum(p["value"] for p in ps) / len(ps), 2),
                      "source_ids": sorted({p["source_id"] for p in ps})}
        if ctype == "distribution":
            data[s] = _bins(ps)
        elif ctype == "day_comparison":
            days: dict = {}
            for p in ps:
                days.setdefault(p["t"][:10], []).append({**p, "time_of_day": p["t"][11:16]})
            data[s] = days
        elif agg == "hour":
            data[s] = _group(ps, lambda p: p["t"][:13] + ":00:00+00:00")
        elif agg == "day":
            data[s] = _group(ps, lambda p: p["t"][:10])
        else:
            data[s] = ps
    if not summary:
        raise LookupError(f"no approved data for {series} between {start} and {end}")
    units = sorted({v["unit"] for v in summary.values()})
    spec = {"chart_type": ctype, "series": series, "labels": {s: LABEL[s] for s in series},
            "start": start.isoformat(), "end": end.isoformat(), "aggregation": agg,
            "title": (a.get("title") or f"{' and '.join(LABEL[s] for s in series)}, {start:%d %b}"
                      + (f" - {end:%d %b %Y}" if end != start else f" {start:%Y}"))[:120],
            "x": {"field": "time_of_day" if ctype == "day_comparison" else "from" if ctype == "distribution" else "t",
                  "unit": "UTC" if ctype != "distribution" else units[0]},
            "y": [{"series": s, "unit": summary[s]["unit"], "axis": "left" if i == 0 else "right"}
                  for i, s in enumerate(series) if s in summary],
            "timezone": "UTC"}
    return {"spec": spec, "data": data, "markers": markers, "sources": sources, "summary": summary}


def run(conn, args_json: str, run_id=None, question: str | None = None) -> tuple[str, Seen, dict | None]:
    """The tool call: build + store the chart; return (summary JSON for the model, what it showed, the chart)."""
    try:
        a = json.loads(args_json or "{}")
        ch = build(conn, a)
    except Exception as e:      # bad arguments / no data go back to the model as an error
        conn.rollback()
        return json.dumps({"error": f"{type(e).__name__}: {e}"[:300]}), Seen(), None
    with conn.transaction():
        cid = conn.execute("""INSERT INTO charts (run_id, question, spec, data, markers, sources, summary)
                              VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                           (run_id, question, json.dumps(ch["spec"]), json.dumps(ch["data"]),
                            json.dumps(ch["markers"]), json.dumps(ch["sources"]),
                            json.dumps(ch["summary"]))).fetchone()[0]
    ch = {"type": "chart", "id": cid, **ch}

    seen, rows = Seen(), []
    for s, v in ch["summary"].items():
        u = v["unit"]
        srcs = " ".join(f"[source:{i}]" for i in v["source_ids"])
        rows.append({"series": s, "unit": u, "points": v["points"],
                     "min": v["min"], "min_at": _hm(v["min_at"]), "min_cite": f"[claim:{v['min_claim_id']}]",
                     "max": v["max"], "max_at": _hm(v["max_at"]), "max_cite": f"[claim:{v['max_claim_id']}]",
                     "avg": v["avg"], "avg_cite": srcs})
        seen.claims |= {v["min_claim_id"], v["max_claim_id"]}
        seen.sources |= set(v["source_ids"])
        seen.values |= {float(v["min"]), float(v["max"]), float(v["avg"]), float(v["points"])}
        period = f"{ch['spec']['start']}..{ch['spec']['end']}"
        seen.context[f"claim:{v['min_claim_id']}"] = [f"MINIMUM {s} in the chart period {period}: {v['min']} {u} "
                                                       f"at {_hm(v['min_at'])}"]
        seen.context[f"claim:{v['max_claim_id']}"] = [f"MAXIMUM {s} in the chart period {period}: {v['max']} {u} "
                                                       f"at {_hm(v['max_at'])}"]
        for i in v["source_ids"]:
            seen.context.setdefault(f"source:{i}", []).append(
                f"AVERAGE {s} over the chart period {period}: {v['avg']} {u} over {v['points']} quarter-hours")
    alerts = []
    for m in ch["markers"]:
        if m["kind"] == "alert":
            cite = " ".join(f"[source:{i}]" for i in m["source_ids"][:2])
            alerts.append({"alert": m["label"], "from": _hm(m["from"]), "cite": cite})
            for tok in citations.NUM.findall(m["label"]):     # the alert's own numbers may be quoted with its cite
                try:
                    seen.values.add(float(tok.replace(",", "")))
                except ValueError:
                    pass
            seen.sources |= set(m["source_ids"][:2])
            for i in m["source_ids"][:2]:
                seen.context.setdefault(f"source:{i}", []).append(f"alert on the chart: {m['label']}")
    if ch["spec"]["chart_type"] == "daily_bars":      # per-day values the caption may mention
        for s, days in ch["data"].items():
            for d in days:
                seen.claims |= {d["min_claim_id"], d["max_claim_id"]}
                seen.values |= {float(d["value"]), float(d["min"]), float(d["max"])}
                seen.context.setdefault(f"claim:{d['max_claim_id']}", []).append(
                    f"MAXIMUM {s} on UTC day {d['t']}: {d['max']}")
                seen.context.setdefault(f"claim:{d['min_claim_id']}", []).append(
                    f"MINIMUM {s} on UTC day {d['t']}: {d['min']}")
                for i in d["source_ids"]:
                    seen.sources.add(i)
                    seen.context.setdefault(f"source:{i}", []).append(
                        f"AVERAGE {s} on UTC day {d['t']}: {d['value']} over {d['n']} quarter-hours")
        rows.append({"per_day": {s: [{"day": d["t"], "avg": d["value"],
                                      "avg_cite": " ".join(f"[source:{i}]" for i in d["source_ids"]), "min": d["min"],
                                      "min_cite": f"[claim:{d['min_claim_id']}]", "max": d["max"],
                                      "max_cite": f"[claim:{d['max_claim_id']}]"} for d in days]
                                 for s, days in ch["data"].items()}})
    out = {"chart_id": cid, "shown_to_user": ch["spec"]["title"], "chart_type": ch["spec"]["chart_type"],
           "summary": rows, "alerts_on_timeline": alerts[:8],
           "documents_on_timeline": sum(m["kind"] == "document" for m in ch["markers"]),
           "note": ("The app draws the chart. Describe it in 1-3 short sentences, ending each with the bracketed "
                    "citation only, e.g. 'The highest was 780.8 EUR/MWh at 14:15 UTC [claim:617].' "
                    "Do not write 'cited as', do not offer more help.")}
    return json.dumps(out, separators=(",", ":"), ensure_ascii=False), seen, ch


def table_block(ch: dict) -> dict | None:
    """An optional table under the chart: one row per day (daily bars) or the series summary."""
    if ch["spec"]["chart_type"] == "daily_bars":
        rows = [{"series": s, "day": d["t"], "avg": d["value"], "min": d["min"], "max": d["max"], "quarter_hours": d["n"],
                 "min_claim_id": d["min_claim_id"], "max_claim_id": d["max_claim_id"]}
                for s, days in ch["data"].items() for d in days]
        cols = ["series", "day", "avg", "min", "max", "quarter_hours"]
    else:
        rows = [{"series": s, **{k: v[k] for k in ("unit", "points", "min", "min_at", "max", "max_at", "avg")},
                 "min_claim_id": v["min_claim_id"], "max_claim_id": v["max_claim_id"]}
                for s, v in ch["summary"].items()]
        cols = ["series", "unit", "points", "min", "min_at", "max", "max_at", "avg"]
    return {"type": "table", "chart_id": ch["id"], "columns": cols, "rows": rows}
