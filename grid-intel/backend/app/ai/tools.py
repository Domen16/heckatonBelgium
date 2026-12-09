"""Read-only tools the chat assistant calls. Every result carries a citation marker ([n]) that
points to a source with a link and a date, so the model cannot state a figure without a source.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from .. import anomalies, catalog, config, db, outages as plants
from . import composer, detectors, newsmatch, profile
from .analysts import BXL, when
from .llm import ToolSpec
from .taxonomy import IMPORTANCE, PRODUCTS

RULE_IDS = {r.id for r in anomalies.rules()}
CHART_KINDS = ("line", "bar", "scatter", "histogram", "profile")

UTC = timezone.utc
BUCKETS = [60, 300, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800, 2592000]


class Sources:
    """Citation registry for one chat answer: each distinct source gets one number."""

    def __init__(self) -> None:
        self.items: list[dict] = []
        self._keys: dict[str, int] = {}
        self.charts: list[dict] = []   # chart specs drawn by make_chart, placed in the answer as [[chart:N]]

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

    def what_changed(days: int = 7, series_ids: list[str] | None = None, detector: str = "", min_every_days: float = 10,
                     limit: int = 15) -> dict:
        days = max(1, min(int(days), 60))
        conds, params = ["day_to >= (now() AT TIME ZONE 'Europe/Brussels')::date - %s", "every_days >= %s"], [days, float(min_every_days)]
        if series_ids:
            conds.append("(series_id = ANY(%s) OR other_series = ANY(%s))")
            params += [list(series_ids), list(series_ids)]
        if detector:
            if detector not in detectors.DETECTORS:
                return {"error": f"unknown detector; valid: {sorted(detectors.DETECTORS)}"}
            conds.append("detector = %s")
            params.append(detector)
        rows = _rows(f"SELECT * FROM findings WHERE {' AND '.join(conds)} ORDER BY every_days DESC LIMIT %s",
                     (*params, max(1, min(int(limit), 40))))
        out = []
        for f in rows:
            t0 = datetime(f["day_from"].year, f["day_from"].month, f["day_from"].day, tzinfo=BXL)
            t1 = datetime(f["day_to"].year, f["day_to"].month, f["day_to"].day, tzinfo=BXL) + timedelta(days=1)
            cite = "".join(_series_cite(src, i, t0, t1) for i in (f["series_id"], f["other_series"]) if i)
            out.append({"detector": f["detector"], "title": f["title"], "detail": f["detail"],
                        "days": f"{f['day_from']} to {f['day_to']}", "about_once_every_days": round(f["every_days"]),
                        "beyond_history": f["beyond"], "series": [i for i in (f["series_id"], f["other_series"]) if i], "cite": cite})
        return {"method": "Statistics calibrated on each graph's own last 13 months; 'about once every N days' is how rare the "
                          "change is in that history. Findings describe what changed, not why.",
                "detectors": {k: v[1] for k, v in detectors.DETECTORS.items()}, "results": out}

    def outages(zone: str = "", state: str = "now", fuel: str = "", kind: str = "", start: str = "", end: str = "",
                query: str = "", limit: int = 15) -> dict:
        if not config.ENTSOE_TOKEN:
            return {"error": "outages are not collected: ENTSOE_TOKEN is not set"}
        zone = zone.strip().upper()
        if zone and zone not in config.OUTAGE_ZONES:
            return {"error": f"unknown zone; valid: {config.OUTAGE_ZONES}"}
        if state not in ("now", "upcoming", "recent", "window", "all"):
            return {"error": "state must be now, upcoming, recent, window or all"}
        now = datetime.now(UTC)
        t0, t1 = parse_time(start, now - timedelta(days=1)), parse_time(end, now)
        if start or end:
            state = "window"
        rows = plants.search(zone or None, fuel or None, kind or None, state, query or None, start=t0, end=t1,
                             limit=max(1, min(int(limit), 40)))
        out = []
        for o in rows:
            d = plants.as_dict(o)
            d["cite"] = src.add(f"outage:{d['id']}", "data",
                                f"Outage report: {d['unit']} ({d['zone_label']}), ENTSO-E Transparency Platform A80, revision {d['revision']}",
                                "https://transparency.entsoe.eu/", (d["published_at"] or "")[:10] or None,
                                catalog.ENTSOE_LICENCE)
            out.append(d)
        totals = plants.summary(now)
        for z in totals["zones"]:
            z["cite"] = _series_cite(src, f"{z['zone'].lower()}.outage.total", now - timedelta(hours=1), now)
        return {"method": "REMIT reports of power plants (100 MW and more) on the ENTSO-E Transparency Platform. 'kind' is "
                          "planned or forced (unplanned). unavailable_mw is the largest gap between the unit's nominal and "
                          "available capacity during the outage. Graphs of hourly unavailable capacity per zone are series "
                          "<zone>.outage.total/forced/nuclear/gas/coal/hydro (use series_stats or make_chart on them).",
                "state": state, "unavailable_now_by_zone": totals["zones"], "results": out}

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
        if kind in ("watch", "news", "event", "change"):
            conds.append("a.kind = %s")
            params.append(kind)
        rows = _rows(f"""SELECT a.*, coalesce(w.series_id, f.series_id) AS series_id, f.other_series, n.url, n.source, n.published_at
                         FROM alerts a LEFT JOIN watches w ON w.id = a.watch_id LEFT JOIN news_items n ON n.id = a.news_id
                         LEFT JOIN findings f ON f.id = a.finding_id
                         WHERE {' AND '.join(conds)} ORDER BY coalesce(a.peak_ts, a.ts_start, a.created_at) DESC LIMIT %s""",
                     (*params, max(1, min(int(limit), 50))))
        out = []
        for r in rows:
            if r["kind"] == "watch":
                cite = _series_cite(src, r["series_id"], r["ts_start"], r["ts_end"])
            elif r["kind"] == "change":
                cite = "".join(_series_cite(src, i, r["ts_start"], r["ts_end"]) for i in (r["series_id"], r["other_series"]) if i)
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


    # ------------------------------------------------------------ charts
    def _defs(ids: list[str]) -> list[tuple[str, str, str]]:
        out = []
        for i in ids:
            d = catalog.definition(i)
            out.append((i, d.name if d else i, d.unit if d else ""))
        return out

    def _step_minutes(ids: list[str], t0: datetime, t1: datetime) -> dict[str, float]:
        rows = _rows("""SELECT series_id, extract(epoch FROM max(ts) - min(ts)) / nullif(count(*) - 1, 0) / 60 AS m
                        FROM observations WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s GROUP BY series_id""", (ids, t0, t1))
        return {r["series_id"]: float(r["m"]) for r in rows if r["m"]}

    def make_chart(kind: str, series_ids: list[str], start: str, end: str, title: str = "", group_by: str = "day",
                   agg: str = "mean", level: float | None = None, reference_lines: list[float] | None = None) -> dict:
        if len(src.charts) >= 4:
            return {"error": "at most 4 charts per answer"}
        if kind not in CHART_KINDS:
            return {"error": f"kind must be one of {list(CHART_KINDS)}"}
        t0 = parse_time(start, datetime.now(UTC) - timedelta(days=7))
        t1 = parse_time(end, datetime.now(UTC))
        if t1 <= t0:
            return {"error": "end must be after start"}
        limits = {"line": 6, "bar": 3, "scatter": 2, "histogram": 1, "profile": 4}
        ids = list(dict.fromkeys(series_ids))[:limits[kind]]
        if kind == "scatter" and len(ids) != 2:
            return {"error": "scatter needs exactly two series: x first, y second"}
        defs = _defs(ids)
        have = {r["series_id"] for r in _rows("""SELECT DISTINCT series_id FROM observations
                                                  WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s""", (ids, t0, t1))}
        missing = [i for i in ids if i not in have]
        if missing:
            return {"error": f"no data for {missing} in this window; check ids with list_series"}
        units = {u for _, _, u in defs}
        if kind in ("line", "bar", "profile") and len(units) > 1 and agg not in ("hours_below", "hours_above"):
            return {"error": f"series have different units {sorted(units)}: one chart has one axis. Make one chart per unit, "
                             "or a scatter of two series."}
        cite = "".join(_series_cite(src, i, t0, t1) for i in ids)
        n = len(src.charts) + 1
        spec: dict = {"n": n, "kind": kind, "title": title or ", ".join(nm for _, nm, _ in defs), "cite": cite,
                      "window": [t0.isoformat(), t1.isoformat()], "unit": defs[0][2]}
        summary: dict = {}

        if kind == "line":
            need = (t1 - t0).total_seconds() / 400
            bucket = next((b for b in BUCKETS if b >= need), BUCKETS[-1])
            rows = _rows("""SELECT series_id, extract(epoch FROM date_bin(%s, ts, timestamptz '2000-01-01 00:00:00+00'))::bigint AS t,
                                   avg(value) AS v, min(value) AS lo, max(value) AS hi, count(*) AS c
                            FROM observations WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s AND value IS NOT NULL
                            GROUP BY 1, 2 ORDER BY 1, 2""", (timedelta(seconds=bucket), ids, t0, t1))
            series = []
            for i, nm, _u in defs:
                rs = [r for r in rows if r["series_id"] == i]
                agg_ = any(r["c"] > 1 for r in rs)
                vals = [r["v"] for r in rs]
                series.append({"id": i, "label": nm, "t": [r["t"] for r in rs], "v": [round(x, 3) for x in vals],
                               "lo": [round(r["lo"], 3) for r in rs] if agg_ else None,
                               "hi": [round(r["hi"], 3) for r in rs] if agg_ else None, "aggregated": agg_})
                if vals:
                    summary[i] = {"mean": round(sum(vals) / len(vals), 2), "min": round(min(r["lo"] for r in rs), 2),
                                  "max": round(max(r["hi"] for r in rs), 2)}
            spec.update(series=series, bucket_minutes=bucket // 60,
                        reference_lines=[float(x) for x in (reference_lines or [])][:3])

        elif kind == "bar":
            if group_by not in ("hour", "day", "week", "month", "weekday"):
                return {"error": "group_by must be hour, day, week, month or weekday"}
            if agg not in ("mean", "min", "max", "hours_below", "hours_above"):
                return {"error": "agg must be mean, min, max, hours_below or hours_above"}
            if agg.startswith("hours_") and level is None:
                return {"error": f"agg={agg} needs level"}
            local = "(ts AT TIME ZONE 'Europe/Brussels')"
            key = {"hour": f"extract(hour FROM {local})::int", "weekday": f"extract(isodow FROM {local})::int",
                   "day": f"date_trunc('day', {local})", "week": f"date_trunc('week', {local})",
                   "month": f"date_trunc('month', {local})"}[group_by]
            if agg.startswith("hours_"):
                op = "<" if agg == "hours_below" else ">"
                expr = f"count(*) FILTER (WHERE value {op} %s)"
                params: tuple = (float(level), ids, t0, t1)
            else:
                expr, params = f"{ {'mean': 'avg'}.get(agg, agg)}(value)", (ids, t0, t1)
            rows = _rows(f"""SELECT series_id, {key} AS k, {expr} AS v FROM observations
                             WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s AND value IS NOT NULL
                             GROUP BY 1, 2 ORDER BY 2""", params)
            steps = _step_minutes(ids, t0, t1) if agg.startswith("hours_") else {}
            keys = sorted({r["k"] for r in rows})
            if len(keys) > 120:
                return {"error": f"{len(keys)} bars is too many: use a coarser group_by"}
            days = ["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

            def label(k) -> str:
                if group_by == "hour":
                    return f"{k:02d}:00"
                if group_by == "weekday":
                    return days[k]
                if group_by == "month":
                    return k.strftime("%b %Y")
                return k.strftime("%a %d %b") if group_by == "day" else "wk of " + k.strftime("%d %b")
            series = []
            for i, nm, _u in defs:
                by = {r["k"]: r["v"] for r in rows if r["series_id"] == i}
                f = steps.get(i, 15) / 60 if agg.startswith("hours_") else 1
                vals = [round(float(by[k]) * f, 3) if by.get(k) is not None else None for k in keys]
                series.append({"id": i, "label": nm, "v": vals})
                got = [(label(k), v) for k, v in zip(keys, vals) if v is not None]
                if got:
                    hi_ = max(got, key=lambda x: x[1])
                    lo_ = min(got, key=lambda x: x[1])
                    summary[i] = {"highest": {"at": hi_[0], "value": hi_[1]}, "lowest": {"at": lo_[0], "value": lo_[1]},
                                  "total" if agg.startswith("hours_") else "average": round(sum(v for _, v in got) / (1 if agg.startswith("hours_") else len(got)), 2)}
            unit = "h" if agg.startswith("hours_") else defs[0][2]
            what = {"mean": "average", "min": "minimum", "max": "maximum",
                    "hours_below": f"hours below {level:g} {defs[0][2]}" if level is not None else "",
                    "hours_above": f"hours above {level:g} {defs[0][2]}" if level is not None else ""}[agg]
            spec.update(categories=[label(k) for k in keys], series=series, unit=unit, agg=what, group_by=group_by)

        elif kind == "scatter":
            (xi, xn, xu), (yi, yn, yu) = defs
            rows = _rows("""SELECT date_trunc('hour', ts) AS h, series_id, avg(value) AS v FROM observations
                            WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s AND value IS NOT NULL GROUP BY 1, 2""", (ids, t0, t1))
            by: dict = {}
            for r in rows:
                by.setdefault(r["h"], {})[r["series_id"]] = r["v"]
            pts = sorted((h, d[xi], d[yi]) for h, d in by.items() if xi in d and yi in d)
            if len(pts) < 10:
                return {"error": f"only {len(pts)} hours where both series have data"}
            import numpy as np
            x = np.array([p[1] for p in pts], dtype=float)
            y = np.array([p[2] for p in pts], dtype=float)
            r_ = float(np.corrcoef(x, y)[0, 1])
            slope, icpt = (float(c) for c in np.polyfit(x, y, 1))
            if len(pts) > 2500:
                keep = np.linspace(0, len(pts) - 1, 2500).astype(int)
                pts = [pts[k] for k in keep]
            spec.update(x={"id": xi, "label": xn, "unit": xu}, y={"id": yi, "label": yn, "unit": yu},
                        points=[[int(p[0].timestamp()), round(p[1], 3), round(p[2], 3)] for p in pts],
                        fit={"slope": slope, "intercept": icpt, "r": round(r_, 3)}, count=len(x))
            summary = {"hours": len(x), "pearson_r": round(r_, 3), "r_squared": round(r_ * r_, 3),
                       "slope": f"{slope:.4g} {yu} per {xu}", "note": "Hourly averages. Correlation is not causation."}

        elif kind == "histogram":
            import numpy as np
            i, nm, u = defs[0]
            vals = np.array([r["value"] for r in _rows("""SELECT value FROM observations WHERE series_id = %s AND ts >= %s
                                                          AND ts < %s AND value IS NOT NULL""", (i, t0, t1))], dtype=float)
            if len(vals) < 10:
                return {"error": "fewer than 10 values in this window"}
            lo_, hi_ = np.percentile(vals, [0.5, 99.5])
            if lo_ == hi_:
                lo_, hi_ = float(vals.min()), float(vals.max()) + 1e-9
            counts, edges = np.histogram(np.clip(vals, lo_, hi_), bins=min(40, max(10, int(len(vals) ** 0.5))))
            pct = {f"p{q}": round(float(np.percentile(vals, q)), 2) for q in (5, 25, 50, 75, 95)}
            spec.update(edges=[round(float(e), 3) for e in edges], counts=[int(c) for c in counts], percentiles=pct,
                        count=int(len(vals)), clipped=bool(vals.min() < lo_ or vals.max() > hi_), label=nm,
                        reference_lines=[float(x) for x in (reference_lines or [])][:3])
            summary = {"values": int(len(vals)), **pct, "mean": round(float(vals.mean()), 2), "min": round(float(vals.min()), 2),
                       "max": round(float(vals.max()), 2)}

        else:  # profile: average by hour of day (Brussels)
            rows = _rows("""SELECT series_id, extract(hour FROM ts AT TIME ZONE 'Europe/Brussels')::int AS h, avg(value) AS v,
                                   percentile_cont(0.1) WITHIN GROUP (ORDER BY value) AS lo,
                                   percentile_cont(0.9) WITHIN GROUP (ORDER BY value) AS hi
                            FROM observations WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s AND value IS NOT NULL
                            GROUP BY 1, 2 ORDER BY 1, 2""", (ids, t0, t1))
            series = []
            for i, nm, _u in defs:
                rs = {r["h"]: r for r in rows if r["series_id"] == i}
                v = [round(rs[h]["v"], 3) if h in rs else None for h in range(24)]
                series.append({"id": i, "label": nm, "v": v, "lo": [round(rs[h]["lo"], 3) if h in rs else None for h in range(24)],
                               "hi": [round(rs[h]["hi"], 3) if h in rs else None for h in range(24)]})
                got = [(h, x) for h, x in enumerate(v) if x is not None]
                if got:
                    summary[i] = {"peak_hour": f"{max(got, key=lambda g: g[1])[0]:02d}:00", "peak": max(x for _, x in got),
                                  "low_hour": f"{min(got, key=lambda g: g[1])[0]:02d}:00", "low": min(x for _, x in got)}
            spec.update(series=series, band="10th to 90th percentile")

        src.charts.append(spec)
        return {"chart": n, "placeholder": f"[[chart:{n}]]", "title": spec["title"], "cite": cite, "summary": summary,
                "how_to_use": "Put the placeholder on its own line where the chart belongs. Describe what it shows, citing cite."}

    s = {"type": "string"}
    arr = {"type": "array", "items": {"type": "string"}}
    personal = [ToolSpec("my_alerts", "The colleague's personal alerts: their own thresholds crossed, anomaly events on rules they "
                         "follow, changes in the graphs they follow (level shifts, wider swings, trends, unusual daily patterns, "
                         "records, broken links between graphs) and news picked for their profile. Use it for 'what matters to "
                         "me', 'what did I miss'.",
                         {"type": "object", "properties": {"since": {**s, "description": "default: 7 days ago"},
                                                           "kind": {**s, "enum": ["watch", "news", "event", "change"]},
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
        ToolSpec("make_chart", "Draw a chart from the database for the answer. Use it when a picture helps: trends, comparisons, "
                 "distributions, relationships, daily patterns, or when asked to plot. Kinds: line (up to 6 series with the same "
                 "unit over time; reference_lines draws levels such as 0 or a threshold), bar (per hour, day, week, month or "
                 "weekday: mean, min, max, or hours_below / hours_above a level, up to 3 series), scatter (two series, hourly "
                 "averages, with Pearson r and a fitted line: x first, y second), histogram (distribution of one series, with "
                 "percentiles), profile (average by hour of day with a 10-90 percentile band). Different units never share an "
                 "axis: make one chart per unit. Returns a placeholder like [[chart:1]] to put on its own line, a summary of "
                 "what the chart shows, and a cite. At most 4 charts per answer.",
                 {"type": "object", "properties": {
                     "kind": {**s, "enum": list(CHART_KINDS)}, "series_ids": arr, "start": s, "end": s,
                     "title": {**s, "description": "short, says what is shown, e.g. 'Imbalance price, 1-5 Dec'"},
                     "group_by": {**s, "enum": ["hour", "day", "week", "month", "weekday"], "description": "bar only"},
                     "agg": {**s, "enum": ["mean", "min", "max", "hours_below", "hours_above"], "description": "bar only"},
                     "level": {"type": "number", "description": "for hours_below / hours_above"},
                     "reference_lines": {"type": "array", "items": {"type": "number"}, "description": "line and histogram: up to 3 levels"}},
                  "required": ["kind", "series_ids", "start", "end"]}, make_chart),
        ToolSpec("find_events", "Anomaly events found by the rules (price spikes, negative prices, large imbalance, forecast misses, "
                 "FCR price jumps), newest first, with counts per rule. An event groups consecutive points beyond a rule's "
                 "threshold, so event counts are not point counts. Use it for 'what happened' and 'has this happened before'.",
                 {"type": "object", "properties": {"start": s, "end": s,
                                                   "rule": {**s, "description": "comma-separated rule ids: " + ", ".join(sorted(RULE_IDS))},
                                                   "severity": {**s, "description": "warning, serious, critical"},
                                                   "limit": {"type": "integer"}}}, find_events),
        ToolSpec("what_changed", "Changes the detectors found in the graphs over the last days, rarest first: level shifts "
                 "(last 3 days against the 4 weeks before), wider swings, steady two-week trends, unusual daily patterns, "
                 "highest or lowest in N days, and graphs that stopped moving together; also on forecast errors and price "
                 "spreads. Each says how rare it is in the graph's own history. Use it for 'what changed', 'anything unusual "
                 "this week', or to explain a change alert. Filter by series ids or detector.",
                 {"type": "object", "properties": {"days": {"type": "integer", "description": "look back this many days (default 7)"},
                                                   "series_ids": arr,
                                                   "detector": {**s, "enum": sorted(detectors.DETECTORS)},
                                                   "min_every_days": {"type": "number", "description": "only changes at least this rare (default 10)"},
                                                   "limit": {"type": "integer"}}}, what_changed),
        ToolSpec("outages", "Power plant outages reported on the ENTSO-E Transparency Platform (REMIT) for Belgium, France, "
                 "the Netherlands and Germany-Luxembourg: unit, fuel, MW unavailable, planned or unplanned (forced), start, end "
                 "and the stated reason. Also the capacity unavailable now per zone. Use it for 'which plants are down', "
                 "'is Doel/Tihange running', French nuclear availability, and to explain price or imbalance moves.",
                 {"type": "object", "properties": {"zone": {**s, "enum": ["BE", "FR", "NL", "DE-LU"]},
                                                   "state": {**s, "enum": ["now", "upcoming", "recent", "all"],
                                                             "description": "now (default), upcoming (next 30 days), recent (ended in the last 14 days)"},
                                                   "fuel": {**s, "description": "nuclear, gas, hard coal, lignite, hydro, oil, biomass, wind, storage, ..."},
                                                   "kind": {**s, "enum": ["planned", "forced"]},
                                                   "start": {**s, "description": "with end: outages overlapping this window"},
                                                   "end": s, "query": {**s, "description": "words in unit, plant or reason"},
                                                   "limit": {"type": "integer"}}}, outages),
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
