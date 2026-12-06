"""Read-only tools the chat assistant calls. Every result carries a citation marker ([n]) that
points to a source with a link and a date, so the model cannot state a figure without a source.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from .. import anomalies, catalog, db
from . import composer, newsmatch, profile
from .analysts import BXL, when
from .llm import ToolSpec
from .taxonomy import IMPORTANCE, PRODUCTS

RULE_IDS = {r.id for r in anomalies.rules()}

UTC = timezone.utc
BUCKETS = [60, 300, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800, 2592000]


class Sources:
    """Citation registry for one chat answer: each distinct source gets one number."""

    def __init__(self) -> None:
        self.items: list[dict] = []
        self._keys: dict[str, int] = {}

    def add(self, key: str, kind: str, title: str, url: str | None, date_: str | None, publisher: str | None = None) -> str:
        if key not in self._keys:
            self.items.append({"n": len(self.items) + 1, "kind": kind, "title": title, "url": url, "date": date_,
                               "publisher": publisher})
            self._keys[key] = len(self.items)
        return f"[{self._keys[key]}]"


def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def parse_time(value: str | None, default: datetime) -> datetime:
    """ISO timestamp, or a plain date (midnight Brussels time)."""
    if not value:
        return default
    v = value.strip()
    try:
        if len(v) == 10:
            return datetime.combine(date.fromisoformat(v), datetime.min.time(), tzinfo=BXL).astimezone(UTC)
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=BXL).astimezone(UTC)
    except ValueError:
        raise ValueError(f"bad time {value!r}: use YYYY-MM-DD or ISO 8601") from None


def _bxl(ts: datetime | None) -> str | None:
    return ts.astimezone(BXL).strftime("%Y-%m-%d %H:%M %Z") if ts else None


def _series_cite(src: Sources, sid: str, start: datetime | None, end: datetime | None) -> str:
    d = catalog.definition(sid)
    name = d.name if d else sid
    span = f"{_bxl(start)[:10]} to {_bxl(end)[:10]}" if start and end else None
    return src.add(f"series:{sid}", "data", f"{name} ({d.source if d else 'collected data'})", d.source_url if d else None,
                   span, d.license if d else None)


def make_tools(src: Sources, prof: dict | None = None) -> list[ToolSpec]:
    def list_series(query: str = "") -> dict:
        q = query.lower().strip()
        rows = _rows("""SELECT s.id, s.name, s.unit, s.category, s.resolution, s.source, st.first_ts, st.last_ts
                        FROM series s LEFT JOIN LATERAL (SELECT min(ts) AS first_ts, max(ts) AS last_ts FROM observations o
                                                         WHERE o.series_id = s.id) st ON true ORDER BY s.sort_order, s.id""")
        out = [r for r in rows if not q or any(q in (r[k] or "").lower() for k in ("id", "name", "category"))]
        return {"results": [{"id": r["id"], "name": r["name"], "unit": r["unit"], "category": r["category"],
                             "resolution": r["resolution"], "first": _bxl(r["first_ts"]), "last": _bxl(r["last_ts"]),
                             "source": r["source"]} for r in out[:80]]}

    def get_latest(series_ids: list[str]) -> dict:
        rows = _rows("""SELECT s.id, s.name, s.unit, o.ts, o.value, o.quality, o.fetched_at FROM series s
                        CROSS JOIN LATERAL (SELECT ts, value, quality, fetched_at FROM observations
                                            WHERE series_id = s.id AND ts <= now() ORDER BY ts DESC LIMIT 1) o
                        WHERE s.id = ANY(%s)""", (series_ids[:20],))
        return {"now": _bxl(datetime.now(UTC)), "results": [
            {"series": r["id"], "name": r["name"], "value": round(r["value"], 2), "unit": r["unit"], "interval_start": _bxl(r["ts"]),
             "quality": r["quality"] or "as published", "cite": _series_cite(src, r["id"], r["ts"], r["ts"])} for r in rows]}

    def _threshold(ids: list[str], t0: datetime, t1: datetime, op: str, level: float) -> dict[str, dict]:
        rows = _rows(f"""SELECT series_id, count(*) AS n,
                                  count(DISTINCT (ts AT TIME ZONE 'Europe/Brussels')::date) AS days,
                                  min(ts) AS first_ts, max(ts) AS last_ts
                           FROM observations WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s AND value {op} %s
                           GROUP BY series_id""", (ids, t0, t1, level))
        return {r["series_id"]: r for r in rows}

    def series_stats(series_ids: list[str], start: str, end: str, points: int = 24,
                     below: float | None = None, above: float | None = None) -> dict:
        t0 = parse_time(start, datetime.now(UTC) - timedelta(days=1))
        t1 = parse_time(end, datetime.now(UTC))
        if t1 <= t0:
            raise ValueError("end must be after start")
        points = max(4, min(int(points), 96))
        need = (t1 - t0).total_seconds() / points
        bucket = next((b for b in BUCKETS if b >= need), BUCKETS[-1])
        ids = series_ids[:8]
        stats = _rows("""SELECT series_id, count(*) AS n, avg(value) AS mean, min(value) AS min, max(value) AS max,
                                (array_agg(ts ORDER BY value ASC))[1] AS min_ts, (array_agg(ts ORDER BY value DESC))[1] AS max_ts,
                                min(ts) AS first_ts, max(ts) AS last_ts,
                                extract(epoch FROM max(ts) - min(ts)) / nullif(count(*) - 1, 0) AS step_s,
                                count(*) FILTER (WHERE coalesce(lower(quality), 'validated') <> 'validated') AS provisional
                         FROM observations WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s AND value IS NOT NULL
                         GROUP BY series_id""", (ids, t0, t1))
        curve = _rows("""SELECT series_id, date_bin(%s, ts, timestamptz '2000-01-01 00:00:00+00') AS t, avg(value) AS v
                         FROM observations WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s AND value IS NOT NULL
                         GROUP BY 1, 2 ORDER BY 1, 2""", (timedelta(seconds=bucket), ids, t0, t1))
        by = {i: [] for i in ids}
        for r in curve:
            by[r["series_id"]].append([_bxl(r["t"])[:16], round(r["v"], 1)])
        limits = [(name, op, float(level), _threshold(ids, t0, t1, op, float(level)))
                  for name, op, level in (("below", "<", below), ("above", ">", above)) if level is not None]
        out = []
        for s in stats:
            d = catalog.definition(s["series_id"])
            step_min = round(s["step_s"] / 60) if s["step_s"] else None
            counts = {}
            for name, op, level, found in limits:
                f = found.get(s["series_id"])
                counts[name] = {"threshold": level, "points": f["n"] if f else 0, "days": f["days"] if f else 0,
                                "hours": round(f["n"] * step_min / 60, 2) if f and step_min else None,
                                "first_at": _bxl(f["first_ts"]) if f else None, "last_at": _bxl(f["last_ts"]) if f else None}
            out.append({"series": s["series_id"], "name": d.name if d else s["series_id"], "unit": d.unit if d else "",
                        "points": s["n"], "mean": round(s["mean"], 2), "min": round(s["min"], 2), "min_at": _bxl(s["min_ts"]),
                        "max": round(s["max"], 2), "max_at": _bxl(s["max_ts"]), "data_from": _bxl(s["first_ts"]),
                        "data_to": _bxl(s["last_ts"]), "minutes_per_point": step_min, "provisional_points": s["provisional"],
                        **counts, "curve_bucket_minutes": bucket // 60, "curve": by.get(s["series_id"], []),
                        "cite": _series_cite(src, s["series_id"], s["first_ts"], s["last_ts"])})
        missing = [i for i in ids if i not in {s["series"] for s in out}]
        return {"window": [_bxl(t0), _bxl(t1)], "results": out, "no_data_for": missing}

    def find_events(start: str = "", end: str = "", rule: str = "", severity: str = "", limit: int = 20) -> dict:
        conds, params = [], []
        if start:
            conds.append("ts_end >= %s")
            params.append(parse_time(start, datetime.now(UTC)))
        if end:
            conds.append("ts_start < %s")
            params.append(parse_time(end, datetime.now(UTC)))
        if rule:
            wanted = [r.strip() for r in rule.split(",") if r.strip()]
            unknown = [r for r in wanted if r not in RULE_IDS]
            if unknown:
                return {"error": f"unknown rule ids {unknown}; valid ids: {sorted(RULE_IDS)}"}
            conds.append("rule = ANY(%s)")
            params.append(wanted)
        if severity:
            conds.append("severity = ANY(%s)")
            params.append([s.strip() for s in severity.split(",")])
        where = "WHERE " + " AND ".join(conds) if conds else ""
        rows = _rows(f"SELECT * FROM events {where} ORDER BY ts_start DESC LIMIT %s", (*params, max(1, min(int(limit), 100))))
        counts = _rows(f"SELECT rule, count(*) AS n FROM events {where} GROUP BY rule ORDER BY n DESC", params)
        return {"rules": [{"id": r.id, "label": r.label, "series": r.series_id} for r in anomalies.rules()],
                "total_matching": sum(c["n"] for c in counts), "counts_by_rule": counts,
                "results": [{"event_id": e["id"], "rule": e["rule"], "severity": e["severity"], "title": e["title"],
                             "start": _bxl(e["ts_start"]), "end": _bxl(e["ts_end"]), "peak_at": _bxl(e["peak_ts"]),
                             "peak_value": round(e["peak_value"], 2), "quality": e["peak_quality"] or "as published",
                             "cite": src.add(f"event:{e['id']}", "event", e["title"], f"/events/{e['id']}", _bxl(e["ts_start"]),
                                             "Grid Intel anomaly rule on " + e["series_id"])} for e in rows]}

    def event_briefing(event_id: int) -> dict:
        b = composer.latest(int(event_id))
        if b is None:
            return {"error": f"no event {event_id}"}
        ev = composer.load_event(int(event_id))
        facts = []
        for f in b["facts"]:
            sid = f["series"][0]
            facts.append({"text": f["text"], "by": f["analyst"], "quality": f.get("quality"),
                          "cite": _series_cite(src, sid, ev["ts_start"], ev["ts_end"])})
        news = [{"title": n["title"], "source": n["source"], "published": _bxl(n["published_at"]) if isinstance(n["published_at"], datetime) else n["published_at"],
                 "why_matched": n.get("why"), "cite": src.add(f"news:{n['id']}", "news", n["title"], n["url"],
                                                          str(n["published_at"])[:10], n["source"])} for n in b["news"]["items"][:6]]
        return {"event": ev["title"], "event_cite": src.add(f"event:{ev['id']}", "event", ev["title"], f"/events/{ev['id']}",
                                                         _bxl(ev["ts_start"]), "Grid Intel anomaly rule on " + ev["series_id"]),
                "facts": facts, "news_checked": b["news"].get("n_candidates"), "results": news,
                "note": "News is matched by time, labels and keywords; it may not explain the event."}

    def search_news(query: str = "", start: str = "", end: str = "", products: list[str] | None = None,
                    min_importance: str = "", company: str = "", limit: int = 15, for_me: bool = False) -> dict:
        conds, params = ["n.scope <> 'general'"], []
        for word in [w for w in query.split() if len(w) > 1][:6]:
            conds.append("(n.title ILIKE %s OR n.summary ILIKE %s)")
            params += [f"%{word}%", f"%{word}%"]
        if start:
            conds.append("n.published_at >= %s")
            params.append(parse_time(start, datetime.now(UTC)))
        if end:
            conds.append("n.published_at < %s")
            params.append(parse_time(end, datetime.now(UTC)))
        if products:
            conds.append("lab.products && %s")
            params.append([p for p in products if p in PRODUCTS])
        if min_importance in IMPORTANCE and min_importance != "none":
            conds.append("lab.importance = ANY(%s)")
            params.append(IMPORTANCE[:IMPORTANCE.index(min_importance) + 1])
        if company:
            conds.append("(array_to_string(lab.companies, '|') ILIKE %s OR n.title ILIKE %s)")
            params += [f"%{company}%", f"%{company}%"]
        rows = _rows(f"""SELECT n.id, n.source, n.url, n.title, n.summary, n.language, n.published_at,
                                lab.importance, lab.products, lab.companies, lab.item_type, lab.labeler
                         FROM news_items n
                         LEFT JOIN LATERAL (SELECT * FROM news_labels l WHERE l.news_id = n.id
                                            ORDER BY {newsmatch.LABEL_PRIORITY} LIMIT 1) lab ON true
                         WHERE {' AND '.join(conds)} ORDER BY n.published_at DESC NULLS LAST LIMIT %s""",
                     (*params, max(1, min(int(limit), 40)) * (4 if for_me and prof else 1)))
        if for_me and prof:
            rows = sorted(profile.score_news(prof, rows), key=lambda r: -r["score"])[:max(1, min(int(limit), 40))]
        coverage = _rows("SELECT min(published_at) AS first, max(published_at) AS last, count(*) AS n FROM news_items WHERE scope <> 'general'")[0]
        return {"archive": {"items": coverage["n"], "from": _bxl(coverage["first"]), "to": _bxl(coverage["last"])},
                "results": [{"title": r["title"], "source": r["source"], "language": r["language"], "published": _bxl(r["published_at"]),
                             "summary": (r["summary"] or "")[:500], "importance": r["importance"], "products": r["products"],
                             "type": r["item_type"], "companies": r["companies"],
                             **({"fit": r["why"]} if "why" in r else {}),
                             "cite": src.add(f"news:{r['id']}", "news", r["title"], r["url"],
                                             r["published_at"].date().isoformat() if r["published_at"] else None, r["source"])}
                            for r in rows]}

    def my_alerts(since: str = "", kind: str = "", limit: int = 20) -> dict:
        t0 = parse_time(since, datetime.now(UTC) - timedelta(days=7))
        conds, params = ["a.profile_id = %s", "a.created_at >= %s"], [prof["id"], t0]
        if kind in ("watch", "news", "event"):
            conds.append("a.kind = %s")
            params.append(kind)
        rows = _rows(f"""SELECT a.*, w.series_id, n.url, n.source, n.published_at
                         FROM alerts a LEFT JOIN watches w ON w.id = a.watch_id LEFT JOIN news_items n ON n.id = a.news_id
                         WHERE {' AND '.join(conds)} ORDER BY coalesce(a.ts_start, a.created_at) DESC LIMIT %s""",
                     (*params, max(1, min(int(limit), 50))))
        out = []
        for r in rows:
            if r["kind"] == "watch":
                cite = _series_cite(src, r["series_id"], r["ts_start"], r["ts_end"])
            elif r["kind"] == "event":
                cite = src.add(f"event:{r['event_id']}", "event", r["title"], f"/events/{r['event_id']}", _bxl(r["ts_start"]),
                               "Grid Intel anomaly rule")
            else:
                cite = src.add(f"news:{r['news_id']}", "news", r["title"], r["url"],
                               r["published_at"].date().isoformat() if r["published_at"] else None, r["source"])
            out.append({"kind": r["kind"], "title": r["title"], "detail": r["detail"], "why": r["why"],
                        "start": _bxl(r["ts_start"]) if r["ts_start"] else None, "read": r["read_at"] is not None,
                        "rating": r["rating"], "cite": cite})
        return {"since": _bxl(t0), "results": out}

    s = {"type": "string"}
    arr = {"type": "array", "items": {"type": "string"}}
    personal = [ToolSpec("my_alerts", "The colleague's personal alerts: their own thresholds crossed, anomaly events on rules they "
                         "follow, and news picked for their profile. Use it for 'what matters to me', 'what did I miss'.",
                         {"type": "object", "properties": {"since": {**s, "description": "default: 7 days ago"},
                                                           "kind": {**s, "enum": ["watch", "news", "event"]},
                                                           "limit": {"type": "integer"}}}, my_alerts)] if prof else []
    return personal + [
        ToolSpec("list_series", "List the time series in the database (id, name, unit, coverage). Use it to find series ids. "
                 "Ids look like be.imbalance.price, be.imbalance.si, be.price.da, nl.price.da, be.wind.measured, be.gen.nuclear.",
                 {"type": "object", "properties": {"query": {**s, "description": "filter on id, name or category"}}}, list_series),
        ToolSpec("get_latest", "Latest published value (at or before now) of one or more series, with its time and quality.",
                 {"type": "object", "properties": {"series_ids": arr}, "required": ["series_ids"]}, get_latest),
        ToolSpec("series_stats", "Statistics of up to 8 series over a time window: mean, min and max with their times, data "
                 "coverage, number of provisional points, and a coarse curve. Curve values are averages per bucket: never count "
                 "occurrences or find extremes from the curve. For 'how often / how many hours was X below or above a level' pass "
                 "below and/or above: the result counts points, distinct Brussels days and hours beyond the level, with the "
                 "first and last time. Times: YYYY-MM-DD (Brussels midnight) or ISO 8601.",
                 {"type": "object", "properties": {"series_ids": arr, "start": s, "end": s,
                                                   "points": {"type": "integer", "description": "curve points, 4-96 (default 24)"},
                                                   "below": {"type": "number", "description": "count points strictly below this value (e.g. 0 for negative prices)"},
                                                   "above": {"type": "number", "description": "count points strictly above this value"}},
                  "required": ["series_ids", "start", "end"]}, series_stats),
        ToolSpec("find_events", "Anomaly events found by the rules (price spikes, negative prices, large imbalance, forecast misses, "
                 "FCR price jumps), newest first, with counts per rule. An event groups consecutive points beyond a rule's "
                 "threshold, so event counts are not point counts. Use it for 'what happened' and 'has this happened before'.",
                 {"type": "object", "properties": {"start": s, "end": s,
                                                   "rule": {**s, "description": "comma-separated rule ids: " + ", ".join(sorted(RULE_IDS))},
                                                   "severity": {**s, "description": "warning, serious, critical"},
                                                   "limit": {"type": "integer"}}}, find_events),
        ToolSpec("event_briefing", "Full analysis of one event: facts from the specialist analysts (balancing, prices, renewables, "
                 "load, history) and the news published around it.",
                 {"type": "object", "properties": {"event_id": {"type": "integer"}}, "required": ["event_id"]}, event_briefing),
        ToolSpec("search_news", "Search the news archive (energy press, EU institutions, Elia) by words in title and summary, "
                 "time window, products, minimum importance or company. Items are in English, Dutch, French and German: "
                 "try keywords in several languages. Returns the archive's coverage so you can say what was searched.",
                 {"type": "object", "properties": {"query": s, "start": s, "end": s,
                                                   "products": {"type": "array", "items": {"type": "string", "enum": PRODUCTS}},
                                                   "min_importance": {"type": "string", "enum": ["high", "medium", "low"]},
                                                   "company": s, "limit": {"type": "integer"},
                                                   "for_me": {"type": "boolean", "description": "rank by fit to the colleague's profile"}}},
                 search_news),
    ]
