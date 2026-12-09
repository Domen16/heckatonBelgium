"""Read-only HTTP API over the collected data.

    uvicorn app.api:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import csv
import io
import json
import logging
import queue
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import StreamingResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from . import anomalies, catalog, config, db, outages as plants
from .ai import (agents as agent_reg, chat, classifier, composer, dataset, detectors, embed, evidence, investigate, laya,
                 laya_label, links, llm, news_laya, newsmatch, notify, options, taxonomy, thresholds)
from .ai import profile as profiles
from .sources import entsoe, news

logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)
for _noisy in ("httpx", "httpx2"):  # one INFO line per HTTP request
    logging.getLogger(_noisy).setLevel(logging.WARNING)

UTC = timezone.utc
NICE_BUCKETS = [60, 300, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800]
MAX_IDS = 40


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.open_pool()
    db.init_schema()
    agent_reg.seed()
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
               scope: str | None = None, q: str | None = None, start: str | None = None, end: str | None = None,
               role: str | None = None, min_importance: str | None = None):
    """News, newest first, with the best available label (human > Claude > local classifier).
    role filters on the products a role follows; min_importance on the label."""
    conds, params = [], {"limit": limit}
    if before:
        conds.append("n.published_at < %(before)s")
        params["before"] = _time(before, datetime.now(UTC))
    if source:
        conds.append("n.source = ANY(%(source)s)")
        params["source"] = source.split(",")
    if scope:
        conds.append("n.scope = ANY(%(scope)s)")
        params["scope"] = scope.split(",")
    if q:
        conds.append("(n.title ILIKE %(q)s OR n.summary ILIKE %(q)s)")
        params["q"] = f"%{q}%"
    if start:
        conds.append("n.published_at >= %(start)s")
        params["start"] = _time(start, datetime.now(UTC))
    if end:
        conds.append("n.published_at < %(end)s")
        params["end"] = _time(end, datetime.now(UTC))
    if role:
        if role not in taxonomy.ROLES:
            raise HTTPException(400, f"unknown role; one of {', '.join(taxonomy.ROLES)}")
        conds.append("lab.products && %(products)s")
        params["products"] = taxonomy.ROLES[role]["products"]
    if min_importance:
        if min_importance not in taxonomy.IMPORTANCE[:3]:
            raise HTTPException(400, "min_importance: high, medium or low")
        conds.append("lab.importance = ANY(%(imp)s)")
        params["imp"] = taxonomy.IMPORTANCE[:taxonomy.IMPORTANCE.index(min_importance) + 1]
    where = f"WHERE {' AND '.join(conds)}" if conds else ""
    rows = _rows(f"""SELECT n.id, n.source, n.url, n.title, n.summary, n.language, n.scope, n.published_at, n.fetched_at,
                            lab.labeler, lab.importance, lab.products, lab.item_type, lab.markets, lab.companies,
                            (SELECT sum(rating) FROM feedback f WHERE f.kind = 'news' AND f.target_id = n.id) AS votes
                     FROM news_items n
                     LEFT JOIN LATERAL (SELECT * FROM news_labels l WHERE l.news_id = n.id
                                        ORDER BY {newsmatch.LABEL_PRIORITY} LIMIT 1) lab ON true
                     {where} ORDER BY n.published_at DESC NULLS LAST, n.id DESC LIMIT %(limit)s""", params)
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


# ---------------------------------------------------------------- AI layer

@app.get("/api/ai/status")
def ai_status():
    """Which LLM and local classifier are configured, and label counts."""
    with db.pool.connection() as conn:
        labels = dict(conn.execute("SELECT labeler, count(*) FROM news_labels GROUP BY labeler").fetchall())
        briefings = conn.execute("SELECT count(*), count(*) FILTER (WHERE narrative IS NOT NULL) FROM briefings").fetchone()
        chats = conn.execute("SELECT count(*) FROM chat_logs").fetchone()[0]
    return {"llm": llm.describe(), "classifier": classifier.status(), "labels": labels,
            "briefings": {"total": briefings[0], "with_text": briefings[1]}, "chats": chats,
            "roles": {k: v["label"] for k, v in taxonomy.ROLES.items()},
            "taxonomy": {"importance": taxonomy.IMPORTANCE, "products": taxonomy.PRODUCTS, "item_types": taxonomy.ITEM_TYPES,
                         "markets": taxonomy.MARKETS, "stances": taxonomy.STANCES}}


@app.get("/api/ai/stats")
def ai_stats():
    """Label counts, agreement between labellers (local vs Claude vs human), dataset splits, feedback."""
    return dataset.stats()


@app.get("/api/ai/training-data")
def training_data(split: Literal["train", "valid", "test", "dpo"], task: Literal["news", "laya", "all"] = "news"):
    """JSONL for the LoRA trainer (mlx_lm.lora chat format) or DPO pairs. task=news: news labels; task=laya: Laya's
    triage and routing decisions (Claude, colleagues and thumbs); all: both, so one adapter learns both jobs."""
    def gen():
        if task in ("news", "all"):
            yield from dataset.export(split)
        if task in ("laya", "all"):
            yield from laya_label.export(split)
    return StreamingResponse(gen(), media_type="application/x-ndjson",
                             headers={"Content-Disposition": f'attachment; filename="{split}.jsonl"'})


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=20)
    role: str | None = None
    profile_id: UUID | None = None
    conversation_id: UUID | None = None   # with profile_id: add to this conversation (history comes from the server)
    save: bool = True                     # with profile_id: keep the turn in a conversation (a new one if none given)


def _chat_args(req: ChatRequest) -> dict:
    pid = str(req.profile_id) if req.profile_id else None
    if pid and profiles.get(pid) is None:
        raise HTTPException(404, "profile not found")
    conv, title = None, None
    if pid and (req.save or req.conversation_id):
        try:
            conv, title = chat.open_conversation(pid, str(req.conversation_id) if req.conversation_id else None,
                                                 req.messages[-1].content)
        except LookupError:
            raise HTTPException(404, "conversation not found") from None
    return {"messages": [m.model_dump() for m in req.messages], "role": req.role, "profile_id": pid,
            "conversation_id": conv, "title": title}


@app.post("/api/chat")
def chat_endpoint(req: ChatRequest):
    """Ask a question. The assistant calls read-only tools and cites a source for every figure."""
    a = _chat_args(req)
    title = a.pop("title")
    try:
        return {**chat.ask(**a), "title": title}
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, default=str, ensure_ascii=False)}\n\n"


@app.post("/api/chat/stream")
def chat_stream(req: ChatRequest):
    """Like /api/chat, as server-sent events: start, one step per tool call while the assistant works, then done."""
    a = _chat_args(req)
    title = a.pop("title")
    q: queue.Queue = queue.Queue()

    def on_step(st) -> None:
        q.put({"type": "step", "tool": st.tool, "args": st.args, "ms": st.ms, "ok": st.ok, "summary": st.summary})

    def work() -> None:
        try:
            q.put({"type": "done", "result": {**chat.ask(**a, on_step=on_step), "title": title}})
        except Exception as e:  # noqa: BLE001  reported to the client, which shows it in the chat
            log.exception("chat stream failed")
            q.put({"type": "error", "error": f"{type(e).__name__}: {e}"})

    threading.Thread(target=work, daemon=True, name="chat-stream").start()

    def events():
        yield _sse({"type": "start", "conversation_id": a["conversation_id"], "title": title})
        while True:
            try:
                ev = q.get(timeout=10)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            yield _sse(ev)
            if ev["type"] in ("done", "error"):
                return

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _owned(profile_id: UUID, conversation_id: UUID) -> dict:
    rows = _rows("SELECT * FROM conversations WHERE id = %s AND profile_id = %s", (conversation_id, profile_id))
    if not rows:
        raise HTTPException(404, "conversation not found")
    return rows[0]


@app.get("/api/profiles/{profile_id}/conversations")
def conversations(profile_id: UUID, limit: int = Query(100, ge=1, le=500)):
    """A profile's conversations, newest first (pinned on top), with the number of turns."""
    return {"items": _rows("""SELECT c.id, c.title, c.pinned, c.created_at, c.updated_at,
                                     (SELECT count(*) FROM chat_logs l WHERE l.conversation_id = c.id) AS turns
                              FROM conversations c WHERE c.profile_id = %s
                              ORDER BY c.pinned DESC, c.updated_at DESC LIMIT %s""", (profile_id, limit))}


@app.get("/api/profiles/{profile_id}/conversations/{conversation_id}")
def conversation(profile_id: UUID, conversation_id: UUID):
    c = _owned(profile_id, conversation_id)
    c["turns"] = _rows("""SELECT l.id, l.created_at, l.question, l.answer, l.sources, l.steps, l.checks, l.charts,
                                 l.provider, l.model, l.ms, l.error,
                                 (SELECT sum(rating) FROM feedback f WHERE f.kind = 'chat' AND f.target_id = l.id) AS votes
                          FROM chat_logs l WHERE l.conversation_id = %s ORDER BY l.created_at""", (conversation_id,))
    return c


class ConversationPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    pinned: bool | None = None


@app.patch("/api/profiles/{profile_id}/conversations/{conversation_id}")
def conversation_update(profile_id: UUID, conversation_id: UUID, body: ConversationPatch):
    _owned(profile_id, conversation_id)
    with db.pool.connection() as conn:
        if body.title is not None:
            conn.execute("UPDATE conversations SET title = %s WHERE id = %s", (body.title.strip(), conversation_id))
        if body.pinned is not None:
            conn.execute("UPDATE conversations SET pinned = %s WHERE id = %s", (body.pinned, conversation_id))
    return _owned(profile_id, conversation_id)


@app.delete("/api/profiles/{profile_id}/conversations/{conversation_id}")
def conversation_delete(profile_id: UUID, conversation_id: UUID):
    _owned(profile_id, conversation_id)
    with db.pool.connection() as conn:
        conn.execute("DELETE FROM conversations WHERE id = %s", (conversation_id,))  # its turns go with it
    return {"deleted": str(conversation_id)}


@app.get("/api/chat/logs")
def chat_logs(limit: int = Query(30, ge=1, le=200)):
    return {"items": _rows("""SELECT c.id, c.created_at, c.question, c.answer, c.provider, c.model, c.ms, c.error, c.checks,
                                     (SELECT sum(rating) FROM feedback f WHERE f.kind = 'chat' AND f.target_id = c.id) AS votes
                              FROM chat_logs c ORDER BY c.created_at DESC LIMIT %s""", (limit,))}


@app.get("/api/events/{event_id}/briefing")
def event_briefing(event_id: int):
    """Latest briefing: analysts' facts, ranked news and (if an LLM is configured) the verified text."""
    b = composer.latest(event_id)
    if b is None:
        raise HTTPException(404, "event not found")
    return {"briefing": b, "llm": llm.describe()}


@app.post("/api/events/{event_id}/briefing")
def event_briefing_new(event_id: int):
    """Write a new briefing now (uses the LLM when configured)."""
    if composer.load_event(event_id) is None:
        raise HTTPException(404, "event not found")
    b = composer.compose(event_id, trigger="manual", use_llm=True, store=llm.get() is not None)
    return {"briefing": b, "llm": llm.describe()}


class FeedbackIn(BaseModel):
    kind: Literal["news", "event_news", "briefing", "chat"]
    target_id: int
    context_id: int | None = None
    rating: Literal[1, -1]
    comment: str | None = Field(None, max_length=2000)
    role: str | None = Field(None, max_length=40)


@app.post("/api/feedback")
def feedback(f: FeedbackIn):
    with db.pool.connection() as conn:
        fid = conn.execute("""INSERT INTO feedback (kind, target_id, context_id, rating, comment, role)
                              VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                           (f.kind, f.target_id, f.context_id, f.rating, f.comment, f.role)).fetchone()[0]
    return {"id": fid}


@app.get("/api/review/queue")
def review_queue(mode: Literal["disagree", "unreviewed", "random"] = "disagree", limit: int = Query(20, ge=1, le=100)):
    """Items for a colleague to label. 'disagree' first shows items where the local model and Claude differ."""
    base = """SELECT n.id, n.source, n.url, n.title, n.summary, n.language, n.scope, n.published_at,
                     coalesce(jsonb_object_agg(l.labeler, to_jsonb(l) - 'news_id') FILTER (WHERE l.labeler IS NOT NULL), '{}') AS labels
              FROM news_items n LEFT JOIN news_labels l ON l.news_id = n.id
              WHERE NOT EXISTS (SELECT 1 FROM news_labels h WHERE h.news_id = n.id AND h.labeler = 'human')
              GROUP BY n.id"""
    if mode == "disagree":
        sql = f"""SELECT * FROM ({base}) x WHERE labels ? 'local' AND labels ? 'claude'
                  AND (labels->'local'->>'importance' = 'none') <> (labels->'claude'->>'importance' = 'none')
                  ORDER BY published_at DESC LIMIT %s"""
    elif mode == "unreviewed":
        sql = f"SELECT * FROM ({base}) x WHERE scope <> 'general' ORDER BY published_at DESC NULLS LAST LIMIT %s"
    else:
        sql = f"SELECT * FROM ({base}) x ORDER BY random() LIMIT %s"
    return {"items": _rows(sql, (limit,))}


class LabelIn(BaseModel):
    importance: str
    products: list[str] = []
    item_type: str = "other"
    markets: list[str] = []
    companies: list[str] = []
    stance: str = "no position"


@app.post("/api/review/{news_id}")
def review_save(news_id: int, label: LabelIn):
    """Store a colleague's label. Human labels override Claude and the local model everywhere."""
    if not _rows("SELECT 1 AS ok FROM news_items WHERE id = %s", (news_id,)):
        raise HTTPException(404, "news item not found")
    try:
        lab = taxonomy.normalise(label.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    classifier.store(news_id, "human", None, lab)
    return {"ok": True, "label": lab}


# ---------------------------------------------------------------- personalisation

@app.get("/api/options")
def list_options():
    """Everything a colleague can follow, grouped by kind."""
    opts = options.all_options()
    return {"kinds": options.KIND_LABELS, "options": [{k: o[k] for k in ("kind", "key", "label", "group") if k in o} | ({"unit": o["unit"]} if "unit" in o else {}) for o in opts],
            "sensitivity": thresholds.SENSITIVITY, "forecast_pairs": thresholds.FORECAST_PAIRS,
            "embeddings": embed.available(), "llm": llm.describe()}


class SuggestIn(BaseModel):
    description: str = Field(min_length=15, max_length=4000)


@app.post("/api/profiles/suggest")
def profile_suggest(body: SuggestIn):
    """Suggestions from a description of the work: what to track, what may matter, and alert thresholds."""
    try:
        return profiles.suggest(body.description)
    except profiles.ProfileError as e:
        raise HTTPException(400, str(e)) from None


class ItemIn(BaseModel):
    kind: Literal["series", "rule", "product", "item_type", "market", "company"]
    key: str = Field(min_length=1, max_length=120)
    state: Literal["track", "maybe", "off"]
    origin: Literal["llm", "similarity", "dependency", "user"] | None = None
    reason: str | None = Field(None, max_length=500)
    score: float | None = None


class WatchIn(BaseModel):
    id: int | None = None
    series_id: str = Field(min_length=1, max_length=80)
    minus_series: str | None = Field(None, max_length=80)
    op: Literal["above", "below", "outside"]
    level: float
    enabled: bool = True
    origin: Literal["llm", "user"] | None = "user"
    reason: str | None = Field(None, max_length=500)


class ProfileIn(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    description: str = Field(max_length=4000)
    summary: str | None = Field(None, max_length=400)
    keywords: list[str] = Field(default_factory=list, max_length=12)
    min_importance: Literal["high", "medium", "low"] = "medium"
    news_alerts: bool = True
    change_alerts: bool = True
    change_sensitivity: Literal["rare", "normal", "more"] = "normal"
    muted_detectors: list[str] = Field(default_factory=list, max_length=40)
    items: list[ItemIn] = Field(default_factory=list, max_length=400)
    watches: list[WatchIn] = Field(default_factory=list, max_length=30)
    suggestion: dict | None = None


def _refresh_alerts(pid: str) -> None:
    threading.Thread(target=lambda: _safe(notify.run_profile, pid), daemon=True).start()


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception:
        logging.getLogger(__name__).exception("background job failed")


def _check_detectors(body: ProfileIn) -> None:
    bad = [d for d in body.muted_detectors if d not in detectors.DETECTORS]
    if bad:
        raise HTTPException(400, f"unknown detectors {bad}")


@app.post("/api/profiles")
def profile_create(body: ProfileIn):
    _check_detectors(body)
    try:
        pid = profiles.save(body.model_dump())
    except profiles.ProfileError as e:
        raise HTTPException(400, str(e)) from None
    _refresh_alerts(pid)
    return {"id": pid}


@app.get("/api/profiles/{profile_id}")
def profile_get(profile_id: UUID):
    p = profiles.get(str(profile_id))
    if p is None:
        raise HTTPException(404, "profile not found")
    return p


@app.put("/api/profiles/{profile_id}")
def profile_update(profile_id: UUID, body: ProfileIn):
    _check_detectors(body)
    try:
        pid = profiles.save(body.model_dump(exclude={"suggestion"}), str(profile_id))
    except profiles.ProfileError as e:
        raise HTTPException(404 if "not found" in str(e) else 400, str(e)) from None
    _refresh_alerts(pid)
    return {"id": pid}


@app.delete("/api/profiles/{profile_id}")
def profile_delete(profile_id: UUID):
    """Deletes the profile, its alerts, its conversations and its embedding."""
    if not profiles.delete(str(profile_id)):
        raise HTTPException(404, "profile not found")
    return {"deleted": True}


class BacktestIn(BaseModel):
    series_id: str
    minus_series: str | None = None
    op: Literal["above", "below", "outside"]
    level: float | None = None
    sensitivity: Literal["rare", "weekly", "daily"] | None = None


@app.post("/api/watches/backtest")
def watch_backtest(body: BacktestIn):
    """How often a threshold would have fired in the last 90 days; with a sensitivity instead of a level, suggests one."""
    if body.level is None:
        return thresholds.suggest_level(body.series_id, body.op, body.sensitivity or "weekly", body.minus_series)
    return {"level": body.level, "backtest": thresholds.backtest(body.series_id, body.op, body.level, body.minus_series)}


@app.get("/api/profiles/{profile_id}/alerts")
def profile_alerts(profile_id: UUID, unread: bool = False, limit: int = Query(100, ge=1, le=500)):
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(f"""SELECT a.*, coalesce(w.series_id, f.series_id) AS series_id, coalesce(w.minus_series, f.other_series) AS minus_series,
                                   w.op, w.level, n.url, n.source AS news_source,
                                   f.detector, f.direction, f.signal_kind, f.every_days, f.beyond, f.history_days, f.day_from, f.day_to, f.peak_day,
                                   f.chart,
                                   CASE WHEN d.id IS NOT NULL THEN jsonb_build_object('id', d.id, 'source', d.source, 'mode', d.mode,
                                       'model', d.model, 'important', d.important, 'rules_important', d.rules_important,
                                       'score', d.score, 'reason', d.reason, 'agents', d.agents) END AS decision,
                                   (SELECT jsonb_build_object('id', i.id, 'status', i.status, 'headline', i.conclusion->>'headline')
                                    FROM investigations i WHERE i.alert_id = a.id ORDER BY i.id DESC LIMIT 1) AS investigation
                            FROM alerts a LEFT JOIN watches w ON w.id = a.watch_id LEFT JOIN news_items n ON n.id = a.news_id
                            LEFT JOIN findings f ON f.id = a.finding_id LEFT JOIN laya_decisions d ON d.id = a.decision_id
                            WHERE a.profile_id = %s {"AND a.read_at IS NULL" if unread else ""}
                            ORDER BY coalesce(a.peak_ts, a.ts_start, a.created_at) DESC, a.id DESC LIMIT %s""", (str(profile_id), limit))
            items = cur.fetchall()
            cur.execute("SELECT count(*) AS n FROM alerts WHERE profile_id = %s AND read_at IS NULL", (str(profile_id),))
            n_unread = cur.fetchone()["n"]
            # Other changes grouped into a change alert (same graph, same days): their titles and rarity.
            extra = {i for a in items for i in ((a.get("context") or {}).get("findings") or []) if i != a.get("finding_id")}
            more = {}
            if extra:
                cur.execute("SELECT id, detector, title, every_days, beyond FROM findings WHERE id = ANY(%s)", (list(extra),))
                more = {r["id"]: r for r in cur.fetchall()}
    for a in items:
        ctx = a.get("context") or {}
        a["group"] = [more[i] for i in ctx.get("findings") or [] if i in more]
    return {"items": items, "unread": n_unread}


class ReadIn(BaseModel):
    ids: list[int] | None = None   # None = all


@app.post("/api/profiles/{profile_id}/alerts/read")
def alerts_read(profile_id: UUID, body: ReadIn):
    with db.pool.connection() as conn:
        if body.ids is None:
            n = conn.execute("UPDATE alerts SET read_at = now() WHERE profile_id = %s AND read_at IS NULL", (str(profile_id),)).rowcount
        else:
            n = conn.execute("UPDATE alerts SET read_at = coalesce(read_at, now()) WHERE profile_id = %s AND id = ANY(%s)",
                             (str(profile_id), body.ids)).rowcount
    return {"updated": n}


class RatingIn(BaseModel):
    rating: Literal[1, -1, 0]


@app.post("/api/profiles/{profile_id}/alerts/{alert_id}/rating")
def alert_rating(profile_id: UUID, alert_id: int, body: RatingIn):
    """Thumbs on an alert. On news alerts this moves the profile's ranking (no model is retrained)."""
    with db.pool.connection() as conn:
        n = conn.execute("UPDATE alerts SET rating = %s, read_at = coalesce(read_at, now()) WHERE id = %s AND profile_id = %s",
                         (body.rating or None, alert_id, str(profile_id))).rowcount
    if not n:
        raise HTTPException(404, "alert not found")
    laya.on_rating(alert_id, body.rating)
    return {"ok": True}


# ---------------------------------------------------------------- investigations (specialist agents)

def _alert(profile_id: UUID, alert_id: int) -> dict:
    r = _rows("SELECT * FROM alerts WHERE id = %s AND profile_id = %s", (alert_id, str(profile_id)))
    if not r:
        raise HTTPException(404, "alert not found")
    return r[0]


@app.get("/api/profiles/{profile_id}/alerts/{alert_id}/investigation")
def alert_investigation(profile_id: UUID, alert_id: int):
    """The latest investigation of a change alert: evidence, each agent's interpretation, the lead's conclusion."""
    a = _alert(profile_id, alert_id)
    inv = investigate.latest(alert_id)
    dec = _rows("SELECT id, source, mode, model, important, rules_important, score, reason, agents, latency_ms, error, created_at "
                "FROM laya_decisions WHERE id = %s", (a["decision_id"],)) if a.get("decision_id") else []
    return {"investigation": inv, "decision": dec[0] if dec else None, "llm": llm.describe(),
            "agents": {r["id"]: r["name"] for r in agent_reg.all_agents()}}


@app.post("/api/profiles/{profile_id}/alerts/{alert_id}/investigate")
def alert_investigate(profile_id: UUID, alert_id: int):
    """Run the specialist agents on a change alert now (with Laya's plan, or the rules' plan if Laya did not decide)."""
    a = _alert(profile_id, alert_id)
    if not a.get("finding_id"):
        raise HTTPException(400, "only change alerts can be investigated")
    if llm.get() is None:
        raise HTTPException(503, "no hosted LLM is configured (GEMINI_API_KEY or ANTHROPIC_API_KEY)")
    cur = investigate.latest(alert_id)
    if cur and cur["status"] in ("queued", "running"):
        if cur["status"] == "queued":
            threading.Thread(target=lambda: _safe(investigate.run, cur["id"]), daemon=True).start()
        return {"id": cur["id"], "status": "running"}
    lead = _rows("SELECT * FROM findings WHERE id = %s", (a["finding_id"],))
    if not lead:
        raise HTTPException(404, "the change no longer exists")
    dec = _rows("SELECT * FROM laya_decisions WHERE id = %s", (a["decision_id"],)) if a.get("decision_id") else []
    ids = (a.get("context") or {}).get("findings") or [a["finding_id"]]
    inv_id = investigate.queue(alert_id, dec[0] if dec else None, lead[0], ids, trigger="manual")
    threading.Thread(target=lambda: _safe(investigate.run, inv_id), daemon=True).start()
    return {"id": inv_id, "status": "running"}


@app.get("/api/evidence/products")
def evidence_products():
    return {"items": evidence.catalogue()}


# ---------------------------------------------------------------- agents

class AgentIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    specialty: str = Field(min_length=20, max_length=1200)
    focus: list[str] = Field(default_factory=list, max_length=12)
    enabled: bool = True


@app.get("/api/agents")
def agents_list():
    return {"items": agent_reg.all_agents(), "categories": catalog.CATEGORIES}


@app.post("/api/agents")
def agents_create(body: AgentIn):
    try:
        return agent_reg.save(None, body.name, body.specialty, body.focus, body.enabled)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@app.put("/api/agents/{agent_id}")
def agents_update(agent_id: str, body: AgentIn):
    if agent_reg.get(agent_id) is None:
        raise HTTPException(404, "agent not found")
    try:
        return agent_reg.save(agent_id, body.name, body.specialty, body.focus, body.enabled)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@app.delete("/api/agents/{agent_id}")
def agents_delete(agent_id: str):
    try:
        if not agent_reg.delete(agent_id):
            raise HTTPException(404, "agent not found")
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {"deleted": True}


# ---------------------------------------------------------------- Laya

@app.get("/api/laya")
def laya_status():
    """Laya's server, mode, and how its decisions compare with the rules and with the labels."""
    return {"status": laya.status(), "stats": laya.stats(), "system_prompt": laya.SYSTEM, "agent_p": config.LAYA_AGENT_P,
            "news": {"mode": news_laya.mode(), "enabled": news_laya.enabled(),
                     "roles": {str(r["id"]): r["label"] for r in _rows("SELECT id, label FROM profiles")}, **_rows(
                """SELECT count(*) AS decided, count(*) FILTER (WHERE power) AS power, count(*) FILTER (WHERE inspect) AS inspect,
                          (SELECT count(*) FROM alerts WHERE news_decision_id IS NOT NULL AND created_at > now() - interval '1 day') AS alerts
                   FROM news_decisions WHERE created_at > now() - interval '1 day' AND mode <> 'rerun'""")[0]},
            "heldout_rules": laya_label.heldout("valid"),
            "investigations": _rows("""SELECT status, trigger, count(*) AS n FROM investigations
                                       WHERE created_at > now() - interval '7 days' GROUP BY 1, 2"""),
            "per_day": config.INVESTIGATIONS_PER_DAY, "auto": config.INVESTIGATE_AUTO, "relax": config.LAYA_RELAX}


class ModeIn(BaseModel):
    mode: Literal["rules", "shadow", "live"]


@app.post("/api/laya/mode")
def laya_mode(body: ModeIn):
    return {"mode": laya.set_mode(body.mode)}


class NewsModeIn(BaseModel):
    mode: Literal["off", "shadow", "live"]


@app.post("/api/laya/news-mode")
def laya_news_mode(body: NewsModeIn):
    """Laya on news: off; shadow (classified, checks run, nothing sent); live (Laya's picks go to the inboxes)."""
    return {"mode": news_laya.set_mode(body.mode)}


@app.get("/api/laya/decisions")
def laya_decisions(queue: bool = False, limit: int = Query(50, ge=1, le=200)):
    """Recent decisions with their labels. queue=true: those without a colleague's label, disagreements first."""
    rows = _rows(f"""SELECT d.id, d.profile_id, p.label AS profile_label, d.finding_id, f.title, f.detector, f.every_days, f.beyond,
                            d.source, d.mode, d.model, d.important, d.rules_important, d.score, d.reason, d.agents, d.error,
                            d.latency_ms, d.created_at,
                            coalesce((SELECT jsonb_object_agg(l.labeler, jsonb_build_object('important', l.important,
                                'agents', l.agents, 'reason', l.reason)) FROM laya_labels l WHERE l.decision_id = d.id), '{{}}') AS labels
                     FROM laya_decisions d LEFT JOIN findings f ON f.id = d.finding_id LEFT JOIN profiles p ON p.id = d.profile_id
                     {"WHERE NOT EXISTS (SELECT 1 FROM laya_labels l WHERE l.decision_id = d.id AND l.labeler = 'human')" if queue else ""}
                     ORDER BY {"(d.important <> d.rules_important) DESC, " if queue else ""}d.id DESC LIMIT %s""", (limit,))
    return {"items": rows}


@app.get("/api/laya/decisions/{decision_id}")
def laya_decision(decision_id: int):
    r = _rows("SELECT * FROM laya_decisions WHERE id = %s", (decision_id,))
    if not r:
        raise HTTPException(404, "decision not found")
    r[0]["labels"] = _rows("SELECT * FROM laya_labels WHERE decision_id = %s", (decision_id,))
    return r[0]


class LayaLabelIn(BaseModel):
    important: bool
    agents: list[dict] = Field(default_factory=list, max_length=3)
    reason: str | None = Field(None, max_length=500)


@app.post("/api/laya/decisions/{decision_id}/label")
def laya_label_human(decision_id: int, body: LayaLabelIn):
    """A colleague's label: the gold standard Laya is judged on and trained towards."""
    if not _rows("SELECT 1 FROM laya_decisions WHERE id = %s", (decision_id,)):
        raise HTTPException(404, "decision not found")
    known = {a["id"] for a in agent_reg.all_agents()}
    plan = [{"id": a.get("id"), "evidence": [e for e in a.get("evidence", []) if e in evidence.PRODUCTS][:4],
             "question": str(a.get("question") or "")[:240]} for a in body.agents if a.get("id") in known]
    laya.label(decision_id, "human", body.important, plan if body.important else [], body.reason)
    return {"ok": True}


@app.post("/api/laya/decisions/{decision_id}/retry")
def laya_retry(decision_id: int):
    """Ask Laya again on a stored card (to try a new model or prompt). Does not change the stored decision."""
    r = _rows("SELECT card FROM laya_decisions WHERE id = %s", (decision_id,))
    if not r:
        raise HTTPException(404, "decision not found")
    try:
        got, raw, ms = laya.ask(r[0]["card"])
    except Exception as e:
        raise HTTPException(502, f"Laya: {type(e).__name__}: {str(e)[:200]}") from None
    return {"answer": got, "raw": raw, "latency_ms": ms}


# ---------------------------------------------------------------- pipeline traces

PIPELINE_SHOW = {
    "all": "true",
    "laya": "d.source = 'laya'",
    "important": "d.important",
    "investigated": "EXISTS (SELECT 1 FROM investigations x WHERE x.decision_id = d.id)",
}


def _p_important(raw: str | None) -> float | None:
    """Laya's probability of "send it", when the answer came from serve_laya.py."""
    if not raw or not raw.lstrip().startswith("{"):
        return None
    try:
        p = json.loads(raw).get("p_important")
        return float(p) if p is not None else None
    except (ValueError, AttributeError):
        return None


@app.get("/api/pipeline")
def pipeline(show: Literal["all", "laya", "important", "investigated"] = "all", limit: int = Query(60, ge=1, le=300)):
    """Stories through the pipeline, newest first: the change that triggered, whom it was for, what the rules and Laya
    said, the agents and the latest investigation's headline."""
    rows = _rows(f"""SELECT d.id, d.profile_id, p.label AS profile_label, d.finding_id, cardinality(d.findings) AS n_findings,
                            d.source, d.model, d.mode, d.important, d.rules_important, d.score, d.reason, d.agents,
                            d.latency_ms, d.error, d.created_at, d.raw,
                            f.title, f.detector, f.direction, f.every_days, f.beyond, f.history_days, f.category,
                            f.day_from, f.day_to,
                            (SELECT id FROM alerts a WHERE a.decision_id = d.id ORDER BY a.id DESC LIMIT 1) AS alert_id,
                            i.id AS inv_id, i.status AS inv_status, i.plan AS inv_plan, i.conclusion->>'headline' AS headline,
                            i.finished_at AS inv_finished
                     FROM laya_decisions d
                     LEFT JOIN profiles p ON p.id = d.profile_id
                     LEFT JOIN findings f ON f.id = d.finding_id
                     LEFT JOIN LATERAL (SELECT * FROM investigations x WHERE x.decision_id = d.id ORDER BY x.id DESC LIMIT 1) i ON true
                     WHERE {PIPELINE_SHOW[show]}
                     ORDER BY d.created_at DESC, d.id DESC LIMIT %s""", (limit,))
    for r in rows:
        r["p_important"] = _p_important(r.pop("raw"))
    counts = _rows("SELECT " + ", ".join(f"count(*) FILTER (WHERE {w}) AS {k}" for k, w in PIPELINE_SHOW.items())
                   + " FROM laya_decisions d")[0]
    return {"items": rows, "counts": counts, "laya": {"api": config.LAYA_API, "model": config.LAYA_MODEL, "mode": laya.mode()}}


NEWS_SHOW = {
    "all": "true",
    "power": "d.power",
    "inspect": "d.inspect",
    "investigated": "EXISTS (SELECT 1 FROM investigations x WHERE x.news_decision_id = d.id)",
}


@app.get("/api/pipeline/news")
def pipeline_news(show: Literal["all", "power", "inspect", "investigated"] = "all", limit: int = Query(80, ge=1, le=300)):
    """News through Laya, newest first: the item, Laya's classification, check the data? who to tell, the latest check."""
    rows = _rows(f"""SELECT d.id, d.news_id, d.model, d.mode, d.power, d.p_power, d.topic, d.timing, d.importance, d.region,
                            d.categories, d.inspect, d.p_inspect, d.roles, d.agents, d.error, d.latency_ms, d.created_at,
                            n.title, n.source, n.scope, n.language, n.url, n.published_at,
                            i.id AS inv_id, i.status AS inv_status, i.conclusion->>'headline' AS headline,
                            i.conclusion->>'impact' AS impact,
                            (SELECT count(*) FROM alerts a WHERE a.news_decision_id = d.id) AS alerts
                     FROM news_decisions d JOIN news_items n ON n.id = d.news_id
                     LEFT JOIN LATERAL (SELECT * FROM investigations x WHERE x.news_decision_id = d.id ORDER BY x.id DESC LIMIT 1) i ON true
                     WHERE {NEWS_SHOW[show]}
                     ORDER BY d.created_at DESC, d.id DESC LIMIT %s""", (limit,))
    counts = _rows("SELECT " + ", ".join(f"count(*) FILTER (WHERE {w}) AS {k}" for k, w in NEWS_SHOW.items())
                   + " FROM news_decisions d")[0]
    waiting = _rows("""SELECT count(*) AS n FROM news_items n WHERE n.fetched_at > now() - %s * interval '1 day'
                       AND NOT EXISTS (SELECT 1 FROM news_decisions d WHERE d.news_id = n.id)""", (config.LAYA_NEWS_DAYS,))[0]["n"]
    return {"items": rows, "counts": counts, "waiting": waiting, "mode": news_laya.mode(), "enabled": news_laya.enabled()}


@app.get("/api/pipeline/news/{decision_id}")
def pipeline_news_trace(decision_id: int):
    """One news item end to end: the item, the card Laya read, every answer with its probabilities, the decision, the
    alerts it sent, and each data check with the agents' outputs and the lead's conclusion."""
    r = _rows("SELECT * FROM news_decisions WHERE id = %s", (decision_id,))
    if not r:
        raise HTTPException(404, "decision not found")
    d = r[0]
    return {"decision": d, "item": (_rows("SELECT * FROM news_items WHERE id = %s", (d["news_id"],)) or [None])[0],
            "labels": _rows("SELECT labeler, labels, reason, model, created_at FROM news_laya_labels WHERE news_id = %s",
                            (d["news_id"],)),
            "alerts": _rows("""SELECT a.id, a.profile_id, p.label, a.created_at FROM alerts a LEFT JOIN profiles p ON p.id = a.profile_id
                               WHERE a.news_decision_id = %s ORDER BY a.id""", (decision_id,)),
            "investigations": _rows("SELECT * FROM investigations WHERE news_decision_id = %s ORDER BY id DESC", (decision_id,)),
            "others": _rows("""SELECT id, mode, power, inspect, importance, created_at FROM news_decisions
                               WHERE news_id = %s AND id <> %s ORDER BY id DESC""", (d["news_id"], decision_id)),
            "categories": {c: what for c, (what, _, _) in news_laya.CATEGORIES.items()},
            "timing": news_laya.TIMING, "regions": news_laya.REGIONS, "topics": news_laya.TOPICS,
            "checks": [{"label": t, "ok": ok} for t, ok in news_laya.inspect_checks(d)] if d["power"] else [],
            "notify_rule": news_laya.NOTIFY_RULE, "cut": news_laya.CUT, "mode": news_laya.mode()}


@app.post("/api/pipeline/news/{decision_id}/rerun")
def pipeline_news_rerun(decision_id: int):
    """Ask Laya again on this news item (a fresh card), as a new trace; if it says check the data, start the agents.
    Nothing is sent to an inbox."""
    if config.LAYA_API != "laya" or not config.LAYA_URL:
        raise HTTPException(503, "news through Laya needs LAYA_API=laya and its server")
    try:
        d = news_laya.rerun(decision_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    except Exception as e:
        raise HTTPException(502, f"Laya: {type(e).__name__}: {str(e)[:200]}") from None
    inv_id = news_laya.queue_check(d["id"], d["item"], d, trigger="manual") if d["inspect"] else None
    if inv_id:
        threading.Thread(target=lambda: _safe(investigate.run, inv_id), daemon=True).start()
    return {"id": d["id"], "inspect": d["inspect"], "investigation_id": inv_id}


@app.post("/api/pipeline/news/{decision_id}/investigate")
def pipeline_news_investigate(decision_id: int):
    """Have the agents check the data for this news item, whatever Laya decided."""
    r = _rows("SELECT * FROM news_decisions WHERE id = %s", (decision_id,))
    if not r:
        raise HTTPException(404, "decision not found")
    item = _rows("SELECT * FROM news_items WHERE id = %s", (r[0]["news_id"],))
    if not item:
        raise HTTPException(404, "the news item no longer exists")
    if llm.get() is None:
        raise HTTPException(503, "no hosted LLM is configured (GEMINI_API_KEY or ANTHROPIC_API_KEY)")
    inv_id = news_laya.queue_check(decision_id, item[0], r[0], trigger="manual")
    threading.Thread(target=lambda: _safe(investigate.run, inv_id), daemon=True).start()
    return {"investigation_id": inv_id}


@app.get("/api/pipeline/{decision_id}")
def pipeline_trace(decision_id: int):
    """One story end to end: the changes that triggered it, the card sent to Laya, Laya's raw and parsed answer, the
    rules' answer, the labels, the alert (if one was sent), and every investigation of it with each agent's full output,
    the evidence and the lead's conclusion."""
    r = _rows("SELECT * FROM laya_decisions WHERE id = %s", (decision_id,))
    if not r:
        raise HTTPException(404, "decision not found")
    d = r[0]
    d["p_important"] = _p_important(d.get("raw"))
    story = _rows("""SELECT f.*, s.name AS series_name FROM findings f LEFT JOIN series s ON s.id = f.series_id
                     WHERE f.id = ANY(%s) ORDER BY (f.id = %s) DESC, f.every_days DESC""", (d["findings"], d["finding_id"]))
    prof = _rows("SELECT id, label, description FROM profiles WHERE id = %s", (d["profile_id"],)) if d["profile_id"] else []
    return {"decision": d, "profile": prof[0] if prof else None, "story": story,
            "alert": (_rows("SELECT id, title, why, created_at FROM alerts WHERE decision_id = %s ORDER BY id DESC LIMIT 1",
                            (decision_id,)) or [None])[0],
            "labels": _rows("SELECT labeler, important, score, agents, reason, model, created_at FROM laya_labels WHERE decision_id = %s",
                            (decision_id,)),
            "investigations": _rows("SELECT * FROM investigations WHERE decision_id = %s ORDER BY id DESC", (decision_id,)),
            "others": _rows("""SELECT id, source, model, mode, important, created_at FROM laya_decisions
                               WHERE profile_id IS NOT DISTINCT FROM %s AND finding_id = %s AND id <> %s ORDER BY id DESC""",
                            (d["profile_id"], d["finding_id"], decision_id)),
            "agent_p": config.LAYA_AGENT_P, "llm": llm.describe()}


def _investigate_decision(dec: dict, lead: dict, ids: list[int]) -> int:
    if llm.get() is None:
        raise HTTPException(503, "no hosted LLM is configured (GEMINI_API_KEY or ANTHROPIC_API_KEY)")
    inv_id = investigate.queue(None, dec, lead, ids, trigger="manual")
    threading.Thread(target=lambda: _safe(investigate.run, inv_id), daemon=True).start()
    return inv_id


@app.post("/api/pipeline/{decision_id}/rerun")
def pipeline_rerun(decision_id: int):
    """Ask the current Laya again on this story's card, store it as a new trace, and if Laya sends it, start its agents.
    Nothing reaches a colleague's inbox."""
    if not config.LAYA_URL:
        raise HTTPException(503, "LAYA_URL is not set")
    try:
        dec = laya.rerun(decision_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    except Exception as e:
        raise HTTPException(502, f"Laya: {type(e).__name__}: {str(e)[:200]}") from None
    old = _rows("SELECT findings FROM laya_decisions WHERE id = %s", (decision_id,))[0]
    inv_id = _investigate_decision(dec, dec["lead"], old["findings"]) if dec["important"] and llm.get() is not None else None
    return {"id": dec["id"], "important": dec["important"], "investigation_id": inv_id}


@app.post("/api/pipeline/{decision_id}/investigate")
def pipeline_investigate(decision_id: int):
    """Run the agents on this decision's plan (the rules' plan if it has none), whatever it decided."""
    r = _rows("SELECT * FROM laya_decisions WHERE id = %s", (decision_id,))
    if not r:
        raise HTTPException(404, "decision not found")
    lead = _rows("SELECT * FROM findings WHERE id = %s", (r[0]["finding_id"],))
    if not lead:
        raise HTTPException(404, "the change no longer exists")
    return {"investigation_id": _investigate_decision(r[0], lead[0], r[0]["findings"])}


@app.get("/api/investigations")
def investigations_done(since: str | None = None, limit: int = Query(200, ge=1, le=1000)):
    """Finished investigations, newest first, one per subject (the latest of each change or news item): the lead's
    conclusion, whether every number passed the check, and what it was about. Read by market-radar
    (collector/collector/gridintel.py, adapter grid_intel_agents), which cites them as Grid Intel's agents."""
    since_t = _time(since, datetime.now(UTC) - timedelta(days=30))
    rows = _rows("""SELECT DISTINCT ON (coalesce('f' || i.finding_id, 'n' || i.news_id))
                           i.id, i.finding_id, i.news_id, i.decision_id, i.news_decision_id, i.trigger, i.target,
                           i.plan, i.conclusion, coalesce((i.checks->>'ok')::boolean, false) AS checks_ok,
                           i.checks->'unverified_numbers' AS unverified, i.provider, i.model, i.finished_at,
                           CASE WHEN i.news_id IS NOT NULL THEN 'news' ELSE 'change' END AS kind,
                           f.title AS finding_title, f.detail AS finding_detail, f.detector, f.series_id, f.other_series,
                           f.category, f.direction, f.day_from, f.day_to, f.peak_day, f.every_days, f.beyond,
                           s.name AS series_name, s.unit AS series_unit,
                           n.title AS news_title, n.source AS news_source, n.url AS news_url, n.published_at AS news_published
                    FROM investigations i
                    LEFT JOIN findings f ON f.id = i.finding_id
                    LEFT JOIN series s ON s.id = f.series_id
                    LEFT JOIN news_items n ON n.id = i.news_id
                    WHERE i.status = 'done' AND i.conclusion IS NOT NULL AND i.finished_at >= %s
                      AND (i.finding_id IS NOT NULL OR i.news_id IS NOT NULL)
                    ORDER BY coalesce('f' || i.finding_id, 'n' || i.news_id), i.finished_at DESC, i.id DESC""", (since_t,))
    rows.sort(key=lambda r: r["finished_at"], reverse=True)
    names = {a["id"]: a["name"] for a in agent_reg.all_agents()}
    for r in rows:
        r["agents"] = [{"id": p.get("id"), "name": names.get(p.get("id"), p.get("id"))} for p in r.pop("plan") or []]
    return {"since": since_t, "items": rows[:limit]}


@app.get("/api/profiles/{profile_id}/news")
def profile_news(profile_id: UUID, days: int = Query(14, ge=1, le=90), limit: int = Query(50, ge=1, le=200)):
    """News of the last days ranked for this profile, with the reasons for each item."""
    p = profiles.get(str(profile_id))
    if p is None:
        raise HTTPException(404, "profile not found")
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(notify.NEWS_SQL.format(where="n.published_at > now() - make_interval(days => %s)")
                        .replace("n.id, n.source,", "n.id, n.source, n.language, n.scope,"), (days,))
            rows = cur.fetchall()
    ranked = profiles.group_same_story(sorted(profiles.score_news(p, rows), key=lambda r: -r["score"]))
    return {"items": ranked[:limit], "personalised": embed.available(), "days": days}


@app.get("/api/series/{series_id}/links")
def series_links(series_id: str, min_r: float = Query(0.3, ge=0, le=1)):
    """Graphs that move together with this one (correlation of hourly changes, daily pattern removed)."""
    return {"series": series_id, "links": links.for_series(series_id, min_r=min_r, limit=12),
            "method": "Pearson correlation of hourly changes over 90 days after removing each graph's average daily "
                      "pattern; lags up to 3 h. Co-movement, not cause."}


# ---------------------------------------------------------------- change detectors

@app.get("/api/outages")
def outages(zone: str | None = None, state: Literal["now", "upcoming", "recent", "all"] = "now", fuel: str | None = None,
            kind: Literal["planned", "forced"] | None = None, q: str | None = None, min_mw: float = Query(100, ge=0),
            limit: int = Query(200, ge=1, le=500)):
    """Power plant outages (ENTSO-E A80) by state, with the capacity unavailable now per zone."""
    enabled = bool(config.ENTSOE_TOKEN)
    if zone and zone not in config.OUTAGE_ZONES:
        raise HTTPException(400, f"zone must be one of {config.OUTAGE_ZONES}")
    items = [plants.as_dict(o) for o in plants.search(zone, fuel, kind, state, q, min_mw, limit=limit)] if enabled else []
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT zone, count(DISTINCT unit_id) FILTER (WHERE ts_start <= now() AND ts_end > now()) AS now,
                                  count(DISTINCT unit_id) FILTER (WHERE ts_start > now() AND ts_start < now() + interval '30 days') AS upcoming,
                                  count(DISTINCT unit_id) FILTER (WHERE ts_end <= now() AND ts_end > now() - interval '14 days') AS recent,
                                  array_agg(DISTINCT fuel) AS fuels, max(fetched_at) AS fetched
                           FROM outages WHERE status = 'active' AND unavailable_mw >= %s GROUP BY zone""", (min_mw,))
            per_zone = {r["zone"]: r for r in cur.fetchall()}
            cur.execute("""SELECT started_at, finished_at, status, n_rows, message FROM collector_runs WHERE job = 'outages.entsoe'
                           ORDER BY started_at DESC LIMIT 1""")
            last = cur.fetchone()
            cur.execute("SELECT key, oldest, target, done, info FROM sync_state WHERE key LIKE 'backfill:entsoe:outages:%'")
            backfill = cur.fetchall()
    return {"enabled": enabled, "zones": config.OUTAGE_ZONES, "summary": plants.summary() if enabled else {"zones": []},
            "counts": {z: {k: per_zone[z][k] for k in ("now", "upcoming", "recent")} for z in per_zone},
            "fuels": sorted({f for r in per_zone.values() for f in (r["fuels"] or [])}),
            "items": items, "last_run": last, "backfill": backfill, "long_days": config.OUTAGE_LONG_DAYS,
            # A zone's figures for today are complete once its backfill has passed the reports overlapping today.
            "complete": {z: any(b["key"].endswith(":" + z) and (b["done"] or (b["oldest"] and b["oldest"] < datetime.now(timezone.utc)))
                                for b in backfill) for z in config.OUTAGE_ZONES}}


@app.get("/api/findings")
def findings(days: int = Query(14, ge=1, le=90), detector: str | None = None, min_every: float = Query(7, ge=0),
             q: str | None = None, limit: int = Query(200, ge=1, le=1000)):
    """Changes found by the detectors (for everyone), rarest first, with counts per detector and the last run."""
    conds, params = ["day_to >= (now() AT TIME ZONE 'Europe/Brussels')::date - %s", "every_days >= %s"], [days, min_every]
    if detector:
        conds.append("detector = %s")
        params.append(detector)
    if q:
        conds.append("(title ILIKE %s OR signal ILIKE %s)")
        params += [f"%{q}%", f"%{q}%"]
    where = " AND ".join(conds)
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(f"SELECT * FROM findings WHERE {where} ORDER BY day_to DESC, every_days DESC LIMIT %s", (*params, limit))
            items = cur.fetchall()
            cur.execute(f"""SELECT detector, count(*) AS n, count(*) FILTER (WHERE every_days >= 30) AS n30,
                                   count(*) FILTER (WHERE every_days >= 90) AS n90
                            FROM findings WHERE day_to >= (now() AT TIME ZONE 'Europe/Brussels')::date - %s GROUP BY 1""", (days,))
            counts = {r["detector"]: r for r in cur.fetchall()}
            cur.execute("""SELECT started_at, finished_at, status, n_rows, message FROM collector_runs WHERE job = 'detectors'
                           ORDER BY started_at DESC LIMIT 1""")
            last = cur.fetchone()
            cur.execute("SELECT count(*) AS n, min(day_from) AS since FROM findings")
            total = cur.fetchone()
    return {"items": items, "counts": counts, "last_run": last, "total": total,
            "detectors": {k: {"label": v[0], "text": v[1]} for k, v in detectors.DETECTORS.items()},
            "sensitivity": notify.CHANGE_CUT,
            "settings": {"history_days": detectors.HISTORY_DAYS, "recent_days": detectors.RECENT, "reference_days": detectors.REF,
                         "trend_days": detectors.TREND, "keep_every": detectors.KEEP}}


class PreviewIn(BaseModel):
    series: list[str] = Field(default_factory=list, max_length=100)
    maybe: list[str] = Field(default_factory=list, max_length=100)
    muted: list[str] = Field(default_factory=list, max_length=10)


@app.post("/api/findings/preview")
def findings_preview(body: PreviewIn):
    """How many change alerts this setup would have received in the last 30 days, at each sensitivity."""
    return notify.preview(body.series, body.maybe, body.muted)


_scan_lock = threading.Lock()
_calib: dict = {"at": 0.0, "value": None, "lock": threading.Lock()}


@app.get("/api/findings/calibration")
def findings_calibration():
    """How often each detector fired over the last 180 days against what its rarity promises (cached for 6 hours)."""
    with _calib["lock"]:
        if _calib["value"] is None or time.time() - _calib["at"] > 6 * 3600:
            _calib["value"] = detectors.calibration(180)
            _calib["at"] = time.time()
        return _calib["value"]



@app.post("/api/findings/scan")
def findings_scan():
    """Run the detectors now (they also run every 15 minutes in the collector), then route to every profile."""
    if not _scan_lock.acquire(blocking=False):
        return {"started": False, "reason": "a scan is already running"}

    def go():
        try:
            run_id = db.run_started("detectors")
            n, errors = detectors.run()
            db.run_finished(run_id, "error" if errors else "ok", n, "; ".join(errors) or "run from the admin page")
            notify.run()
        except Exception:
            log.exception("manual detector scan failed")
        finally:
            _scan_lock.release()
    threading.Thread(target=go, daemon=True).start()
    return {"started": True}
