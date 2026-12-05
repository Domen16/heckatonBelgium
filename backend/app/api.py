"""Read-only HTTP API over the collected data.

    uvicorn app.api:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import csv
import io
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import StreamingResponse
from psycopg.rows import dict_row

from . import anomalies, catalog, config, db
from .sources import entsoe, news

UTC = timezone.utc
NICE_BUCKETS = [60, 300, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800]
MAX_IDS = 40


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.open_pool()
    db.init_schema()
    yield
    db.pool.close()


app = FastAPI(title="Grid Intel API", version="0.1.0", lifespan=lifespan,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json",
              description="Belgian power-market data collected from public sources. Read-only.")
app.add_middleware(GZipMiddleware, minimum_size=2048)


# ---------------------------------------------------------------- helpers

def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def _ids(ids: str) -> list[str]:
    out = [i.strip() for i in ids.split(",") if i.strip()]
    if not out:
        raise HTTPException(400, "ids is required (comma-separated series ids)")
    if len(out) > MAX_IDS:
        raise HTTPException(400, f"at most {MAX_IDS} series per request")
    return out


def _time(value: str | None, default: datetime) -> datetime:
    if not value:
        return default
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, f"bad timestamp {value!r}; use ISO 8601") from None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


class _Cache:
    def __init__(self, ttl: float):
        self.ttl, self.at, self.value, self.lock = ttl, 0.0, None, threading.Lock()

    def get(self, fn):
        with self.lock:
            if self.value is None or time.monotonic() - self.at > self.ttl:
                self.value, self.at = fn(), time.monotonic()
            return self.value


_series_cache = _Cache(90)


# ---------------------------------------------------------------- endpoints

@app.get("/api/health")
def health():
    _rows("SELECT 1 AS ok")
    return {"ok": True, "time": datetime.now(UTC)}


@app.get("/api/series")
def series():
    """Every series with its source, licence and coverage (row count, first/last timestamp)."""
    def load():
        return _rows(
            """SELECT s.id, s.name, s.unit, s.category, s.source, s.source_url, s.license, s.resolution,
                      s.description, s.sort_order, st.n, st.first_ts, st.last_ts, st.last_fetched
               FROM series s
               LEFT JOIN (SELECT series_id, count(*) AS n, min(ts) AS first_ts, max(ts) AS last_ts,
                                 max(fetched_at) AS last_fetched
                          FROM observations GROUP BY series_id) st ON st.series_id = s.id
               ORDER BY s.sort_order, s.id""")
    order = {c: i for i, c in enumerate(catalog.CATEGORIES)}
    rows = sorted(_series_cache.get(load), key=lambda r: (order.get(r["category"], 99), r["sort_order"], r["id"]))
    return {"categories": catalog.CATEGORIES, "series": rows}


@app.get("/api/latest")
def latest(ids: str = Query(..., description="comma-separated series ids")):
    """Latest value at or before now for each series (forecast series: the value for the current interval)."""
    rows = _rows(
        """SELECT s.id, s.name, s.unit, o.ts, o.value, o.quality, o.fetched_at
           FROM series s
           CROSS JOIN LATERAL (SELECT ts, value, quality, fetched_at FROM observations
                               WHERE series_id = s.id AND ts <= now() ORDER BY ts DESC LIMIT 1) o
           WHERE s.id = ANY(%s)""", (_ids(ids),))
    return {r["id"]: r for r in rows}


@app.get("/api/observations")
def observations(ids: str, start: str | None = None, end: str | None = None,
                 max_points: int = Query(3000, ge=50, le=20000)):
    """Time series for up to 40 series. Long ranges are bucketed (avg, with min/max per bucket)."""
    now = datetime.now(UTC)
    t_end = _time(end, now)
    t_start = _time(start, t_end - timedelta(days=1))
    if t_start >= t_end:
        raise HTTPException(400, "start must be before end")
    need = (t_end - t_start).total_seconds() / max_points
    bucket = next((b for b in NICE_BUCKETS if b >= need), NICE_BUCKETS[-1])
    id_list = _ids(ids)
    rows = _rows(
        """SELECT series_id,
                  extract(epoch FROM date_bin(%(b)s, ts, timestamptz '2000-01-01 00:00:00+00'))::bigint AS t,
                  avg(value) AS v, min(value) AS lo, max(value) AS hi, count(*) AS n
           FROM observations
           WHERE series_id = ANY(%(ids)s) AND ts >= %(s)s AND ts < %(e)s AND value IS NOT NULL
           GROUP BY series_id, t ORDER BY series_id, t""",
        {"b": timedelta(seconds=bucket), "ids": id_list, "s": t_start, "e": t_end})
    out: dict[str, dict] = {i: {"t": [], "v": [], "lo": [], "hi": [], "aggregated": False} for i in id_list}
    for r in rows:
        s = out[r["series_id"]]
        s["t"].append(r["t"])
        s["v"].append(round(r["v"], 3))
        s["lo"].append(round(r["lo"], 3))
        s["hi"].append(round(r["hi"], 3))
        if r["n"] > 1:
            s["aggregated"] = True
    for s in out.values():
        if not s["aggregated"]:
            s["lo"] = s["hi"] = None
    return {"start": t_start, "end": t_end, "bucket_seconds": bucket, "series": out}


@app.get("/api/observations.csv")
def observations_csv(ids: str, start: str | None = None, end: str | None = None):
    """Raw rows (no bucketing): series_id, ts (UTC), value, quality, fetched_at."""
    now = datetime.now(UTC)
    t_end = _time(end, now)
    t_start = _time(start, t_end - timedelta(days=7))
    id_list = _ids(ids)

    def stream():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["series_id", "ts_utc", "value", "quality", "fetched_at_utc"])
        with db.pool.connection() as conn:
            with conn.cursor(name="csv_export") as cur:
                cur.itersize = 5000
                cur.execute(
                    """SELECT series_id, ts, value, quality, fetched_at FROM observations
                       WHERE series_id = ANY(%s) AND ts >= %s AND ts < %s ORDER BY series_id, ts""",
                    (id_list, t_start, t_end))
                for i, (sid, ts, v, q, f) in enumerate(cur, 1):
                    w.writerow([sid, ts.astimezone(UTC).isoformat(), v, q or "", f.astimezone(UTC).isoformat()])
                    if i % 5000 == 0:
                        yield buf.getvalue()
                        buf.seek(0)
                        buf.truncate()
        yield buf.getvalue()

    name = f"grid-intel_{t_start:%Y%m%d}-{t_end:%Y%m%d}.csv"
    return StreamingResponse(stream(), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/events")
def events(limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0),
           rule: str | None = None, severity: str | None = None, series_id: str | None = None,
           start: str | None = None, end: str | None = None):
    conds, params = [], {"limit": limit, "offset": offset}
    for col, val in (("e.rule", rule), ("e.severity", severity), ("e.series_id", series_id)):
        if val:
            conds.append(f"{col} = ANY(%({col[2:]})s)")
            params[col[2:]] = val.split(",")
    if start:
        conds.append("e.ts_end >= %(start)s")
        params["start"] = _time(start, datetime.now(UTC))
    if end:
        conds.append("e.ts_start < %(end)s")
        params["end"] = _time(end, datetime.now(UTC))
    where = f"WHERE {' AND '.join(conds)}" if conds else ""
    rows = _rows(f"""SELECT e.*, s.name AS series_name, s.unit AS series_unit FROM events e
                     LEFT JOIN series s ON s.id = e.series_id {where}
                     ORDER BY e.ts_start DESC LIMIT %(limit)s OFFSET %(offset)s""", params)
    total = _rows(f"SELECT count(*) AS n FROM events e {where}", params)[0]["n"]
    counts = _rows("SELECT rule, severity, count(*) AS n FROM events GROUP BY rule, severity ORDER BY rule, severity")
    return {"total": total, "events": rows, "counts": counts,
            "rules": [{"id": r.id, "series_id": r.series_id, "label": r.label, "threshold": r.threshold, "unit": r.unit,
                       "compare_to": r.minus_series} for r in anomalies.rules()]}


@app.get("/api/events/{event_id}")
def event(event_id: int):
    rows = _rows("""SELECT e.*, s.name AS series_name, s.unit AS series_unit, s.source AS series_source,
                           s.source_url AS series_source_url, s.license AS series_license
                    FROM events e LEFT JOIN series s ON s.id = e.series_id WHERE e.id = %s""", (event_id,))
    if not rows:
        raise HTTPException(404, "event not found")
    ev = rows[0]
    rule = next((r for r in anomalies.rules() if r.id == ev["rule"]), None)
    window_start, window_end = ev["ts_start"] - timedelta(hours=24), ev["ts_end"] + timedelta(hours=12)
    nearby = _rows("""SELECT id, source, url, title, summary, language, scope, published_at FROM news_items
                      WHERE published_at >= %s AND published_at < %s AND scope <> 'general'
                      ORDER BY published_at DESC LIMIT 60""", (window_start, window_end))
    return {"event": ev, "compare_to": rule.minus_series if rule else None,
            "news_window": {"start": window_start, "end": window_end}, "news": nearby}


@app.get("/api/news")
def news_items(limit: int = Query(50, ge=1, le=500), before: str | None = None, source: str | None = None,
               scope: str | None = None, q: str | None = None, start: str | None = None, end: str | None = None):
    conds, params = [], {"limit": limit}
    if before:
        conds.append("published_at < %(before)s")
        params["before"] = _time(before, datetime.now(UTC))
    if source:
        conds.append("source = ANY(%(source)s)")
        params["source"] = source.split(",")
    if scope:
        conds.append("scope = ANY(%(scope)s)")
        params["scope"] = scope.split(",")
    if q:
        conds.append("(title ILIKE %(q)s OR summary ILIKE %(q)s)")
        params["q"] = f"%{q}%"
    if start:
        conds.append("published_at >= %(start)s")
        params["start"] = _time(start, datetime.now(UTC))
    if end:
        conds.append("published_at < %(end)s")
        params["end"] = _time(end, datetime.now(UTC))
    where = f"WHERE {' AND '.join(conds)}" if conds else ""
    rows = _rows(f"""SELECT id, source, url, title, summary, language, scope, published_at, fetched_at
                     FROM news_items {where} ORDER BY published_at DESC NULLS LAST, id DESC LIMIT %(limit)s""", params)
    return {"items": rows, "next_before": rows[-1]["published_at"] if len(rows) == limit else None}


@app.get("/api/news/sources")
def news_sources():
    rows = _rows("""SELECT source, scope, count(*) AS n, max(published_at) AS last_published, max(fetched_at) AS last_fetched
                    FROM news_items GROUP BY source, scope ORDER BY source""")
    configured = [{"source": s, "url": u, "language": lang, "scope": sc} for s, u, lang, sc in news.FEEDS]
    configured.append({"source": "Elia Open Data news", "url": "https://opendata.elia.be/explore/dataset/open-data-news/",
                       "language": "en", "scope": "tso"})
    return {"sources": rows, "configured": configured}


@app.get("/api/status")
def status():
    jobs = _rows("""SELECT DISTINCT ON (job) job, started_at, finished_at, status, n_rows, message
                    FROM collector_runs ORDER BY job, started_at DESC""")
    last_ok = {r["job"]: r["t"] for r in _rows(
        "SELECT job, max(finished_at) AS t FROM collector_runs WHERE status = 'ok' GROUP BY job")}
    errors_24h = {r["job"]: r["n"] for r in _rows(
        "SELECT job, count(*) AS n FROM collector_runs WHERE status = 'error' AND started_at > now() - interval '24 hours' GROUP BY job")}
    runs_24h = {r["job"]: r["n"] for r in _rows(
        "SELECT job, count(*) AS n FROM collector_runs WHERE started_at > now() - interval '24 hours' GROUP BY job")}
    for j in jobs:
        j["last_ok"] = last_ok.get(j["job"])
        j["errors_24h"] = errors_24h.get(j["job"], 0)
        j["runs_24h"] = runs_24h.get(j["job"], 0)
    state = _rows("SELECT * FROM sync_state ORDER BY key")
    size = _rows("""SELECT pg_database_size(current_database()) AS db_bytes,
                           (SELECT reltuples::bigint FROM pg_class WHERE relname = 'observations') AS observations_estimate,
                           (SELECT count(*) FROM news_items) AS news, (SELECT count(*) FROM events) AS events,
                           (SELECT count(*) FROM series) AS series""")[0]
    recent_errors = _rows("""SELECT job, started_at, message FROM collector_runs WHERE status = 'error'
                             ORDER BY started_at DESC LIMIT 20""")
    return {"now": datetime.now(UTC), "jobs": jobs, "sync_state": state, "db": size, "recent_errors": recent_errors,
            "config": {"backfill_start": config.BACKFILL_START, "price_zones": config.PRICE_ZONES,
                       "fcr_backfill_days": config.FCR_BACKFILL_DAYS, "entsoe_enabled": entsoe.enabled(),
                       "user_agent": config.USER_AGENT}}
