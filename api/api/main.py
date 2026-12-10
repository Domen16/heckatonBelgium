"""market-radar REST API (FastAPI). Interactive docs: http://localhost:8000/docs

One process, long-running, for the frontend team. It reuses the SAME code as the command line
(collector.onboard, collector.watch, agent.answer, agent.brief), so both behave identically.

Security model
- Demo login: POST /login {"username": "ana"} -> signed token (HMAC, API_TOKEN_SECRET, 12 h).
  Production: replace `current_user` with Microsoft Entra ID token validation; nothing else changes.
- Permissions: ONE check, the database function user_can(user, permission).
- Registry rules (roles, four-eyes, approved-part reset) live in database triggers: every write
  sets app.actor to the logged-in user, so the API cannot bypass them.
- The API logs in to Postgres as market_api: approved views only, no DELETE anywhere.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import io
import json
import os
import re
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from argparse import Namespace
from typing import Literal

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

DB = os.environ["DATABASE_URL"]
SECRET = os.environ["API_TOKEN_SECRET"].encode()
TOKEN_HOURS = 12
SEVERITIES = ("info", "notable", "major")
WATCH_FIELDS = ("topics", "publishers", "products", "regions", "rules", "topic_keys")

app = FastAPI(
    title="market-radar API",
    version="0.1.0",
    description="Approved-source market intelligence for Elia: registry with four-eyes approvals, "
                "change detector, personal watches + feed, verified digests and a Q&A agent. "
                "Log in with POST /login (demo users: ana, bram, chloe, admin, domen), then click "
                "'Authorize' and paste the token.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[f"http://{h}:{p}" for h in ("localhost", "127.0.0.1") for p in (3000, 5173, 8080)],
    allow_methods=["*"], allow_headers=["*"],
)


# ------------------------------------------------------------------ plumbing
def db():
    """One connection per request, autocommit; each write that needs an actor uses a transaction."""
    with psycopg.connect(DB, autocommit=True, row_factory=dict_row) as conn:
        yield conn


@app.exception_handler(psycopg.Error)
async def db_error(request: Request, e: psycopg.Error):
    # RAISE EXCEPTION in our triggers (role checks, four-eyes, append-only) -> 403 with its message
    msg = (e.diag.message_primary if e.diag else None) or str(e)
    return JSONResponse(status_code=403 if e.sqlstate == "P0001" else 400, content={"detail": msg})


def _sign(payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def _verify(token: str) -> dict | None:
    try:
        body, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(sig, hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()):
            return None
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return payload if payload.get("exp", 0) > time.time() else None
    except Exception:
        return None


def current_user(authorization: str = Header(default="", description="Bearer <token from POST /login>"),
                 conn=Depends(db)) -> dict:
    """THE place that says who is calling. Swap this for Entra ID validation in production."""
    payload = _verify(authorization.removeprefix("Bearer ").strip()) if authorization else None
    if not payload:
        raise HTTPException(401, "Not logged in: POST /login, then send 'Authorization: Bearer <token>'")
    user = conn.execute("""SELECT username, display_name, role, job_title, products, regions, is_demo
                           FROM app_users WHERE username = %s AND active""", (payload["u"],)).fetchone()
    if not user:
        raise HTTPException(401, "User no longer active")
    return user


def require(permission: str):
    """Dependency: the logged-in user must hold `permission` (checked by user_can in the database)."""
    def check(user=Depends(current_user), conn=Depends(db)) -> dict:
        if not conn.execute("SELECT user_can(%s, %s) AS ok", (user["username"], permission)).fetchone()["ok"]:
            raise HTTPException(403, f"{user['username']} (role {user['role']}) lacks the '{permission}' permission")
        return user
    return check


def _actor(conn, user: str, reason: str | None):
    conn.execute("SELECT set_config('app.actor', %s, true), set_config('app.reason', %s, true)", (user, reason or ""))


# ------------------------------------------------------------------ auth
class LoginIn(BaseModel):
    username: str = Field(examples=["ana"])


@app.post("/login", tags=["auth"], summary="Demo login: a username in, a token out (no password in the demo)")
def login(body: LoginIn, conn=Depends(db)):
    user = conn.execute("SELECT username, display_name, role FROM app_users WHERE username = %s AND active",
                        (body.username.lower(),)).fetchone()
    if not user:
        raise HTTPException(401, "Unknown or inactive user")
    exp = int(time.time()) + TOKEN_HOURS * 3600
    return {"token": _sign({"u": user["username"], "exp": exp}), "token_type": "bearer",
            "expires_at": exp, "user": user}


@app.get("/me", tags=["auth"], summary="Who am I, and what may I do")
def me(user=Depends(current_user), conn=Depends(db)):
    perms = [r["permission"] for r in conn.execute(
        "SELECT permission FROM role_permissions WHERE role = %s ORDER BY permission", (user["role"],))]
    return {**user, "permissions": perms}


@app.get("/users", tags=["auth"], summary="Demo users (for a login picker)")
def users(conn=Depends(db)):
    return conn.execute("""SELECT username, display_name, role, job_title FROM app_users
                           WHERE active ORDER BY list_order NULLS LAST, username""").fetchall()


# ------------------------------------------------------------------ registry
class SourceIn(BaseModel):
    name: str
    publisher: str
    type: Literal["rss", "api_json", "page_listing", "sitemap", "custom"]
    start_url: str
    allowed_domains: list[str]
    schedule: Literal["hourly", "daily", "weekly", "manual"] = "manual"
    config: dict = {}
    legal_notes: str | None = None
    reason: str | None = None


class ReasonIn(BaseModel):
    reason: str = Field(examples=["official RSS feed, named in the brief"])


class OnboardIn(BaseModel):
    url: str = Field(examples=["https://energy.ec.europa.eu/node/2/rss_en"])
    publisher: str = Field(examples=["European Commission"])
    name: str | None = None
    dry_run: bool = True
    robots_exempt_reason: str | None = None


@app.get("/sources", tags=["registry"], summary="All registry sources and their status")
def sources(user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""SELECT id, name, publisher, type, status, start_url, allowed_domains, schedule, owner,
                                  updated_at, collect_group FROM source_registry ORDER BY id""").fetchall()


@app.get("/sources/health", tags=["sources agent"],
         summary="Sources, refresh and self-check overview: every source with its latest health check")
def sources_health(user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute("""SELECT registry_id, name, publisher, type, registry_status, schedule, start_url, owner,
                                  checked_at, status, reasons, last_run_at, last_run_status, last_ok_at,
                                  failures_in_row, runs_7d, new_items_7d, items_total, newest_item_at, probe, robots,
                                  terms_changed
                           FROM source_health ORDER BY registry_id""").fetchall()
    counts: dict = {}
    for r in rows:
        k = r["status"] or ("not checked" if r["registry_status"] == "approved" else r["registry_status"])
        counts[k] = counts.get(k, 0) + 1
    last = conn.execute("SELECT max(at) AS at FROM source_checks").fetchone()["at"]
    return {"checked_at": last, "counts": counts, "sources": rows}


@app.get("/sources/{sid}/health", tags=["sources agent"],
         summary="One source's health history (newest first): status, reasons, freshness, live probe, robots/terms")
def source_health_history(sid: int, limit: int = 30, user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""SELECT id, at, status, reasons, last_run_at, last_run_status, last_ok_at, failures_in_row,
                                  runs_7d, new_items_7d, items_total, newest_item_at, probe, robots, terms_links,
                                  terms_changed
                           FROM source_checks WHERE registry_id = %s ORDER BY id DESC LIMIT %s""",
                        (sid, min(limit, 200))).fetchall()


@app.get("/costs/daily", tags=["sources agent"],
         summary="Daily run cost and volume: model spend per day and job, collector runs and new items")
def costs_daily(days: int = 14, user=Depends(require("read")), conn=Depends(db)):
    job = r"""CASE
        WHEN question ~ '^verify '                 THEN 'verifier'
        WHEN question ~ '^digest watch '           THEN 'digests'
        WHEN question ~ '^graph extract chunk '    THEN 'graph'
        WHEN question ~ '^resolver suggestions '   THEN 'resolver'
        WHEN question ~ '^(positions |meeting brief )' THEN 'companies'
        WHEN question ~ '^company types '          THEN 'companies'
        ELSE 'questions (ask, chat, evals)' END"""
    n = max(1, min(days, 90))
    llm_rows = conn.execute(f"""
        SELECT at::date AS day, {job} AS job, count(*) AS calls, count(DISTINCT run_id) AS runs,
               round(sum(cost_usd), 6) AS cost_usd
        FROM llm_usage WHERE at >= current_date - %s GROUP BY 1, 2 ORDER BY 1 DESC, 5 DESC""", (n - 1,)).fetchall()
    col = conn.execute("""
        SELECT started_at::date AS day, count(*) FILTER (WHERE status = 'ok') AS ok,
               count(*) FILTER (WHERE status = 'error') AS errors, count(*) FILTER (WHERE status = 'refused') AS refused,
               coalesce(sum(items_new), 0) AS new_items
        FROM collector_runs WHERE started_at >= current_date - %s GROUP BY 1""", (n - 1,)).fetchall()
    out: dict = {}
    for r in llm_rows:
        d = out.setdefault(r["day"], {"day": r["day"], "cost_usd": 0.0, "by_job": [], "collector": None})
        d["cost_usd"] = round(d["cost_usd"] + float(r["cost_usd"]), 6)
        d["by_job"].append({k: r[k] for k in ("job", "calls", "runs", "cost_usd")})
    for r in col:
        d = out.setdefault(r["day"], {"day": r["day"], "cost_usd": 0.0, "by_job": [], "collector": None})
        d["collector"] = {k: r[k] for k in ("ok", "errors", "refused", "new_items")}
    budget = float(os.environ.get("LLM_DAILY_BUDGET_USD", "0.50"))
    return {"daily_budget_usd": budget, "days": sorted(out.values(), key=lambda d: d["day"], reverse=True),
            "note": "Collection, change detection, resolver rules and the Sources agent cost $0 (no model)."}


@app.get("/sources/{sid}", tags=["registry"], summary="One source: settings, onboarding report, approval history, runs")
def source(sid: int, user=Depends(require("read")), conn=Depends(db)):
    row = conn.execute("SELECT * FROM source_registry WHERE id = %s", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, "No such source")
    row["history"] = conn.execute("""SELECT at, old_status, new_status, actor, reason FROM source_approval_log
                                     WHERE source_id = %s ORDER BY id""", (sid,)).fetchall()
    row["runs"] = conn.execute("""SELECT started_at, finished_at, status, items_new, items_unchanged, error
                                  FROM collector_runs WHERE source_id = %s ORDER BY id DESC LIMIT 20""", (sid,)).fetchall()
    return row


@app.post("/sources", tags=["registry"], status_code=201, summary="Propose a new source (starts as 'proposed')")
def propose(body: SourceIn, user=Depends(current_user), conn=Depends(db)):
    with conn.transaction():
        _actor(conn, user["username"], body.reason)
        sid = conn.execute("""INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, schedule,
                                                           config, legal_notes, owner)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                           (body.name, body.publisher, body.type, body.start_url, body.allowed_domains, body.schedule,
                            Jsonb(body.config), body.legal_notes, user["username"])).fetchone()["id"]
    return {"id": sid, "status": "proposed"}


STATUS = {"approve": "approved", "reject": "rejected", "disable": "disabled", "reopen": "proposed"}


@app.post("/sources/{sid}/{action}", tags=["registry"],
          summary="approve | reject | disable | reopen. Roles and four-eyes are enforced by the database")
def set_status(sid: int, action: Literal["approve", "reject", "disable", "reopen"], body: ReasonIn,
               user=Depends(current_user), conn=Depends(db)):
    if action == "approve":                       # validate.py: the same rule as the collector and `registry approve`
        from collector import validate
        src = conn.execute("SELECT * FROM source_registry WHERE id = %s", (sid,)).fetchone()
        conn.rollback()
        bad = validate.problems(dict(src)) if src else []
        if bad:
            raise HTTPException(422, {"message": "This source's config is incomplete, so it cannot be approved.",
                                      "problems": bad})
    with conn.transaction():
        _actor(conn, user["username"], body.reason)
        row = conn.execute("UPDATE source_registry SET status = %s WHERE id = %s RETURNING id, name, status",
                           (STATUS[action], sid)).fetchone()
    if not row:
        raise HTTPException(404, "No such source")
    return {**row, "by": user["username"]}


@app.post("/onboard", tags=["registry"],
          summary="Onboarding agent: check a URL, draft a config, preview. dry_run=false writes a PROPOSED source")
def onboard(body: OnboardIn, user=Depends(require("onboard"))):
    from collector import onboard as ob
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = ob.run(Namespace(url=body.url, source=None, publisher=body.publisher, name=body.name,
                                by=user["username"], robots_exempt_reason=body.robots_exempt_reason,
                                dry_run=body.dry_run))
    return {"ok": code == 0, "dry_run": body.dry_run, "log": out.getvalue().splitlines()}


# ------------------------------------------------------------------ changes
@app.get("/changes", tags=["changes"], summary="What the change detector found (approved sources only)")
def changes(severity: Literal["info", "notable", "major"] | None = None, rule: str | None = None,
            since: str | None = None, limit: int = 50, user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""
        SELECT id, rule, severity, subject, predicate, happened_from, happened_to, detected_at, old_value, new_value, supersedes, correction_reason,
               unit, summary, title, claim_ids, source_ids, products, regions, publisher
        FROM approved_changes
        WHERE (%(sev)s::text IS NULL OR array_position(ARRAY['info','notable','major'], severity)
                                        >= array_position(ARRAY['info','notable','major'], %(sev)s::text))
          AND (%(rule)s::text IS NULL OR rule = %(rule)s) AND (%(since)s::timestamptz IS NULL OR happened_from >= %(since)s)
        ORDER BY happened_from DESC LIMIT %(lim)s""",
        {"sev": severity, "rule": rule, "since": since, "lim": min(limit, 500)}).fetchall()


@app.get("/changes/{cid}", tags=["changes"],
         summary="One change: its sources, the graph bubbles it is about (entity ids; tracked ones are companies), "
                 "and its correction chain")
def change_detail(cid: int, user=Depends(require("read")), conn=Depends(db)):
    asked = cid
    latest = conn.execute("""WITH RECURSIVE chain AS (SELECT id, 0 AS n FROM changes WHERE id = %s
                               UNION ALL SELECT c.id, chain.n + 1 FROM changes c JOIN chain ON c.supersedes = chain.id
                               WHERE chain.n < 20)
                             SELECT id FROM chain ORDER BY n DESC LIMIT 1""", (cid,)).fetchone()
    cid = latest["id"] if latest else cid      # an old link opens the current version
    c = conn.execute("""
        SELECT id, rule, severity, subject, predicate, happened_from, happened_to, detected_at, old_value, new_value,
               unit, summary, title, claim_ids, source_ids, products, regions, publisher, supersedes, correction_reason
        FROM approved_changes WHERE id = %s""", (cid,)).fetchone()
    if not c:
        raise HTTPException(404, "No such change (or it was corrected: see its newer version)")
    c["sources"] = conn.execute("""SELECT id, publisher, url, title, published_at, fetched_at FROM approved_sources
                                   WHERE id = ANY(%s) ORDER BY id""", (c["source_ids"],)).fetchall()
    from collector import watch as w
    conn.row_factory = psycopg.rows.tuple_row
    try:
        tmp = [{"id": c["id"], "rule": c["rule"], "source_ids": c["source_ids"]}]
        w._change_entities(conn, tmp)
        ids = sorted(tmp[0]["_entities"] - {None})
    finally:
        conn.row_factory = dict_row
    tracked = {r["id"] for r in conn.execute("SELECT id FROM companies WHERE id = ANY(%s)", (ids,))}
    c["entities"] = [{**e, "is_company": e["id"] in tracked} for e in conn.execute(
        "SELECT id, kind, name FROM entities WHERE id = ANY(%s) ORDER BY name", (ids,)).fetchall()]
    c["asked_id"] = asked             # differs from id when an older (corrected) version was asked for
    return c


@app.get("/change-rules", tags=["changes"], summary="The detector's rules and thresholds")
def change_rules(user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("SELECT name, enabled, params, description FROM change_rules ORDER BY name").fetchall()


# ------------------------------------------------------------------ watches
class WatchIn(BaseModel):
    name: str = Field(examples=["My aFRR watch"])
    template: str | None = Field(default=None, examples=["afrr-po"])
    topics: list[str] | None = None
    publishers: list[str] | None = None
    products: list[str] | None = None
    regions: list[str] | None = None
    rules: list[str] | None = None
    topic_keys: list[str] | None = Field(default=None, description="Topics agent keys (GET /topics), e.g. ['afrr']")
    overrides: dict | None = Field(default=None, examples=[{"price_above": 400}])
    min_severity: Literal["info", "notable", "major"] | None = None
    channel: Literal["feed", "log", "email", "teams", "whatsapp"] = "feed"
    timing: Literal["instant", "daily", "weekly"] = "instant"


class WatchPatch(BaseModel):
    name: str | None = None
    topics: list[str] | None = None
    publishers: list[str] | None = None
    products: list[str] | None = None
    regions: list[str] | None = None
    rules: list[str] | None = None
    topic_keys: list[str] | None = None
    overrides: dict | None = None
    min_severity: Literal["info", "notable", "major"] | None = None
    channel: Literal["feed", "log", "email", "teams", "whatsapp"] | None = None
    timing: Literal["instant", "daily", "weekly"] | None = None
    active: bool | None = None


def _validate_topic_keys(conn, keys: list[str] | None):
    known = {r["key"] for r in conn.execute("SELECT key FROM topics")}
    bad = [k for k in keys or [] if k not in known]
    if bad:
        raise HTTPException(422, f"Unknown topic key(s) {', '.join(bad)} (see GET /topics)")


def _validate_watch(conn, publishers: list[str], rules: list[str]):
    approved = {r["publisher"] for r in conn.execute(
        "SELECT DISTINCT publisher FROM source_registry WHERE status = 'approved'")}
    bad = [p for p in publishers if p not in approved]
    if bad:
        raise HTTPException(422, f"{', '.join(bad)} is not an approved source (approved: {', '.join(sorted(approved))}). "
                                 "Propose it via POST /onboard or POST /sources.")
    known = {r["name"] for r in conn.execute("SELECT name FROM change_rules")}
    if [r for r in rules if r not in known]:
        raise HTTPException(422, f"Unknown rule(s). Known: {', '.join(sorted(known))}")


def _deliver(conn) -> int:
    from collector import watch as w
    conn.row_factory = psycopg.rows.tuple_row          # collector code uses plain tuples
    try:
        return w.deliver(conn)
    finally:
        conn.row_factory = dict_row


def _own_watch(conn, wid: int, user: dict) -> dict:
    row = conn.execute("SELECT * FROM watches WHERE id = %s", (wid,)).fetchone()
    if not row:
        raise HTTPException(404, "No such watch")
    if row["owner"] != user["username"] and user["role"] != "admin":
        raise HTTPException(403, f"Watch {wid} belongs to {row['owner']}")
    return row


@app.get("/watch-templates", tags=["watches"], summary="Ready-made watches to start from")
def watch_templates(user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("SELECT * FROM watch_templates ORDER BY key").fetchall()


@app.get("/watches", tags=["watches"], summary="My watches (admins: ?all=true for everyone's)")
def watches(all: bool = False, user=Depends(require("read")), conn=Depends(db)):
    every = all and user["role"] == "admin"
    return conn.execute(f"""SELECT w.*, (SELECT count(*) FROM notifications n WHERE n.watch_id = w.id) AS notifications
                            FROM watches w {'' if every else 'WHERE owner = %s'} ORDER BY id""",
                        () if every else (user["username"],)).fetchall()


@app.post("/watches", tags=["watches"], status_code=201,
          summary="Create a watch (optionally from a template); existing matching changes are delivered at once")
def create_watch(body: WatchIn, user=Depends(require("read")), conn=Depends(db)):
    t = {}
    if body.template:
        t = conn.execute("SELECT * FROM watch_templates WHERE key = %s", (body.template,)).fetchone()
        if not t:
            raise HTTPException(422, f"No template '{body.template}'")
    w = {f: getattr(body, f) if getattr(body, f) is not None else t.get(f, []) for f in WATCH_FIELDS}
    overrides = {**t.get("overrides", {}), **(body.overrides or {})}
    _validate_watch(conn, w["publishers"], w["rules"])
    _validate_topic_keys(conn, w["topic_keys"])
    wid = conn.execute(f"""INSERT INTO watches (owner, name, template, {', '.join(WATCH_FIELDS)}, overrides,
                                                min_severity, channel, timing)
                           VALUES (%s,%s,%s,{', '.join(['%s'] * len(WATCH_FIELDS))},%s,%s,%s,%s) RETURNING id""",
                       (user["username"], body.name, body.template, *[w[f] for f in WATCH_FIELDS], Jsonb(overrides),
                        body.min_severity or t.get("min_severity", "notable"), body.channel, body.timing)).fetchone()["id"]
    delivered = _deliver(conn)
    return {"id": wid, "delivered": delivered}


@app.patch("/watches/{wid}", tags=["watches"], summary="Change a watch (owner or admin)")
def update_watch(wid: int, body: WatchPatch, user=Depends(require("read")), conn=Depends(db)):
    row = _own_watch(conn, wid, user)
    changes = body.model_dump(exclude_none=True)
    _validate_watch(conn, changes.get("publishers", row["publishers"]), changes.get("rules", row["rules"]))
    _validate_topic_keys(conn, changes.get("topic_keys"))
    if changes:
        sets = ", ".join(f"{k} = %s" for k in changes)
        vals = [Jsonb(v) if k == "overrides" else v for k, v in changes.items()]
        conn.execute(f"UPDATE watches SET {sets}, updated_at = now() WHERE id = %s", (*vals, wid))
    return {"id": wid, "updated": sorted(changes), "delivered": _deliver(conn)}


@app.post("/watches/{wid}/disable", tags=["watches"], summary="Turn a watch off (nothing is deleted)")
def disable_watch(wid: int, user=Depends(require("read")), conn=Depends(db)):
    _own_watch(conn, wid, user)
    conn.execute("UPDATE watches SET active = false, updated_at = now() WHERE id = %s", (wid,))
    return {"id": wid, "active": False}


# ------------------------------------------------------------------ feed
@app.get("/feed", tags=["feed"], summary="My notifications, most severe first, each with its citations")
def feed(unread: bool = False, limit: int = 50, user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute(f"""
        SELECT n.id, n.created_at, n.read_at, n.watch_id, w.name AS watch_name,
               c.id AS change_id, c.rule, c.severity, c.summary, c.happened_from, c.happened_to,
               c.old_value, c.new_value, c.unit, c.claim_ids, c.source_ids, c.publisher, c.title, c.supersedes, c.correction_reason
        FROM notifications n JOIN watches w ON w.id = n.watch_id JOIN approved_changes c ON c.id = n.change_id
        WHERE n.owner = %s {'AND n.read_at IS NULL' if unread else ''}
          -- Grid Intel series are refined on purpose; their old "revision" alerts (before the detector
          -- stopped raising them, 2026-12-10) stay stored and on the wiki, but are not listed here
          AND NOT (c.rule = 'revision' AND c.predicate ~ '^(gi_|gridintel_)')
        ORDER BY array_position(ARRAY['major','notable','info'], c.severity), c.happened_from DESC
        LIMIT %s""", (user["username"], min(limit, 500))).fetchall()
    ids = sorted({s for r in rows for s in r["source_ids"]})
    srcs = {r["id"]: r for r in conn.execute(
        """SELECT id, publisher, url, title, published_at, fetched_at FROM approved_sources WHERE id = ANY(%s)""", (ids,))}
    for r in rows:
        r["sources"] = [srcs[s] for s in r["source_ids"] if s in srcs]
    return rows


@app.post("/feed/{nid}/read", tags=["feed"], summary="Mark one notification read")
def read_one(nid: int, user=Depends(require("read")), conn=Depends(db)):
    row = conn.execute("""UPDATE notifications SET read_at = coalesce(read_at, now())
                          WHERE id = %s AND owner = %s RETURNING id, read_at""", (nid, user["username"])).fetchone()
    if not row:
        raise HTTPException(404, "No such notification in your feed")
    return row


@app.post("/feed/read-all", tags=["feed"], summary="Mark my whole feed read")
def read_all(user=Depends(require("read")), conn=Depends(db)):
    n = conn.execute("UPDATE notifications SET read_at = now() WHERE owner = %s AND read_at IS NULL",
                     (user["username"],)).rowcount
    return {"marked_read": n}


# ------------------------------------------------------------------ digests + Q&A (LLM, cost-guarded)
class DigestIn(BaseModel):
    watch_id: int | None = None
    period: Literal["daily", "weekly", "all"] | None = None


class AskIn(BaseModel):
    question: str = Field(examples=["What was the highest imbalance price on 3 December, and when?"])
    conversation_id: int | None = Field(default=None, description="Add to this saved conversation (follow-ups "
                                                                   "use its earlier turns); empty: start a new one")
    save: bool = Field(default=True, description="Keep the question and answer in a conversation")


@app.get("/digests", tags=["digests"], summary="My digests (newest first)")
def digests(user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""SELECT id, watch_id, period_from, period_to, created_at, cardinality(change_ids) AS items,
                                  jsonb_array_length(dropped) AS removed, cost_usd
                           FROM digests WHERE owner = %s ORDER BY id DESC""", (user["username"],)).fetchall()


@app.get("/digests/{did}", tags=["digests"], summary="One digest: Markdown page + what the checker removed")
def digest(did: int, user=Depends(require("read")), conn=Depends(db)):
    row = conn.execute("SELECT * FROM digests WHERE id = %s", (did,)).fetchone()
    if not row or (row["owner"] != user["username"] and user["role"] != "admin"):
        raise HTTPException(404, "No such digest")
    return row


def _llm_conn():
    """The agent code expects tuple rows."""
    return psycopg.connect(DB, autocommit=True)


@app.post("/digests", tags=["digests"], status_code=201,
          summary="Write a digest for one of my watches (LLM, about $0.0002; daily budget enforced)")
def make_digest(body: DigestIn, user=Depends(require("ask"))):
    from agent import brief
    from agent.__main__ import Refused
    with _llm_conn() as conn:
        try:
            return brief.build(conn, user["username"], body.watch_id, body.period)
        except Refused as e:
            raise HTTPException(429 if e.code == 3 else 400, str(e))


@app.post("/ask", tags=["agent"], summary="Ask the Q&A agent (LLM, about $0.0002; every sentence citation-checked)")
def ask(body: AskIn, user=Depends(require("ask")), dbc=Depends(db)):
    from agent.__main__ import Refused, answer
    # the asker's persona shapes Outlook-mode answers (impact assessment, meeting brief); never their permissions
    prof = dbc.execute("SELECT persona FROM user_profiles WHERE username = %s", (user["username"],)).fetchone()
    persona = prof["persona"] if prof else None
    with _llm_conn() as conn:
        history = None
        if body.conversation_id is not None:
            _my_conversation(conn, body.conversation_id, user)
            rows = conn.execute("""SELECT question, result->>'answer' FROM ask_turns WHERE conversation_id = %s
                                   ORDER BY id DESC LIMIT 4""", (body.conversation_id,)).fetchall()
            history = [{"question": q, "answer": a or ""} for q, a in reversed(rows)]
        try:
            r = answer(conn, body.question, history=history, persona=persona)
        except Refused as e:
            raise HTTPException(429 if e.code == 3 else 400, str(e))
        if not body.save:
            return r
        with conn.transaction():
            cid = body.conversation_id
            if cid is None:
                title = re.sub(r"\s+", " ", body.question).strip()[:80] or "New chat"
                cid = conn.execute("INSERT INTO ask_conversations (owner, title) VALUES (%s, %s) RETURNING id",
                                   (user["username"], title)).fetchone()[0]
            tid = conn.execute("""INSERT INTO ask_turns (conversation_id, question, asked_as, run_id, result)
                                  VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                               (cid, body.question, r.get("asked_as") or body.question, r.get("run_id"),
                                json.dumps(r, default=str))).fetchone()[0]
            conn.execute("UPDATE ask_conversations SET updated_at = now() WHERE id = %s", (cid,))
        return {**r, "conversation_id": cid, "turn_id": tid}


# ------------------------------------------------------------------ saved Ask conversations (migration 52)
def _my_conversation(conn, cid: int, user: dict):
    row = conn.execute("SELECT owner FROM ask_conversations WHERE id = %s", (cid,)).fetchone()
    owner = row[0] if row and not isinstance(row, dict) else (row or {}).get("owner")
    if owner != user["username"]:
        raise HTTPException(404, "No such conversation")


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    pinned: bool | None = None


@app.get("/ask/conversations", tags=["agent"], summary="My saved Ask conversations (pinned first, then newest)")
def ask_conversations(limit: int = 100, brief: Literal["outlook", "impact", "meeting"] | None = Query(
                           default=None, description="only chats with an answer of this kind (impact = the "
                                                     "product manager's impact assessments)"),
                       user=Depends(require("ask")), conn=Depends(db)):
    return conn.execute("""SELECT c.id, c.title, c.pinned, c.created_at, c.updated_at,
                                  (SELECT count(*) FROM ask_turns t WHERE t.conversation_id = c.id) AS turns
                           FROM ask_conversations c WHERE c.owner = %s
                             AND (%s::text IS NULL OR EXISTS (SELECT 1 FROM ask_turns t WHERE t.conversation_id = c.id
                                                               AND t.result->>'brief' = %s))
                           ORDER BY c.pinned DESC, c.updated_at DESC LIMIT %s""",
                        (user["username"], brief, brief, min(max(limit, 1), 500))).fetchall()


@app.get("/ask/conversations/{cid}", tags=["agent"], summary="One saved conversation with every question and answer")
def ask_conversation(cid: int, user=Depends(require("ask")), conn=Depends(db)):
    _my_conversation(conn, cid, user)
    c = conn.execute("SELECT id, title, pinned, created_at, updated_at FROM ask_conversations WHERE id = %s",
                     (cid,)).fetchone()
    c["turns"] = conn.execute("""SELECT id, question, asked_as, created_at, result FROM ask_turns
                                 WHERE conversation_id = %s ORDER BY id""", (cid,)).fetchall()
    return c


@app.patch("/ask/conversations/{cid}", tags=["agent"], summary="Rename or pin a saved conversation")
def ask_conversation_update(cid: int, body: ConversationPatch, user=Depends(require("ask")), conn=Depends(db)):
    _my_conversation(conn, cid, user)
    if body.title is not None:
        conn.execute("UPDATE ask_conversations SET title = %s WHERE id = %s", (body.title.strip(), cid))
    if body.pinned is not None:
        conn.execute("UPDATE ask_conversations SET pinned = %s WHERE id = %s", (body.pinned, cid))
    return conn.execute("SELECT id, title, pinned, created_at, updated_at FROM ask_conversations WHERE id = %s",
                        (cid,)).fetchone()


@app.delete("/ask/conversations/{cid}", tags=["agent"], summary="Delete a saved conversation and its turns")
def ask_conversation_delete(cid: int, user=Depends(require("ask")), conn=Depends(db)):
    _my_conversation(conn, cid, user)
    conn.execute("DELETE FROM ask_conversations WHERE id = %s", (cid,))
    return {"deleted": cid}


# ------------------------------------------------------------------ newsletters (migration 51, agent/newsletter.py)
class NewsletterSectionIn(BaseModel):
    title: str | None = Field(default=None, max_length=120, description="Heading in the email; empty: from the prompt")
    prompt: str = Field(min_length=3, max_length=600,
                        examples=["Tell me about new CREG decisions and consultations on tariffs"])


class NewsletterIn(BaseModel):
    title: str = Field(min_length=1, max_length=120, examples=["My Monday market letter"])
    intro: str | None = Field(default=None, max_length=600)
    cadence: Literal["daily", "weekly", "manual"] = "weekly"
    send_hour: int = Field(default=7, ge=0, le=23, description="Brussels time")
    weekday: int = Field(default=1, ge=1, le=7, description="weekly: 1 = Monday")
    channel: Literal["email", "teams", "log"] = "email"
    email: str | None = Field(default=None, max_length=200, description="empty: the address linked to the user")
    active: bool = True
    sections: list[NewsletterSectionIn] = Field(min_length=1, max_length=12)


class IssueIn(BaseModel):
    send: bool = False


def _section_title(s: NewsletterSectionIn) -> str:
    if s.title and s.title.strip():
        return s.title.strip()
    p = re.sub(r"^(?:please\s+)?(?:tell me|notify me|let me know|keep me posted|update me)\s+(?:about|on|when)\s+", "",
               s.prompt.strip(), flags=re.I)
    p = p.rstrip(".?! ")
    return (p[:1].upper() + p[1:])[:80] or "Section"


def _my_newsletter(conn, nid: int, user: dict) -> dict:
    nl = conn.execute("SELECT * FROM newsletters WHERE id = %s", (nid,)).fetchone()
    if not nl or (nl["owner"] != user["username"] and user["role"] != "admin"):
        raise HTTPException(404, "No such newsletter")
    nl["sections"] = conn.execute("""SELECT id, position, title, prompt FROM newsletter_sections
                                     WHERE newsletter_id = %s ORDER BY position, id""", (nid,)).fetchall()
    return nl


def _write_sections(conn, nid: int, sections: list[NewsletterSectionIn]) -> None:
    conn.execute("DELETE FROM newsletter_sections WHERE newsletter_id = %s", (nid,))
    for i, sec in enumerate(sections, 1):
        conn.execute("INSERT INTO newsletter_sections (newsletter_id, position, title, prompt) VALUES (%s,%s,%s,%s)",
                     (nid, i, _section_title(sec), sec.prompt.strip()))


def _email_ok(email: str | None) -> str | None:
    e = (email or "").strip() or None
    if e and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e):
        raise HTTPException(422, "That email address does not look right")
    return e


@app.get("/newsletters", tags=["newsletters"], summary="My newsletters, with their sections and last issue")
def newsletters(user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute("""SELECT n.*, i.id AS last_issue_id, i.created_at AS last_issue_at, i.sent_at AS last_sent_at,
                                  (SELECT count(*) FROM newsletter_issues x WHERE x.newsletter_id = n.id) AS issues
                           FROM newsletters n
                           LEFT JOIN LATERAL (SELECT id, created_at, sent_at FROM newsletter_issues x
                                              WHERE x.newsletter_id = n.id ORDER BY id DESC LIMIT 1) i ON true
                           WHERE n.owner = %s ORDER BY n.id DESC""", (user["username"],)).fetchall()
    for r in rows:
        r["sections"] = conn.execute("""SELECT id, position, title, prompt FROM newsletter_sections
                                        WHERE newsletter_id = %s ORDER BY position, id""", (r["id"],)).fetchall()
    return rows


@app.post("/newsletters", tags=["newsletters"], status_code=201,
          summary="Create a newsletter: one section per prompt, written by the Ask agent for each issue")
def create_newsletter(body: NewsletterIn, user=Depends(require("ask")), conn=Depends(db)):
    with conn.transaction():
        nid = conn.execute("""INSERT INTO newsletters (owner, title, intro, cadence, send_hour, weekday, channel, email,
                                                       active)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                           (user["username"], body.title.strip(), (body.intro or "").strip() or None, body.cadence,
                            body.send_hour, body.weekday, body.channel, _email_ok(body.email), body.active)
                           ).fetchone()["id"]
        _write_sections(conn, nid, body.sections)
    return {"id": nid}


@app.get("/newsletters/{nid}", tags=["newsletters"], summary="One newsletter with its sections")
def get_newsletter(nid: int, user=Depends(require("read")), conn=Depends(db)):
    return _my_newsletter(conn, nid, user)


@app.put("/newsletters/{nid}", tags=["newsletters"], summary="Change a newsletter; its sections are replaced")
def update_newsletter(nid: int, body: NewsletterIn, user=Depends(require("ask")), conn=Depends(db)):
    _my_newsletter(conn, nid, user)
    with conn.transaction():
        conn.execute("""UPDATE newsletters SET title = %s, intro = %s, cadence = %s, send_hour = %s, weekday = %s,
                               channel = %s, email = %s, active = %s, updated_at = now() WHERE id = %s""",
                     (body.title.strip(), (body.intro or "").strip() or None, body.cadence, body.send_hour,
                      body.weekday, body.channel, _email_ok(body.email), body.active, nid))
        _write_sections(conn, nid, body.sections)
    return {"id": nid}


@app.delete("/newsletters/{nid}", tags=["newsletters"], summary="Delete a newsletter and its issues")
def delete_newsletter(nid: int, user=Depends(require("ask")), conn=Depends(db)):
    _my_newsletter(conn, nid, user)
    conn.execute("DELETE FROM newsletters WHERE id = %s", (nid,))
    return {"deleted": nid}


@app.post("/newsletters/{nid}/issues", tags=["newsletters"], status_code=201,
          summary="Write an issue now (one checked Ask run per section, about $0.001 each); send it if asked")
def make_issue(nid: int, body: IssueIn, user=Depends(require("ask")), conn=Depends(db)):
    _my_newsletter(conn, nid, user)
    from agent import newsletter as nlr
    from agent.__main__ import Refused
    with _llm_conn() as lconn:
        try:
            issue = nlr.build(lconn, nid, send=body.send, log=lambda *_: None)
        except Refused as e:
            raise HTTPException(429 if e.code == 3 else 400, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
    return {"id": issue["id"], "title": issue["title"], "cost_usd": issue["cost_usd"],
            "delivery": issue.get("delivery")}


@app.get("/newsletters/{nid}/issues", tags=["newsletters"], summary="Issues of a newsletter, newest first")
def newsletter_issues(nid: int, user=Depends(require("read")), conn=Depends(db)):
    _my_newsletter(conn, nid, user)
    return conn.execute("""SELECT id, title, period_from, period_to, created_at, trigger, sent_at, delivery, cost_usd,
                                  jsonb_array_length(sections) AS sections,
                                  (SELECT count(*) FROM jsonb_array_elements(sections) s
                                   WHERE (s->>'empty')::boolean) AS empty_sections
                           FROM newsletter_issues WHERE newsletter_id = %s ORDER BY id DESC LIMIT 50""",
                        (nid,)).fetchall()


def _my_issue(conn, iid: int, user: dict) -> dict:
    row = conn.execute("SELECT * FROM newsletter_issues WHERE id = %s", (iid,)).fetchone()
    if not row or (row["owner"] != user["username"] and user["role"] != "admin"):
        raise HTTPException(404, "No such issue")
    return row


@app.get("/newsletter-issues/{iid}", tags=["newsletters"],
         summary="One issue: per section the checked sentences, what the checks removed, the sources; the email HTML")
def newsletter_issue(iid: int, user=Depends(require("read")), conn=Depends(db)):
    row = _my_issue(conn, iid, user)
    nl = conn.execute("SELECT id, title, channel, email FROM newsletters WHERE id = %s", (row["newsletter_id"],)).fetchone()
    return {**row, "newsletter": nl}


@app.post("/newsletter-issues/{iid}/send", tags=["newsletters"], summary="Send (or re-send) an issue on its channel")
def send_issue(iid: int, user=Depends(require("ask")), conn=Depends(db)):
    _my_issue(conn, iid, user)
    from agent import newsletter as nlr
    with _llm_conn() as lconn:
        return nlr.deliver(lconn, iid)


@app.get("/charts/{chid}", tags=["agent"],
         summary="A chart the agent made: spec, data points (each with claim id, source, dates), markers, sources")
def chart(chid: int, user=Depends(require("read")), conn=Depends(db)):
    c = conn.execute("""SELECT id, created_at, question, spec, data, markers, sources, summary
                        FROM charts WHERE id = %s""", (chid,)).fetchone()
    if not c:
        raise HTTPException(404, "No such chart")
    return {"type": "chart", **c}


# ------------------------------------------------------------------ Topics agent (migration 27)
TOPIC_EVENT_COLS = """id, topic_key, topic, event_type, event_date, title, quote, source_id, chunk_id, publisher,
                      document, url, published_at, learned_at"""


def _topic_key(conn, key: str) -> str:
    r = conn.execute("""SELECT key FROM topics WHERE lower(key) = lower(%s) OR lower(name) = lower(%s)
                        OR %s ILIKE ANY (keywords) LIMIT 1""", (key, key, key)).fetchone()
    if not r:
        raise HTTPException(404, "Unknown topic (see GET /topics)")
    return r["key"]


@app.get("/topics", tags=["topics"], summary="The topic list, with how many documents and verified events each has")
def topics_list(user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""
        SELECT t.key, t.name, t.description, t.parent, t.products, t.keywords,
               (SELECT count(*) FROM approved_document_topics d WHERE d.topic_key = t.key) AS documents,
               (SELECT count(*) FROM approved_topic_events e WHERE e.topic_key = t.key) AS events,
               (SELECT min(e.event_date) FROM approved_topic_events e WHERE e.topic_key = t.key
                  AND e.event_date >= current_date) AS next_event
        FROM topics t ORDER BY (t.key = 'other'), t.parent NULLS FIRST, t.key""").fetchall()


@app.get("/topics/upcoming", tags=["topics"],
         summary="Deadlines, consultations closing and dates of effect in the next N days (all topics)")
def topics_upcoming(days: int = 30, user=Depends(require("read")), conn=Depends(db)):
    return conn.execute(f"""SELECT {TOPIC_EVENT_COLS}, event_date - current_date AS days_left
                            FROM approved_topic_events
                            WHERE event_type IN ('deadline', 'consultation', 'effective_date', 'publication')
                              AND event_date BETWEEN current_date AND current_date + %s
                            ORDER BY event_date, id""", (max(1, min(days, 365)),)).fetchall()


@app.get("/topics/{key}/timeline", tags=["topics"],
         summary="Verified dated events for a topic and its sub-topics (oldest first), each with quote and source")
def topic_timeline(key: str, start: str | None = Query(default=None, alias="from"),
                   end: str | None = Query(default=None, alias="to"), date_from: str | None = None,
                   date_to: str | None = None, user=Depends(require("read")), conn=Depends(db)):
    k = _topic_key(conn, key)
    date_from, date_to = start or date_from, end or date_to
    return conn.execute(f"""SELECT {TOPIC_EVENT_COLS} FROM approved_topic_events
                            WHERE (topic_key = %(k)s OR topic_key IN (SELECT key FROM topics WHERE parent = %(k)s))
                              AND (%(f)s::date IS NULL OR event_date >= %(f)s::date)
                              AND (%(t)s::date IS NULL OR event_date <= %(t)s::date)
                            ORDER BY event_date, id""", {"k": k, "f": date_from, "t": date_to}).fetchall()


@app.get("/topics/{key}/documents", tags=["topics"],
         summary="Documents about a topic: how they were placed (rule words or the model's reason) and confidence")
def topic_documents(key: str, limit: int = 50, user=Depends(require("read")), conn=Depends(db)):
    k = _topic_key(conn, key)
    return conn.execute("""SELECT source_id, topic_key, confidence, method, evidence, publisher, title, url,
                                  published_at, learned_at
                           FROM approved_document_topics
                           WHERE topic_key = %(k)s OR topic_key IN (SELECT key FROM topics WHERE parent = %(k)s)
                           ORDER BY published_at DESC NULLS LAST LIMIT %(n)s""",
                        {"k": k, "n": max(1, min(limit, 500))}).fetchall()


# ------------------------------------------------------------------ News agent (migration 42, read-only)
@app.get("/news", tags=["news"],
         summary="The week's top energy news for Elia: stories (articles about the same event grouped), ranked by "
                 "rules with their reasons, each with a verified one-line brief and its quote when one was written")
def news_list(limit: int = 10, verified_only: bool = False, user=Depends(require("read")), conn=Depends(db)):
    from agent import news as nw
    with _llm_conn() as c:
        rows = nw.listing(c, max(1, min(limit, 50)), min_score=nw.MIN_SCORE, verified_only=verified_only)
    return {"count": len(rows), "stories": rows,
            "note": "Rank and reasons are rules (Belgium / neighbours named, tracked companies, grid topics, regulator "
                    "publisher, number of publishers). headline / what / quote are written by a model and verified; "
                    "a story without them has not been verified (yet)."}


# ------------------------------------------------------------------ Grid mix agent (migration 41, read-only)
@app.get("/grid-mix", tags=["grid-mix"],
         summary="Belgium per UTC day (ENTSO-E): demand, peak, day-ahead load forecast error, renewable / low-carbon / "
                 "fossil shares, residual load, and each fuel's energy and share. Newest first. gen_minus_load_mwh is "
                 "an estimate of the net position, not a measured flow")
def grid_mix(days: int = 7, day: date | None = None, user=Depends(require("read")), conn=Depends(db)):
    from agent import gridmix as gm
    with _llm_conn() as c:
        out = gm.days(c, max(1, min(days, 90)), day=day)
        for d in out:
            d["fuels"] = gm.fuels(c, d["day"])
        feed = c.execute("""SELECT count(*) FROM market_series WHERE provider = 'entsoe'
                            AND key LIKE 'entsoe\_be\_gen\_%%'""").fetchone()[0]
    return {"count": len(out), "days": out,
            "note": None if out else ("No data yet: the source 'ENTSO-E generation per fuel and total load (BE)' is "
                                      "proposed; it is collected once Domen approves it." if not feed else
                                      "No complete day collected yet."),
            "licence": "Source: ENTSO-E Transparency Platform"}


# ------------------------------------------------------------------ Financial agent (migration 40, read-only)
FIN_COLS = """id, company, company_id, metric, status, value, unit, value_text, period, title, quote, source_id, chunk_id,
              publisher, document, url, published_at, learned_at"""


@app.get("/financials", tags=["financials"],
         summary="Verified company financial facts (results, guidance, investment plans, capital increases, bonds, "
                 "dividends, ratings), newest first; each with its exact quote, value and period as written")
def financials_list(company: str | None = None,
                    metric: Literal["revenue", "ebitda", "ebit", "net_profit", "capex", "investment_programme", "rab",
                                    "net_debt", "dividend", "capital_increase", "bond_issue", "loan", "credit_rating",
                                    "acquisition", "regulated_return"] | None = None,
                    status: Literal["reported", "guidance", "plan", "transaction"] | None = None,
                    limit: int = 50, user=Depends(require("read")), conn=Depends(db)):
    cid = None
    if company:
        from agent import financials as fin
        with _llm_conn() as c:
            cid = fin.link_company(fin.company_names(c), company)
    rows = conn.execute(f"""
        SELECT {FIN_COLS} FROM approved_fin_facts
        WHERE (%(c)s::text IS NULL OR company_id = %(cid)s OR company ILIKE '%%' || %(c)s || '%%')
          AND (%(m)s::text IS NULL OR metric = %(m)s) AND (%(st)s::text IS NULL OR status = %(st)s)
        ORDER BY coalesce(published_at, learned_at) DESC, id LIMIT %(n)s""",
                        {"c": company, "cid": cid, "m": metric, "st": status, "n": max(1, min(limit, 500))}).fetchall()
    feeds = conn.execute("""SELECT id, name, status FROM source_registry
                            WHERE config->>'kind' = 'press_release' ORDER BY id""").fetchall()
    return {"company": company, "company_id": cid, "count": len(rows), "facts": rows, "sources": feeds,
            "note": "Values and periods are copied from the quote. Company releases are read once their source is "
                    "approved; until then facts come from approved news and regulator documents."}


# ------------------------------------------------------------------ Technology agent (migration 37, read-only)
TECH_COLS = """id, tech_key, technology, kind, stage, project, title, value, unit, event_date, date_precision, regions,
               quote, source_id, chunk_id, publisher, document, url, published_at, learned_at"""


@app.get("/technology", tags=["technology"],
         summary="The technologies (storage, hydrogen, offshore wind / HVDC, solar, electrification, grid tech, "
                 "nuclear), with documents, verified signals, signals about Belgium and the latest signal date")
def technology_list(user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""
        SELECT t.key, t.name, t.description, t.keywords,
               (SELECT count(*) FROM approved_document_topics d WHERE d.topic_key = t.key) AS documents,
               (SELECT count(*) FROM approved_tech_signals g WHERE g.tech_key = t.key) AS signals,
               (SELECT count(*) FROM approved_tech_signals g WHERE g.tech_key = t.key AND 'BE' = ANY(g.regions))
                   AS signals_be,
               (SELECT max(coalesce(g.published_at, g.learned_at)) FROM approved_tech_signals g
                 WHERE g.tech_key = t.key) AS latest
        FROM topics t WHERE t.parent = 'technology' ORDER BY signals DESC, documents DESC, t.key""").fetchall()


@app.get("/technology/signals", tags=["technology"],
         summary="Verified technology signals (milestone | capacity | cost | policy | innovation), newest first; "
                 "each with its exact quote, value and date as written, regions (set by code) and source")
def technology_signals(tech: str | None = None, region: str | None = None,
                       kind: Literal["milestone", "capacity", "cost", "policy", "innovation"] | None = None,
                       since: str | None = None, limit: int = 50, user=Depends(require("read")), conn=Depends(db)):
    from agent import technology as tech_agent
    try:
        with _llm_conn() as c:
            k = tech_agent.resolve_key(c, tech)       # key, name, keyword or an everyday word ("batteries")
    except ValueError:
        raise HTTPException(404, "Unknown technology (see GET /technology)")
    rows = conn.execute(f"""
        SELECT {TECH_COLS} FROM approved_tech_signals
        WHERE (%(k)s::text IS NULL OR tech_key = %(k)s) AND (%(r)s::text IS NULL OR upper(%(r)s) = ANY(regions))
          AND (%(kd)s::text IS NULL OR kind = %(kd)s)
          AND (%(s)s::date IS NULL OR coalesce(published_at, learned_at) >= %(s)s::date)
        ORDER BY coalesce(published_at, learned_at) DESC, ('BE' = ANY(regions)) DESC, id LIMIT %(n)s""",
                        {"k": k, "r": region, "kd": kind, "s": since, "n": max(1, min(limit, 500))}).fetchall()
    return {"technology": k, "region": region, "kind": kind, "count": len(rows), "signals": rows,
            "note": "Values and dates are copied from the quote; regions come from the quote and title (code)."}


# ------------------------------------------------------------------ Geopolitical agent (migration 45, read-only)
GEO_COLS = """id, theme_key, theme, kind, title, value, unit, event_date, date_precision, regions, quote, source_id,
              chunk_id, publisher, document, url, published_at, learned_at"""


@app.get("/geopolitics", tags=["geopolitics"],
         summary="The geopolitical themes (gas supply and LNG, sanctions and trade, critical materials, infrastructure "
                 "security, wars and conflicts, energy security) with documents, verified signals, signals about "
                 "Belgium, the latest signal date and a fixed note on why the theme matters to a TSO")
def geopolitics_list(user=Depends(require("read")), conn=Depends(db)):
    from agent.geopolitics import WHY
    rows = conn.execute("""
        SELECT t.key, t.name, t.description, t.keywords,
               (SELECT count(*) FROM approved_document_topics d WHERE d.topic_key = t.key) AS documents,
               (SELECT count(*) FROM approved_geo_signals g WHERE g.theme_key = t.key) AS signals,
               (SELECT count(*) FROM approved_geo_signals g WHERE g.theme_key = t.key AND 'BE' = ANY(g.regions))
                   AS signals_be,
               (SELECT max(coalesce(g.published_at, g.learned_at)) FROM approved_geo_signals g
                 WHERE g.theme_key = t.key) AS latest
        FROM topics t WHERE t.parent = 'geopolitics' ORDER BY signals DESC, documents DESC, t.key""").fetchall()
    return [{**r, "why": WHY.get(r["key"])} for r in rows]


@app.get("/geopolitics/signals", tags=["geopolitics"],
         summary="Verified geopolitical signals (event | measure | agreement | supply | risk), newest first; each "
                 "with its exact quote, value and date as written, countries (set by code), severity and source")
def geopolitics_signals(theme: str | None = None, region: str | None = None,
                        kind: Literal["event", "measure", "agreement", "supply", "risk"] | None = None,
                        since: str | None = None, limit: int = 50, user=Depends(require("read")), conn=Depends(db)):
    from agent import geopolitics as geo
    try:
        with _llm_conn() as c:
            k = geo.resolve_key(c, theme)             # key, name, keyword or an everyday word ("LNG", "sanctions")
    except ValueError:
        raise HTTPException(404, "Unknown geopolitical theme (see GET /geopolitics)")
    rows = conn.execute(f"""
        SELECT {GEO_COLS} FROM approved_geo_signals
        WHERE (%(k)s::text IS NULL OR theme_key = %(k)s) AND (%(r)s::text IS NULL OR upper(%(r)s) = ANY(regions))
          AND (%(kd)s::text IS NULL OR kind = %(kd)s)
          AND (%(s)s::date IS NULL OR coalesce(published_at, learned_at) >= %(s)s::date)
        ORDER BY coalesce(published_at, learned_at) DESC, ('BE' = ANY(regions)) DESC, id LIMIT %(n)s""",
                        {"k": k, "r": region, "kd": kind, "s": since, "n": max(1, min(limit, 500))}).fetchall()
    rows = [{**r, "severity": geo.severity(r["theme_key"], r["kind"], r["regions"])} for r in rows]
    return {"theme": k, "region": region, "kind": kind, "count": len(rows), "signals": rows,
            "why": geo.WHY.get(k) if k else None, "country_names": geo.REGION_NAMES,
            "note": "Values and dates are copied from the quote; countries come from the quote and title (code). "
                    "'Why it matters' is a fixed note per theme, not a model's reading of the event."}


# ------------------------------------------------------------------ Markets agent (read-only)
@app.get("/markets", tags=["markets"],
         summary="Tracked market series: what is live (Elia), what waits for a source or the ENTSO-E token, "
                 "with the latest day's statistics and flags")
def markets(user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute("""SELECT key, name, description, provider, dataset, unit, registry_id, status, status_note,
                                  products, topic_key, frequency FROM market_series
                           ORDER BY status = 'active' DESC, provider, key""").fetchall()
    # One query per kind, not two per series: the stats views aggregate on every read (was ~13 s, now well under 1 s).
    # World Bank Pink Sheet series are monthly (one value per month); the rest are summarised per UTC day.
    daily = {r.pop("series"): r for r in conn.execute("""
        SELECT DISTINCT ON (series) series, day, points, min, max, mean, p50, complete FROM market_daily_stats
        ORDER BY series, day DESC""").fetchall()}
    monthly = {r.pop("series"): r for r in conn.execute("""
        SELECT DISTINCT ON (series) series, month, value, change_pct, yoy_pct, min_12m, max_12m
        FROM market_monthly_stats ORDER BY series, month DESC""").fetchall()}
    flags = {r["series"]: r["n"] for r in conn.execute("""
        SELECT series, count(*) AS n FROM current_market_flags WHERE day >= current_date - 30 GROUP BY 1""")}
    for r in rows:
        r["latest"] = (monthly if r["frequency"] == "month" else daily).get(r["key"])
        r["flags_30d"] = flags.get(r["key"], 0)
    return rows


@app.get("/markets/{series}/stats", tags=["markets"],
         summary="Daily statistics (min, max, mean, spread, percentiles) per UTC day, with that day's anomaly / "
                 "regime flags and same-day context (context only, never a cause)")
def market_stats(series: str, start: str | None = Query(default=None, alias="from"),
                 end: str | None = Query(default=None, alias="to"), days: int = 14,
                 user=Depends(require("read")), conn=Depends(db)):
    m = conn.execute("SELECT key, name, unit, status, status_note, frequency FROM market_series WHERE key = %s",
                     (series,)).fetchone()
    if not m:
        raise HTTPException(404, "Unknown series (see GET /markets)")
    if m["status"] != "active":
        return {**m, "days": [], "note": m["status_note"]}
    if m["frequency"] == "month":
        months = conn.execute("""SELECT month, value, prev_value, change_pct, year_ago_value, yoy_pct, min_12m, max_12m,
                                        avg_12m, claim_id, source_id FROM market_monthly_stats WHERE series = %s
                                 ORDER BY month DESC LIMIT %s""", (series, max(1, min(days, 120)))).fetchall()
        flags = conn.execute("""SELECT id, day, flag, severity, value, reason, baseline FROM current_market_flags
                                WHERE series = %s ORDER BY day DESC, id""", (series,)).fetchall()
        return {**m, "days": [], "months": months, "flags": flags,
                "note": "Monthly averages (World Bank Pink Sheet). `days` is a count of months here."}
    try:
        rows = conn.execute("""SELECT day, points, complete, min, max, mean, stddev, p05, p25, p50, p75, p95,
                                      min_claim_id, min_at, max_claim_id, max_at, source_ids
                               FROM market_daily_stats WHERE series = %(s)s
                                 AND (%(f)s::date IS NULL OR day >= %(f)s::date)
                                 AND (%(t)s::date IS NULL OR day <= %(t)s::date)
                               ORDER BY day DESC LIMIT %(n)s""",
                            {"s": series, "f": start, "t": end, "n": max(1, min(days, 366))}).fetchall()
    except psycopg.errors.InvalidDatetimeFormat:
        raise HTTPException(422, "from / to must be dates like 2026-01-31")
    flags: dict = {}
    for f in conn.execute("""SELECT id, day, flag, severity, value, reason, baseline, claim_ids, source_ids, context
                             FROM current_market_flags WHERE series = %s AND day = ANY(%s) ORDER BY id""",
                          (series, [r["day"] for r in rows])):
        flags.setdefault(f["day"], []).append(f)
    for r in rows:
        r["flags"] = flags.get(r["day"], [])
    return {**m, "days": rows,
            "note": "Days are UTC. Context items happened on the same day; that does not mean they caused anything."}


COMPARE = {   # one market, the same metric per country; every series is a published source (no estimates)
    "day_ahead": {"label": "Day-ahead price", "unit": "EUR/MWh",
                  "series": {"BE": "gi_be_price_da", "NL": "gi_nl_price_da", "FR": "gi_fr_price_da",
                             "DE": "gi_de_lu_price_da"}},
    "afrr_up": {"label": "aFRR balancing energy price, up", "unit": "EUR/MWh",
                "series": {c: f"entsoe_{c.lower()}_afrr_price_up" for c in ("BE", "NL", "FR", "DE", "AT")}},
    "afrr_down": {"label": "aFRR balancing energy price, down", "unit": "EUR/MWh",
                  "series": {c: f"entsoe_{c.lower()}_afrr_price_down" for c in ("BE", "NL", "FR", "DE", "AT")}},
    "mfrr": {"label": "mFRR balancing energy price", "unit": "EUR/MWh",
             "series": {c: f"entsoe_{c.lower()}_mfrr_price" for c in ("BE", "NL", "FR", "AT")}},
    "net_position": {"label": "Core net position (JAO)", "unit": "MW", "no_gap": True,   # positions net to ~0
                     "series": {c: f"jao_core_netpos_{c.lower()}" for c in ("BE", "NL", "FR", "DE")}},
}


@app.get("/markets/compare", tags=["markets"],
         summary="Belgium vs its neighbours, per UTC day: mean, min and max of the same market in each country (day-"
                 "ahead, aFRR up / down, mFRR, Core net position), Belgium's gap to the neighbours' mean, and the "
                 "claim ids behind min / max. Only published values; days without data stay empty")
def market_compare(market: str = "day_ahead", days: int = 14, user=Depends(require("read")), conn=Depends(db)):
    if market not in COMPARE:
        raise HTTPException(404, f"market must be one of: {', '.join(COMPARE)}")
    spec = COMPARE[market]
    keys = {k: c for c, k in spec["series"].items()}
    meta = {r["key"]: r for r in conn.execute("""SELECT key, name, status, provider FROM market_series
                                                  WHERE key = ANY(%s)""", (list(keys),)).fetchall()}
    rows = conn.execute("""
        SELECT series, day, points, complete, round(mean, 2) AS mean, min, max, min_claim_id, max_claim_id, source_ids
        FROM market_daily_stats WHERE series = ANY(%(k)s) AND day > current_date - %(n)s::int
        ORDER BY day DESC""", {"k": list(keys), "n": max(1, min(days, 90))}).fetchall()
    by_day: dict = {}
    for r in rows:
        by_day.setdefault(r["day"], {})[keys[r["series"]]] = {k: r[k] for k in r if k not in ("series", "day")}
    out = []
    for day in sorted(by_day, reverse=True):
        c = by_day[day]
        others = [v["mean"] for k, v in c.items() if k != "BE" and v["mean"] is not None]
        gap = (round(float(c["BE"]["mean"]) - sum(map(float, others)) / len(others), 2)
               if "BE" in c and c["BE"]["mean"] is not None and others and not spec.get("no_gap") else None)
        out.append({"day": day, "countries": c, "be_minus_neighbours_mean": gap})
    return {"market": market, "label": spec["label"], "unit": spec["unit"],
            "countries": [{"country": c, "series": k, "name": meta.get(k, {}).get("name"),
                           "status": meta.get(k, {}).get("status", "missing"), "provider": meta.get(k, {}).get("provider")}
                          for c, k in spec["series"].items()],
            "days": out, "markets": {k: v["label"] for k, v in COMPARE.items()},
            "note": "Days are UTC. Each country's figure is that day's statistic of its own published series "
                    "(ENTSO-E, Grid Intel <- Energy-Charts / Elia, JAO); aFRR is the quarter-hour mean of ENTSO-E's "
                    "4-second prices. A gap is a difference, not a cause."}


# ------------------------------------------------------------------ Intel cards (one format, 4 categories + summary)
@app.get("/intel/cards", tags=["intel"],
         summary="Simple cards in one format: market | gridmix | news | regulatory | companies | financial | infrastructure | "
                 "technology | geopolitics | "
                 "outages | summary. "
                 "Each has a title, a headline number or trend, short text, sources with dates, a status "
                 "(verified | estimate | unconfirmed) and a ready question for Ask. mine=true: only my watches' topics, "
                 "companies and products")
def intel_cards(category: Literal["market", "gridmix", "news", "regulatory", "companies", "financial", "infrastructure",
                                  "technology", "geopolitics",
                                  "outages", "summary"]
                | None = None,
                mine: bool = False, limit: int = 50, user=Depends(require("read")), conn=Depends(db)):
    from agent import cards as intel
    with _llm_conn() as c:
        tags = intel.tags_of(c, user["username"]) if mine else None
        out = intel.cards(c, category, max(1, min(limit, 200)), tags)
    return {"category": category, "mine": mine, "filter": tags, "count": len(out), "cards": out}


@app.get("/intel/categories", tags=["intel"], summary="The card tabs with counts, the latest and next date each")
def intel_categories(user=Depends(require("read"))):
    from agent import cards as intel
    with _llm_conn() as c:
        return intel.categories(c)


# ------------------------------------------------------------------ Outages agent (read-only)
@app.get("/outages", tags=["outages"],
         summary="Outages (latest version of each message): zone BE/FR/NL/DE, active at a time, unplanned only. "
                 "MW, dates and planned/forced are the publisher's own fields")
def outages_list(zone: str | None = None, active: bool | None = None, unplanned: bool | None = None,
                 at: str | None = None, limit: int = 100, user=Depends(require("read")), conn=Depends(db)):
    try:
        rows = conn.execute("""
            SELECT id, feed, message_id, version, versions, state, publisher, asset_name, asset_eic, asset_type,
                   asset_detail, company_id, company_name, fuel, bidding_zone, border, installed_mw, unavailable_mw,
                   available_mw, starts_at, ends_at, planned, reason, url, published_at, learned_at, source_id
            FROM current_outages
            WHERE (%(z)s::text IS NULL OR bidding_zone = upper(%(z)s))
              AND (%(u)s::boolean IS NULL OR planned = NOT %(u)s)
              AND (%(a)s::boolean IS NULL OR %(a)s = (state <> 'cancelled' AND starts_at <= coalesce(%(t)s::timestamptz, now())
                                                      AND (ends_at IS NULL OR ends_at > coalesce(%(t)s::timestamptz, now()))))
            ORDER BY starts_at DESC LIMIT %(n)s""",
                            {"z": zone, "u": unplanned, "a": active, "t": at, "n": max(1, min(limit, 500))}).fetchall()
    except psycopg.errors.InvalidDatetimeFormat:
        raise HTTPException(422, "at must be a time like 2026-12-06T12:00:00Z")
    feeds = conn.execute("""SELECT key, name, provider, covers, zones, status, registry_id, note, terms_note
                            FROM outage_feeds ORDER BY array_position(ARRAY['active','proposed','waiting_for_token',
                                                                            'rejected'], status), key""").fetchall()
    return {"count": len(rows), "outages": rows, "feeds": feeds,
            "note": "Times are UTC. Empty until an outage source is approved; see feeds for what waits and why."}


@app.get("/consultations", tags=["regulation"],
         summary="Public consultations (CREG, ACER) with status and deadline: open ones first, nearest deadline "
                 "first. Filter by status (open / closed), publisher, keyword in the title or policy area")
def consultations_list(status: str | None = None, publisher: str | None = None, q: str | None = None,
                       limit: int = 100, user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute("""
        SELECT id, publisher, code, title, status, opened_at, deadline, published_at, policy_area, language, url,
               source_id, first_seen, updated_at,
               CASE WHEN status = 'open' AND deadline IS NOT NULL
                    THEN (deadline AT TIME ZONE 'UTC')::date - (now() AT TIME ZONE 'UTC')::date END AS days_left
        FROM approved_consultations
        WHERE (%(s)s::text IS NULL OR status = lower(%(s)s))
          AND (%(p)s::text IS NULL OR publisher = upper(%(p)s))
          AND (%(q)s::text IS NULL OR title ILIKE '%%' || %(q)s || '%%' OR policy_area ILIKE '%%' || %(q)s || '%%'
               OR code ILIKE '%%' || %(q)s || '%%')
        ORDER BY status = 'open' DESC, CASE WHEN status = 'open' THEN deadline END ASC NULLS LAST,
                 deadline DESC NULLS LAST
        LIMIT %(n)s""", {"s": status, "p": publisher, "q": q, "n": max(1, min(limit, 500))}).fetchall()
    return {"count": len(rows), "consultations": rows,
            "note": "Times are UTC. Status and deadline as the publisher's page states them on the last collection."}


@app.post("/intel/estimate", tags=["intel"], status_code=201,
          summary="Write a new 'what this may mean for Elia' line from the top verified cards (one small-model call, "
                  "about $0.0003; labelled status=estimate, never a fact; daily budget enforced)")
def intel_estimate(mine: bool = False, user=Depends(require("ask"))):
    from agent import cards as intel, estimate
    with _llm_conn() as c:
        e = estimate.make(c, intel.top(c, user["username"] if mine else None), "summary",
                          owner=user["username"])
    if not e:
        raise HTTPException(409, "No estimate stored: switched off, budget reached, nothing to say, or it failed the "
                                 "checks (it must cite the cards, use cautious words and add no new numbers).")
    return e


@app.get("/usage", tags=["agent"], summary="LLM spend per day and today's budget")
def usage(user=Depends(require("read")), conn=Depends(db)):
    days = conn.execute("""SELECT at::date AS day, model, count(DISTINCT run_id) AS runs, sum(tokens_in) AS tokens_in,
                                  sum(tokens_out) AS tokens_out, sum(cost_usd) AS cost_usd
                           FROM llm_usage GROUP BY 1, 2 ORDER BY 1""").fetchall()
    today = conn.execute("SELECT coalesce(sum(cost_usd), 0) AS s FROM llm_usage WHERE at >= date_trunc('day', now())"
                         ).fetchone()["s"]
    return {"days": days, "today_usd": today, "daily_budget_usd": float(os.environ.get("LLM_DAILY_BUDGET_USD", "0.50"))}


@app.get("/health", tags=["auth"], summary="Liveness check (no login)")
def health(conn=Depends(db)):
    conn.execute("SELECT 1")
    return {"ok": True}


# ------------------------------------------------------------------ search + documents (wiki, read-only, no model)
# One search box across everything: graph entities, documents (title and text), topics, market series, registry
# sources, alerts and technology signals. Postgres full-text ('simple' config, every word as a prefix), so it costs
# nothing and answers in milliseconds. Only approved sources and the current version of each document are searched.
SEARCH_TYPES = ("entity", "document", "topic", "series", "source", "alert", "tech")
HL = "StartSel=[[, StopSel=]], MaxFragments=1, MaxWords=28, MinWords=12, ShortWord=2, FragmentDelimiter=' … '"
HL_ALL = "StartSel=[[, StopSel=]], HighlightAll=true"

# Each type: (inner query, highlight options). The inner query ranks and limits; the snippet is cut afterwards,
# only for the rows shown. Inner columns: id, sub, title, meta, date, score, total, hl_text.
NOT_SUPERSEDED = "a.id NOT IN (SELECT supersedes FROM changes WHERE supersedes IS NOT NULL)"
SEARCH_SQL = {
    "entity": ("""
        WITH al AS (SELECT canonical_entity(entity_id) AS cid, string_agg(alias, ' ') AS names
                    FROM entity_aliases GROUP BY 1)
        SELECT e.id::text AS id, e.kind AS sub, e.name AS title, e.country AS meta, NULL::timestamptz AS date,
               coalesce(e.description, '') AS hl_text,
               ts_rank(v, q) + CASE WHEN lower(e.name) = %(raw)s THEN 10 WHEN lower(e.name) LIKE %(raw)s || '%%' THEN 2
                                    ELSE 0 END AS score,
               count(*) OVER () AS total
        FROM entities e LEFT JOIN al ON al.cid = e.id, to_tsquery('simple', %(tq)s) q,
             LATERAL (SELECT to_tsvector('simple', e.name || ' ' || coalesce(e.description, '') || ' ' ||
                                         coalesce(al.names, ''))) x(v)
        WHERE canonical_entity(e.id) = e.id AND e.kind <> 'document' AND v @@ q
        ORDER BY score DESC, e.name LIMIT %(lim)s""", HL_ALL),
    "document": ("""
        WITH q AS (SELECT to_tsquery('simple', %(tq)s) AS q),
        docs AS (SELECT DISTINCT ON (s.url) s.* FROM approved_sources s WHERE coalesce(s.kind, '') <> 'data'
                 ORDER BY s.url, s.fetched_at DESC, s.id DESC),
        hits AS (SELECT c.source_id, max(ts_rank(c.tsv, q.q)) AS r,
                        (array_agg(c.id ORDER BY ts_rank(c.tsv, q.q) DESC))[1] AS best
                 FROM approved_chunks c, q WHERE c.tsv @@ q.q GROUP BY 1),
        found AS (SELECT d.id, d.title, d.publisher, d.published_at, d.kind, h.best,
                         coalesce(h.r, 0) + CASE WHEN to_tsvector('simple', coalesce(d.title, '')) @@ q.q
                                                 THEN 1 ELSE 0 END AS score
                  FROM docs d CROSS JOIN q LEFT JOIN hits h ON h.source_id = d.id
                  WHERE h.source_id IS NOT NULL
                     OR to_tsvector('simple', coalesce(d.title, '') || ' ' || coalesce(d.publisher, '')) @@ q.q),
        top AS (SELECT f.*, count(*) OVER () AS total FROM found f
                ORDER BY f.score DESC, f.published_at DESC NULLS LAST LIMIT %(lim)s)
        SELECT t.id::text AS id, t.kind AS sub, coalesce(t.title, t.publisher) AS title, t.publisher AS meta,
               t.published_at AS date, coalesce(ch.text, t.title, '') AS hl_text, t.score, t.total
        FROM top t LEFT JOIN approved_chunks ch ON ch.id = t.best""", HL),
    "topic": ("""
        SELECT t.key AS id, t.parent AS sub, t.name AS title, NULL AS meta, NULL::timestamptz AS date,
               t.description AS hl_text, ts_rank(v, q) AS score, count(*) OVER () AS total
        FROM topics t, to_tsquery('simple', %(tq)s) q,
             LATERAL (SELECT to_tsvector('simple', t.key || ' ' || t.name || ' ' || t.description || ' ' ||
                                         array_to_string(t.keywords, ' ') || ' ' || array_to_string(t.products, ' '))) x(v)
        WHERE v @@ q ORDER BY score DESC, t.name LIMIT %(lim)s""", HL_ALL),
    "series": ("""
        SELECT m.key AS id, m.status AS sub, m.name AS title, m.provider || coalesce(' · ' || m.unit, '') AS meta,
               NULL::timestamptz AS date, coalesce(m.description, '') AS hl_text,
               ts_rank(v, q) + CASE WHEN m.status = 'active' THEN 0.5 ELSE 0 END AS score, count(*) OVER () AS total
        FROM market_series m, to_tsquery('simple', %(tq)s) q,
             LATERAL (SELECT to_tsvector('simple', replace(m.key, '_', ' ') || ' ' || m.name || ' ' ||
                      coalesce(m.description, '') || ' ' || m.provider || ' ' ||
                      array_to_string(coalesce(m.products, '{}'), ' '))) x(v)
        WHERE v @@ q ORDER BY score DESC, m.name LIMIT %(lim)s""", HL_ALL),
    "source": ("""
        SELECT r.id::text AS id, r.status AS sub, r.name AS title, r.publisher || ' · ' || r.type AS meta,
               r.updated_at AS date, r.start_url AS hl_text, ts_rank(v, q) AS score, count(*) OVER () AS total
        FROM source_registry r, to_tsquery('simple', %(tq)s) q,
             LATERAL (SELECT to_tsvector('simple', r.name || ' ' || r.publisher || ' ' || r.type || ' ' ||
                      regexp_replace(r.start_url, '[^a-zA-Z0-9]+', ' ', 'g'))) x(v)
        WHERE v @@ q ORDER BY score DESC, r.name LIMIT %(lim)s""", HL_ALL),
    "alert": (f"""
        SELECT a.id::text AS id, a.severity AS sub, coalesce(a.title, a.summary) AS title, a.rule AS meta,
               a.happened_from AS date, coalesce(a.summary, '') AS hl_text, ts_rank(v, q) AS score,
               count(*) OVER () AS total
        FROM approved_changes a, to_tsquery('simple', %(tq)s) q,
             LATERAL (SELECT to_tsvector('simple', coalesce(a.title, '') || ' ' || coalesce(a.summary, '') || ' ' ||
                      coalesce(a.subject, '') || ' ' || coalesce(a.publisher, '') || ' ' ||
                      array_to_string(coalesce(a.products, '{{}}'), ' '))) x(v)
        WHERE v @@ q AND {NOT_SUPERSEDED}
        ORDER BY score DESC, a.happened_from DESC LIMIT %(lim)s""", HL),
    "tech": ("""
        SELECT t.id::text AS id, t.kind AS sub, t.title AS title, t.technology || coalesce(' · ' || t.publisher, '') AS meta,
               coalesce(t.event_date::timestamptz, t.published_at) AS date, coalesce(t.quote, '') AS hl_text,
               ts_rank(v, q) AS score, count(*) OVER () AS total, t.source_id
        FROM approved_tech_signals t, to_tsquery('simple', %(tq)s) q,
             LATERAL (SELECT to_tsvector('simple', coalesce(t.title, '') || ' ' || coalesce(t.technology, '') || ' ' ||
                      coalesce(t.project, '') || ' ' || coalesce(t.quote, ''))) x(v)
        WHERE v @@ q ORDER BY score DESC, date DESC NULLS LAST LIMIT %(lim)s""", HL),
}


def search_terms(q: str) -> tuple[str, list[str]]:
    """'aFRR price' -> 'afrr:* & price:*'. Words only (letters, digits, any script), at most 8."""
    words = re.findall(r"\w+", q.lower(), flags=re.UNICODE)[:8]
    return " & ".join(f"{w}:*" for w in words), words


@app.get("/search", tags=["search"],
         summary="Search everything at once: entities, documents (title and text), topics, market series, sources, "
                 "alerts and technology signals. Full-text, no model, approved sources only. Highlights are [[...]]")
def search(q: str = Query(min_length=1, max_length=200), types: str | None = None, limit: int = 6,
           user=Depends(require("read")), conn=Depends(db)):
    t0 = time.perf_counter()
    tq, words = search_terms(q)
    wanted = [t for t in (types.split(",") if types else SEARCH_TYPES) if t in SEARCH_TYPES]
    groups, counts = [], {}
    if words:
        p = {"tq": tq, "raw": " ".join(words), "lim": max(1, min(limit, 50))}
        for t in wanted:
            inner, opts = SEARCH_SQL[t]
            rows = conn.execute(f"""SELECT x.*, ts_headline('simple', x.hl_text, to_tsquery('simple', %(tq)s),
                                                            %(opts)s) AS snippet
                                    FROM ({inner}) x ORDER BY x.score DESC""", {**p, "opts": opts}).fetchall()
            for r in rows:
                r.pop("hl_text", None)
            counts[t] = rows[0]["total"] if rows else 0
            if rows:
                groups.append({"type": t, "total": counts[t],
                               "hits": [{k: v for k, v in r.items() if k != "total"} | {"type": t} for r in rows]})
    best = lambda g: max(float(h["score"] or 0) for h in g["hits"])
    groups.sort(key=lambda g: -best(g))
    return {"query": q, "words": words, "took_ms": round((time.perf_counter() - t0) * 1000, 1),
            "total": sum(counts.values()), "counts": counts, "groups": groups}


@app.get("/documents", tags=["search"],
         summary="Documents (current version, approved sources), newest first; filter by registry source or topic")
def documents(registry_id: int | None = None, topic: str | None = None, limit: int = 50,
              user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""
        SELECT * FROM (SELECT DISTINCT ON (s.url) s.id, s.title, s.publisher, s.url, s.kind, s.published_at,
                                                  s.fetched_at, s.registry_id
                       FROM approved_sources s ORDER BY s.url, s.fetched_at DESC, s.id DESC) s
        WHERE coalesce(s.kind, '') <> 'data'
          AND (%(r)s::bigint IS NULL OR s.registry_id = %(r)s)
          AND (%(t)s::text IS NULL OR EXISTS (SELECT 1 FROM approved_document_topics d
                                              WHERE d.source_id = s.id AND d.topic_key = %(t)s))
        ORDER BY s.published_at DESC NULLS LAST, s.id DESC LIMIT %(n)s""",
        {"r": registry_id, "t": topic, "n": max(1, min(limit, 500))}).fetchall()


@app.get("/documents/{sid}", tags=["search"],
         summary="One document: where it came from, its text (in parts), topics, graph entity and facts, alerts, "
                 "technology signals, other versions")
def document(sid: int, user=Depends(require("read")), conn=Depends(db)):
    d = conn.execute("""SELECT s.id, s.title, s.publisher, s.url, s.kind, s.published_at, s.fetched_at, s.registry_id,
                               r.name AS registry_name
                        FROM approved_sources s LEFT JOIN source_registry r ON r.id = s.registry_id
                        WHERE s.id = %s""", (sid,)).fetchone()
    if not d:
        raise HTTPException(404, "No such document (or its source is not approved)")
    current = conn.execute("""SELECT id FROM approved_sources WHERE url = %s ORDER BY fetched_at DESC, id DESC
                              LIMIT 1""", (d["url"],)).fetchone()
    d["current_id"] = current["id"] if current else d["id"]
    d["versions"] = conn.execute("""SELECT id, fetched_at FROM approved_sources WHERE url = %s
                                    ORDER BY fetched_at DESC""", (d["url"],)).fetchall()
    d["chunks"] = conn.execute("""SELECT id, chunk_index, text FROM approved_chunks WHERE source_id = %s
                                  ORDER BY chunk_index LIMIT 40""", (sid,)).fetchall()
    d["topics"] = conn.execute("""SELECT d.topic_key, t.name, d.confidence, d.method, d.evidence
                                  FROM approved_document_topics d JOIN topics t ON t.key = d.topic_key
                                  WHERE d.source_id = %s ORDER BY d.confidence DESC""", (sid,)).fetchall()
    ent = conn.execute("""SELECT canonical_entity(id) AS id FROM entities WHERE kind = 'document' AND source_id = %s
                          ORDER BY id LIMIT 1""", (sid,)).fetchone()
    d["entity_id"] = ent["id"] if ent else None
    d["facts"] = conn.execute("""
        SELECT g.id, g.subject_cid AS source, s.name AS source_name, s.kind AS source_kind, g.predicate,
               g.object_cid AS target, o.name AS target_name, o.kind AS target_kind, g.detail, g.quote, g.verdict,
               g.happened_at
        FROM graph_lines g JOIN entities s ON s.id = g.subject_cid JOIN entities o ON o.id = g.object_cid
        WHERE g.source_id = %s ORDER BY (g.predicate = 'mentions'), g.id""", (sid,)).fetchall()
    d["alerts"] = conn.execute(f"""
        SELECT a.id, a.rule, a.severity, coalesce(a.title, a.summary) AS title, a.happened_from
        FROM approved_changes a WHERE %s = ANY(a.source_ids) AND {NOT_SUPERSEDED}
        ORDER BY a.happened_from DESC LIMIT 30""", (sid,)).fetchall()
    d["tech_signals"] = conn.execute(f"""SELECT {TECH_COLS} FROM approved_tech_signals WHERE source_id = %s
                                         ORDER BY event_date NULLS LAST, id""", (sid,)).fetchall()
    d["geo_signals"] = conn.execute(f"""SELECT {GEO_COLS} FROM approved_geo_signals WHERE source_id = %s
                                        ORDER BY event_date NULLS LAST, id""", (sid,)).fetchall()
    return d


# ------------------------------------------------------------------ knowledge graph (agent/agent/graph.py)
# Bubbles = entities, lines = relations. Every line carries its quote, source link, three dates and the
# verifier's verdict. Only verified lines from approved sources are returned (approved_relations).
# graph_lines = approved_relations with both ends mapped through the resolver's merges (canonical_entity).
EDGE_SQL = """
    SELECT r.id, r.subject_cid AS source, r.object_cid AS target, r.predicate, r.detail, r.quote, r.origin,
           r.verdict, r.verdict_reason, r.verifier_model, r.happened_at, r.published_at, r.learned_at,
           r.chunk_id, r.change_id, s.publisher, s.url, s.title
    FROM graph_lines r LEFT JOIN approved_sources s ON s.id = r.source_id"""
LINES_SQL = "(SELECT count(*) FROM graph_lines g WHERE e.id IN (g.subject_cid, g.object_cid))"


def _edge(row: dict) -> dict:
    pub = row.pop("publisher")
    url, title = row.pop("url"), row.pop("title")
    row["citation"] = {"publisher": pub or "Elia", "url": url, "title": title,
                       "label": f"{pub or 'Elia'}" + (f": {title}" if title else "")
                                + (f" · published {row['published_at']:%d %b %Y}" if row["published_at"] else "")}
    return row


def _as_of(sql: str, as_of: str | None) -> tuple[str, dict]:
    return (f"SELECT * FROM ({sql}) e WHERE (%(as_of)s::timestamptz IS NULL OR e.learned_at <= %(as_of)s)",
            {"as_of": as_of})


@app.get("/graph/entities", tags=["graph"], summary="Find bubbles by name or other name (alias)")
def graph_entities(search: str | None = None, kind: str | None = None, include_empty: bool = False,
                   limit: int = 50, user=Depends(require("read")), conn=Depends(db)):
    """Current bubbles only (merged ones are shown as the bubble they went into). By default only bubbles
    with at least one verified line; include_empty=true also lists names from rejected lines."""
    # Lines are counted ONCE for all entities (graph_lines is a view that resolves merges per row): counting
    # per entity re-ran it 1,000+ times and took ~40 s, so the wiki's Entities tab timed out.
    return conn.execute("""
        WITH n AS (SELECT cid, count(*) AS lines
                   FROM (SELECT g.id, unnest(ARRAY[g.subject_cid, g.object_cid]) AS cid FROM graph_lines g) u
                   GROUP BY cid)
        SELECT * FROM (
          SELECT e.id, e.kind, e.name, e.country, e.description, coalesce(n.lines, 0) AS lines
          FROM entities e LEFT JOIN n ON n.cid = e.id
          WHERE canonical_entity(e.id) = e.id
            AND (%(k)s::text IS NULL OR e.kind = %(k)s)
            AND (%(q)s::text IS NULL OR e.name ILIKE '%%' || %(q)s || '%%'
                 OR EXISTS (SELECT 1 FROM entity_aliases a WHERE canonical_entity(a.entity_id) = e.id
                            AND a.alias ILIKE '%%' || %(q)s || '%%'))) x
        WHERE %(empty)s OR x.lines > 0
        ORDER BY lines DESC, name LIMIT %(lim)s""",
        {"k": kind, "q": search, "empty": include_empty, "lim": min(limit, 500)}).fetchall()


@app.get("/graph/entity/{eid}", tags=["graph"], summary="One bubble: other names, every verified line, rejected count")
def graph_entity(eid: int, as_of: str | None = None, user=Depends(require("read")), conn=Depends(db)):
    asked = eid
    eid = conn.execute("SELECT canonical_entity(%s) AS c", (eid,)).fetchone()["c"]   # merged -> its bubble
    e = conn.execute("SELECT id, kind, name, country, description, created_by FROM entities WHERE id = %s",
                     (eid,)).fetchone()
    if not e:
        raise HTTPException(404, "No such entity")
    e["merged_from_request"] = asked if asked != eid else None
    e["alert"] = _event_alerts(conn, [eid]).get(eid) if e["kind"] == "event" else None
    e["aliases"] = sorted({r["alias"] for r in conn.execute(
        "SELECT alias FROM entity_aliases WHERE canonical_entity(entity_id) = %s", (eid,))})
    e["merges"] = conn.execute("""SELECT m.id, m.at, m.actor, f.name AS merged, m.method, m.score, m.reason
                                  FROM active_merges m JOIN entities f ON f.id = m.from_id
                                  WHERE canonical_entity(m.into_id) = %s ORDER BY m.id""", (eid,)).fetchall()
    sql, p = _as_of(EDGE_SQL + " WHERE %(eid)s IN (r.subject_cid, r.object_cid)", as_of)
    edges = [_edge(r) for r in conn.execute(sql, {**p, "eid": eid}).fetchall()]
    ids = {x for r in edges for x in (r["source"], r["target"])} | {eid}
    e["neighbours"] = conn.execute("SELECT id, kind, name FROM entities WHERE id = ANY(%s)", (list(ids),)).fetchall()
    e["lines"] = edges
    e["rejected_lines"] = conn.execute("""SELECT count(*) AS n FROM relations
                                          WHERE %s IN (canonical_entity(subject_id), canonical_entity(object_id))
                                            AND verdict NOT IN ('supported', 'by_code')""", (eid,)).fetchone()["n"]
    return e


def _event_alerts(conn, ids: list[int]) -> dict[int, dict]:
    """For event bubbles: the alert they stand for, at its CURRENT version (a correction replaces the original)."""
    if not ids:
        return {}
    rows = conn.execute("""
        WITH RECURSIVE link AS (
            SELECT DISTINCT e AS entity, g.change_id AS cid FROM graph_lines g,
                   unnest(ARRAY[g.subject_cid, g.object_cid]) e
            WHERE g.change_id IS NOT NULL AND e = ANY(%(ids)s)),
        chain AS (SELECT entity, cid, 0 AS n FROM link
                  UNION ALL SELECT chain.entity, c.id, chain.n + 1 FROM changes c JOIN chain ON c.supersedes = chain.cid
                  WHERE chain.n < 20)
        SELECT DISTINCT ON (chain.entity) chain.entity, a.id, a.rule, a.severity, a.new_value, a.unit,
               a.happened_from, a.happened_to, a.supersedes IS NOT NULL AS corrected
        FROM chain JOIN approved_changes a ON a.id = chain.cid
        ORDER BY chain.entity, chain.n DESC""", {"ids": ids}).fetchall()
    return {r.pop("entity"): r for r in rows}


@app.get("/graph/neighbourhood", tags=["graph"],
         summary="The bubbles and lines around one bubble (what a graph viewer loads)")
def graph_neighbourhood(entity: str, depth: int = 1, as_of: str | None = None, products: str | None = None,
                        limit: int = 400, user=Depends(require("read")), conn=Depends(db)):
    """entity: id or name/alias. depth 1-3. as_of: only lines known by then (learned_at).
    products: comma list (aFRR,mFRR,...): keep lines that touch a bubble linked to one of those products."""
    if entity.isdigit():
        start = conn.execute("SELECT canonical_entity(id) AS id FROM entities WHERE id = %s", (int(entity),)).fetchone()
    else:
        start = conn.execute("""SELECT canonical_entity(e.id) AS id FROM entities e
                                LEFT JOIN entity_aliases a ON a.entity_id = e.id
                                WHERE lower(e.name) = lower(%(q)s) OR lower(a.alias) = lower(%(q)s)
                                ORDER BY e.id LIMIT 1""", {"q": entity}).fetchone()
    if not start:
        raise HTTPException(404, f"No entity '{entity}'. Try GET /graph/entities?search=...")
    sql, p = _as_of(EDGE_SQL, as_of)
    all_edges = [_edge(r) for r in conn.execute(sql, p).fetchall()]
    frontier, seen, edges = {start["id"]}, {start["id"]}, {}
    for _ in range(max(1, min(depth, 3))):
        nxt = set()
        for r in all_edges:
            if r["source"] in frontier or r["target"] in frontier:
                edges[r["id"]] = r
                nxt |= {r["source"], r["target"]} - seen
        seen |= nxt
        frontier = nxt
    if products:
        wanted = {p.strip().lower() for p in products.split(",") if p.strip()}
        pids = {r["id"] for r in conn.execute("SELECT id FROM entities WHERE kind = 'product' AND lower(name) = ANY(%s)",
                                              (list(wanted),))}
        linked = pids | {r["source"] for r in all_edges if r["predicate"] == "about_product" and r["target"] in pids}
        edges = {k: r for k, r in edges.items() if r["source"] in linked or r["target"] in linked}
        seen = {start["id"]} | {x for r in edges.values() for x in (r["source"], r["target"])}
    edges = dict(list(edges.items())[:limit])
    nodes = conn.execute("""SELECT e.id, e.kind, e.name, e.country,
                                   (SELECT count(*) FROM graph_lines g WHERE e.id IN (g.subject_cid, g.object_cid)) AS lines
                            FROM entities e WHERE id = ANY(%s)""", (list(seen),)).fetchall()
    alerts = _event_alerts(conn, [n["id"] for n in nodes if n["kind"] == "event"])
    for n in nodes:
        n["alert"] = alerts.get(n["id"])
    return {"center": start["id"], "depth": depth, "as_of": as_of, "nodes": nodes, "edges": list(edges.values())}


MAP_MIN_SHARED_DOCS = 2      # two entities named together in fewer documents than this are not linked on the map
MAP_FAMILIES = {"technology", "geopolitics"}  # parents that are families, not subjects: their children stay separate clusters


def _junk_entity(name: str) -> bool:
    """Extractor leftovers that are not companies or rules (e-mail addresses, bare links)."""
    n = name.strip().lower()
    return "@" in n or n.startswith(("http://", "https://", "www."))


def _graph_index(conn):
    """All verified lines, the entities they touch, and the topics of the documents they came from."""
    edges = [_edge(r) for r in conn.execute(EDGE_SQL + " ORDER BY r.id").fetchall()]
    ids = list({x for e in edges for x in (e["source"], e["target"])})
    ents = {r["id"]: r for r in conn.execute(
        "SELECT id, kind, name, country, description FROM entities WHERE id = ANY(%s)", (ids,)).fetchall()}
    src = {r["id"]: r["source_id"] for r in conn.execute(
        "SELECT id, source_id FROM graph_lines WHERE source_id IS NOT NULL").fetchall()}
    parent = {r["key"]: r["key"] if not r["parent"] or r["parent"] in MAP_FAMILIES else r["parent"]
              for r in conn.execute("SELECT key, parent FROM topics")}
    doc_topics: dict[int, set[str]] = {}
    for r in conn.execute("SELECT DISTINCT source_id, topic_key FROM approved_document_topics WHERE topic_key IS NOT NULL"):
        doc_topics.setdefault(r["source_id"], set()).add(parent.get(r["topic_key"], r["topic_key"]))
    for e in edges:
        e["source_id"] = src.get(e["id"])
    return edges, ents, doc_topics


@app.get("/graph/map", tags=["graph"],
         summary="The whole graph as topic clusters: entities (not documents) with their topics, and the links worth drawing")
def graph_map(user=Depends(require("read")), conn=Depends(db)):
    """Documents are folded away: they become the evidence of links, not bubbles. An entity's topics are the topics
    of the documents its verified lines came from (child topics rolled up to their parent); its cluster is the most
    frequent one. Links: every direct verified line between two entities (kind 'fact'), plus pairs named together in
    at least MAP_MIN_SHARED_DOCS documents (kind 'shared_documents'). No model is used."""
    edges, ents, doc_topics = _graph_index(conn)
    is_doc = lambda i: ents.get(i, {}).get("kind") == "document"
    keep = {i for i, e in ents.items() if e["kind"] != "document" and not _junk_entity(e["name"])}

    weights: dict[int, dict[str, int]] = {}
    latest: dict[int, object] = {}
    lines: dict[int, int] = {}
    doc_members: dict[int, set[int]] = {}
    links: dict[tuple[int, int], dict] = {}
    for e in edges:
        a, b = e["source"], e["target"]
        when = e["happened_at"] or e["published_at"]
        for x in (a, b):
            if x in keep:
                lines[x] = lines.get(x, 0) + 1
                for t in doc_topics.get(e["source_id"], ()):
                    weights.setdefault(x, {}).setdefault(t, 0)
                    weights[x][t] += 1
                if when and (latest.get(x) is None or when > latest[x]):
                    latest[x] = when
        if a in keep and b in keep and a != b:
            k = (min(a, b), max(a, b))
            l = links.setdefault(k, {"source": k[0], "target": k[1], "kind": "fact", "weight": 0, "predicates": [],
                                     "documents": 0, "latest": None})
            l["weight"] += 1
            if e["predicate"] not in l["predicates"]:
                l["predicates"].append(e["predicate"])
            if when and (l["latest"] is None or when > l["latest"]):
                l["latest"] = when
        elif is_doc(a) != is_doc(b):
            d, x = (a, b) if is_doc(a) else (b, a)
            if x in keep:
                doc_members.setdefault(d, set()).add(x)

    shared: dict[tuple[int, int], int] = {}
    for members in doc_members.values():
        ms = sorted(members)
        if len(ms) > 40:          # a long annual report names everyone: it says nothing about any one pair
            continue
        for i, x in enumerate(ms):
            for y in ms[i + 1:]:
                shared[(x, y)] = shared.get((x, y), 0) + 1
    for k, n in shared.items():
        if k in links:
            links[k]["documents"] = n
        elif n >= MAP_MIN_SHARED_DOCS:
            links[k] = {"source": k[0], "target": k[1], "kind": "shared_documents", "weight": n, "predicates": [],
                        "documents": n, "latest": None}

    names = {r["key"]: r["name"] for r in conn.execute("SELECT key, name FROM topics")}
    ranked = {i: [kv for kv in sorted(weights.get(i, {}).items(), key=lambda kv: (-kv[1], kv[0])) if kv[0] != "other"]
              for i in keep}
    topic = {i: r[0][0] for i, r in ranked.items() if r}
    # no subject of its own: take the most common subject of the entities it is linked to (two passes), and say so
    neigh: dict[int, list[int]] = {}
    for l in links.values():
        neigh.setdefault(l["source"], []).append(l["target"])
        neigh.setdefault(l["target"], []).append(l["source"])
    inferred = set()
    for _ in range(2):
        for i in keep - set(topic):
            votes: dict[str, int] = {}
            for j in neigh.get(i, []):
                if j in topic:
                    votes[topic[j]] = votes.get(topic[j], 0) + 1
            if votes:
                topic[i] = max(sorted(votes), key=lambda k: votes[k])
                inferred.add(i)
    nodes, counts = [], {}
    for i in keep:
        t = topic.get(i, "other")
        counts[t] = counts.get(t, 0) + 1
        e = ents[i]
        nodes.append({"id": i, "kind": e["kind"], "name": e["name"], "country": e["country"], "lines": lines.get(i, 0),
                      "topic": t, "topic_inferred": i in inferred,
                      "topics": [{"key": k, "weight": v} for k, v in ranked[i][:4]], "latest": latest.get(i)})
    alerts = _event_alerts(conn, [n["id"] for n in nodes if n["kind"] == "event"])
    for n in nodes:
        n["alert"] = alerts.get(n["id"])
    topics = [{"key": k, "name": names.get(k, k.replace("_", " ").title()), "count": c}
              for k, c in sorted(counts.items(), key=lambda kv: (kv[0] == "other", -kv[1]))]
    return {"topics": topics, "nodes": sorted(nodes, key=lambda n: -n["lines"]), "links": list(links.values()),
            "documents_folded": sum(1 for e in ents.values() if e["kind"] == "document"),
            "rules": {"min_shared_documents": MAP_MIN_SHARED_DOCS, "max_document_size": 40}}


@app.get("/graph/path", tags=["graph"],
         summary="Why two entities are connected: the shortest chain between them and every verified line on it, oldest first")
def graph_path(a: int, b: int, max_hops: int = 4, user=Depends(require("read")), conn=Depends(db)):
    """Breadth-first over every verified line (documents included, so 'both named in the same CREG decision' counts
    as a step). Each hop lists all lines between its two ends, with quote, date and source. `timeline` is the same
    lines in date order: the connected events. No model is used; the Ask screen can tell the story from these."""
    edges, ents, _ = _graph_index(conn)
    canon = {r["id"]: r["c"] for r in conn.execute("SELECT id, canonical_entity(id) AS c FROM entities WHERE id = ANY(%s)",
                                                    ([a, b],)).fetchall()}
    a, b = canon.get(a, a), canon.get(b, b)
    for x in (a, b):
        if x not in ents:
            raise HTTPException(404, f"Entity {x} has no verified lines")
    adj: dict[int, dict[int, list[dict]]] = {}
    for e in edges:
        s, t = e["source"], e["target"]
        if s == t:
            continue
        adj.setdefault(s, {}).setdefault(t, []).append(e)
        adj.setdefault(t, {}).setdefault(s, []).append(e)

    prev, frontier, depth = {a: None}, [a], 0
    while frontier and b not in prev and depth < max(1, min(max_hops, 6)):
        nxt = []
        # prefer stepping through real entities over documents when both reach the next node
        for x in frontier:
            for y in sorted(adj.get(x, {}), key=lambda y: ents[y]["kind"] == "document"):
                if y not in prev:
                    prev[y] = x
                    nxt.append(y)
        frontier, depth = nxt, depth + 1
    node = lambda i: {k: ents[i][k] for k in ("id", "kind", "name", "country")}
    if b not in prev:
        return {"from": node(a), "to": node(b), "found": False, "nodes": [], "hops": [], "timeline": []}
    path = [b]
    while prev[path[-1]] is not None:
        path.append(prev[path[-1]])
    path.reverse()

    hops, seen, timeline = [], set(), []
    for x, y in zip(path, path[1:]):
        ls = sorted(adj[x][y], key=lambda e: (e["happened_at"] or e["published_at"] or e["learned_at"]))
        hops.append({"from": x, "to": y, "lines": ls})
        for e in ls:
            if e["id"] not in seen:
                seen.add(e["id"])
                timeline.append(e)
    # entities linked directly: add the documents that name both, so the story has its context
    if len(path) == 2:
        docs = set(adj.get(a, {})) & set(adj.get(b, {}))
        for d in [d for d in docs if ents[d]["kind"] == "document"][:8]:
            for e in adj[d][a] + adj[d][b]:
                if e["id"] not in seen:
                    seen.add(e["id"])
                    timeline.append(e)
    for e in timeline:
        e["subject"], e["object"] = ents[e["source"]]["name"], ents[e["target"]]["name"]
    timeline.sort(key=lambda e: (e["happened_at"] or e["published_at"] or e["learned_at"]))
    return {"from": node(a), "to": node(b), "found": True, "nodes": [node(i) for i in path], "hops": hops,
            "timeline": timeline}


@app.get("/graph/rejected", tags=["graph"], summary="Audit: lines the quote check or the verifier refused, with reasons")
def graph_rejected(limit: int = 100, user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""
        SELECT r.id, s.name AS subject, r.predicate, o.name AS object, r.detail, r.quote, r.verdict, r.verdict_reason,
               r.chunk_id, r.learned_at
        FROM relations r JOIN entities s ON s.id = r.subject_id JOIN entities o ON o.id = r.object_id
        WHERE r.verdict NOT IN ('supported', 'by_code')
          AND (r.source_id IS NULL OR r.source_id IN (SELECT id FROM approved_sources))
        ORDER BY r.id DESC LIMIT %s""", (min(limit, 500),)).fetchall()


# ------------------------------------------------------------------ resolver (agent/agent/resolver.py)
# Certain duplicates are merged by the resolver agent; uncertain ones wait here for an approver.
# Every decision, merge and undo is a new row (append-only); the database checks the role (app.actor).
@app.get("/graph/resolver/queue", tags=["resolver"], summary="Open review queue: pairs that may be the same thing")
def resolver_queue(user=Depends(require("read")), conn=Depends(db)):
    """Each pair carries `advice` (accept / reject / unsure + why) from the ontology's rules (common/ontology.py):
    code only, $0, and advice only: the database lets only an approver decide."""
    from common.ontology import review_advice
    rows = _resolver_queue_rows(conn)
    for r in rows:
        v, why = review_advice(r["merge_this"]["name"], r["merge_this"]["kind"], r["into_this"]["name"],
                               r["into_this"]["kind"], r["method"])
        r["advice"], r["advice_reason"] = v, why
    return rows


def _resolver_queue_rows(conn):
    return conn.execute("""
        SELECT q.id, q.created_at, q.score, q.method, q.evidence,
               json_build_object('id', ea.id, 'name', ea.name, 'kind', ea.kind) AS merge_this,
               json_build_object('id', eb.id, 'name', eb.name, 'kind', eb.kind) AS into_this,
               s.suggestion AS llm_suggestion, s.reason AS llm_reason, s.model AS llm_model
        FROM resolver_queue q JOIN entities ea ON ea.id = q.entity_a JOIN entities eb ON eb.id = q.entity_b
        LEFT JOIN resolver_suggestions s ON s.proposal_id = q.id ORDER BY q.score DESC, q.id""").fetchall()


@app.post("/graph/resolver/queue/{pid}/{decision}", tags=["resolver"],
          summary="Accept (merge) or reject a queued pair. Approvers only; the reason is required")
def resolver_decide(pid: int, decision: Literal["accept", "reject"], body: ReasonIn,
                    user=Depends(require("approve")), conn=Depends(db)):
    p = conn.execute("SELECT entity_a, entity_b, score FROM resolver_queue WHERE id = %s", (pid,)).fetchone()
    if not p:
        raise HTTPException(404, "Not in the open queue (decided already, or merged another way)")
    with conn.transaction():
        _actor(conn, user["username"], body.reason)
        conn.execute("INSERT INTO resolver_decisions (proposal_id, actor, decision, reason) VALUES (%s,%s,%s,%s)",
                     (pid, user["username"], decision, body.reason))
        if decision == "accept":
            conn.execute("""INSERT INTO entity_merges (actor, action, from_id, into_id, method, score, reason, proposal_id)
                            VALUES (%s, 'merge', %s, %s, 'review', %s, %s, %s)""",
                         (user["username"], p["entity_a"], p["entity_b"], p["score"], body.reason, pid))
    return {"proposal": pid, "decision": decision, "by": user["username"]}


@app.get("/graph/resolver/merges", tags=["resolver"], summary="Merge log: every merge and undo, newest first")
def resolver_merges(limit: int = 100, user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""
        SELECT m.id, m.at, m.actor, m.action, m.from_id, f.name AS from_name, m.into_id, i.name AS into_name,
               m.method, m.score, m.reason, m.undoes, m.proposal_id,
               (m.action = 'merge' AND EXISTS (SELECT 1 FROM active_merges a WHERE a.id = m.id)) AS in_force
        FROM entity_merges m JOIN entities f ON f.id = m.from_id JOIN entities i ON i.id = m.into_id
        ORDER BY m.id DESC LIMIT %s""", (min(limit, 500),)).fetchall()


@app.post("/graph/resolver/merges/{mid}/undo", tags=["resolver"],
          summary="Undo a merge (adds an 'undo' row; the merge row stays as history). Approvers only")
def resolver_undo(mid: int, body: ReasonIn, user=Depends(require("approve")), conn=Depends(db)):
    m = conn.execute("SELECT from_id, into_id FROM active_merges WHERE id = %s", (mid,)).fetchone()
    if not m:
        raise HTTPException(404, "That merge is not in force")
    with conn.transaction():
        _actor(conn, user["username"], body.reason)
        conn.execute("""INSERT INTO entity_merges (actor, action, from_id, into_id, method, reason, undoes)
                        VALUES (%s, 'undo', %s, %s, 'undo', %s, %s)""",
                     (user["username"], m["from_id"], m["into_id"], body.reason, mid))
    return {"undone": mid, "by": user["username"]}


# ------------------------------------------------------------------ channels: Teams, WhatsApp, email, log
class ChatIn(BaseModel):
    channel: Literal["teams", "whatsapp"]
    sender: str = Field(description="WhatsApp number (E.164, e.g. +32470000001) or Teams user id")
    text: str = Field(max_length=1000)


class ChannelTestIn(BaseModel):
    channel: Literal["log", "email", "teams", "whatsapp"]


@app.post("/chat/incoming", tags=["channels"],
          summary="A chat message from Teams/WhatsApp (their webhook or bot calls this). Same verified answer "
                  "as /ask; unknown senders get no data. Needs header X-Chat-Secret")
def chat_incoming(body: ChatIn, x_chat_secret: str = Header(default="")):
    expected = os.environ.get("CHAT_WEBHOOK_SECRET", "")
    if not expected:
        raise HTTPException(503, "Chat webhook is not configured (CHAT_WEBHOOK_SECRET in .env)")
    if not hmac.compare_digest(x_chat_secret.encode(), expected.encode()):
        raise HTTPException(401, "Wrong or missing X-Chat-Secret")
    from agent import chat
    with _llm_conn() as conn:
        return chat.handle(conn, body.channel, body.sender, body.text)


@app.get("/me/channels", tags=["channels"], summary="My linked chat accounts and which channels are set up")
def my_channels(user=Depends(current_user), conn=Depends(db)):
    from common import channels as ch
    url, target = ch._teams_url(user["username"])
    links = conn.execute("""SELECT channel, external_id, linked_by, linked_at, note FROM user_channels
                            WHERE username = %s AND active ORDER BY id""", (user["username"],)).fetchall()
    return {"linked": links, "teams_webhook": target if url else None,
            "whatsapp": "simulated (no real messages are sent)", "email": "stub"}


@app.get("/deliveries", tags=["channels"],
         summary="What was sent to me, on which channel, and what happened (sent / failed / simulated / skipped)")
def deliveries(limit: int = 50, user=Depends(current_user), conn=Depends(db)):
    return conn.execute("""SELECT id, at, channel, kind, status, target, detail, watch_id, change_id, digest_id,
                                  message, payload
                           FROM delivery_log WHERE owner = %s ORDER BY id DESC LIMIT %s""",
                        (user["username"], min(limit, 500))).fetchall()


@app.post("/channels/test", tags=["channels"], summary="Send myself a test message on one channel")
def channel_test(body: ChannelTestIn, user=Depends(current_user), conn=Depends(db)):
    from common import channels as ch
    msg = ch.Message(kind="alert", severity="info", title="Market Radar test message",
                     items=[ch.Item("If you can read this, the channel works.", "✓",
                                    [("Elia Open Data", "https://opendata.elia.be")])],
                     facts=[("For", user["username"]), ("Channel", body.channel)])
    conn.row_factory = psycopg.rows.tuple_row
    try:
        return ch.send(conn, user["username"], body.channel, msg)
    finally:
        conn.row_factory = dict_row


@app.get("/chat/messages", tags=["channels"], summary="Audit: every chat question and reply (admins)")
def chat_messages(limit: int = 100, user=Depends(require("manage_users")), conn=Depends(db)):
    return conn.execute("""SELECT id, at, channel, sender, username, question, reply, status, cost_usd
                           FROM chat_messages ORDER BY id DESC LIMIT %s""", (min(limit, 500),)).fetchall()


# ------------------------------------------------------------------ role starter packs (migration 22)
class OnboardUserIn(BaseModel):
    username: str = Field(description="lowercase login, e.g. rita")
    display_name: str = ""
    pack: str = Field(description="role pack key, see GET /role-packs")
    access: Literal["viewer", "proposer", "approver"] = "viewer"


@app.get("/role-packs", tags=["users"], summary="Job-role starter packs: default watches, digest style, starter questions")
def role_packs(user=Depends(current_user), conn=Depends(db)):
    return conn.execute("""SELECT key, job_title, description, products, regions, watches, digest,
                                  starter_questions, default_channel FROM role_packs ORDER BY key""").fetchall()


@app.get("/me/pack", tags=["users"], summary="My role pack: starter questions to show on day one, digest style")
def my_pack(user=Depends(current_user), conn=Depends(db)):
    row = conn.execute("""SELECT p.key, p.job_title, p.digest, p.starter_questions, p.default_channel
                          FROM app_users u JOIN role_packs p ON p.key = u.role_pack WHERE u.username = %s""",
                       (user["username"],)).fetchone()
    return row or {"key": None, "starter_questions": [], "note": "no role pack yet: an admin can onboard you"}


@app.post("/users/onboard", tags=["users"], status_code=201,
          summary="Create (or update) a user from a role pack, with the pack's watches (admins)")
def onboard_user(body: OnboardUserIn, user=Depends(require("manage_users")), conn=Depends(db)):
    row = conn.execute("SELECT * FROM onboard_user(%s, %s, %s, %s, %s)",
                       (user["username"], body.username, body.display_name, body.pack, body.access)).fetchone()
    delivered = _deliver(conn) if row["watch_ids"] else 0
    return {**row, "pack": body.pack, "alerts_delivered": delivered}


# ------------------------------------------------------------------ company tracking (migration 23)
class CompanyWatchIn(BaseModel):
    name: str | None = None
    min_severity: Literal["info", "notable", "major"] = "notable"
    channel: Literal["feed", "log", "email", "teams", "whatsapp"] = "feed"
    timing: Literal["instant", "daily", "weekly"] = "instant"


STANCE_ORDER = ("supports", "asks_for", "concerned", "opposes", "neutral")


@app.get("/positions/matrix", tags=["companies"],
         summary="Stakeholder matrix: organisation x topic -> stance, from verified positions (each with its exact "
                 "quote and source). Neutral statements are left out unless include_neutral=true. Topics are merged "
                 "to one Topics key per meaning ('Tariffs' and 'Network tariffs' are one column); each position keeps "
                 "its original wording. 'responses' lists who answered which public consultation (no stance inferred)")
def positions_matrix(include_neutral: bool = False, topic: str | None = None,
                     user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute("""
        SELECT id, company_id, company, matrix_topic AS topic, matrix_topic_key AS topic_key, topic AS wording, stance,
               statement, quote, publisher, title, url, published_at, chunk_id, source_id, kind, own_source
        FROM matrix_positions
        WHERE (%(n)s OR stance <> 'neutral')
          AND (%(t)s::text IS NULL OR matrix_topic_key = %(t)s OR matrix_topic ILIKE '%%' || %(t)s || '%%')
        ORDER BY published_at DESC NULLS LAST, id DESC""", {"n": include_neutral, "t": topic}).fetchall()
    responses: dict = {}
    for r in conn.execute("""
            SELECT r.company_id, r.company, t.key AS topic_key, t.name AS topic, r.consultation_id, r.publisher,
                   r.code, r.title, r.url, r.status, r.deadline, r.quote, r.source_id
            FROM approved_consultation_respondents r
            CROSS JOIN LATERAL unnest(CASE WHEN r.topic_keys = '{}' THEN ARRAY['other'] ELSE r.topic_keys END) k
            JOIN topics t ON t.key = k
            WHERE (%(t)s::text IS NULL OR t.key = %(t)s OR t.name ILIKE '%%' || %(t)s || '%%')
            ORDER BY r.deadline DESC NULLS LAST""", {"t": topic}):
        cell = responses.setdefault((r["company_id"] or r["company"], r["topic"]), {   # unlinked: by name, id None
            "company_id": r["company_id"], "company": r["company"], "topic": r["topic"], "topic_key": r["topic_key"],
            "consultations": []})
        cell["consultations"].append({k: r[k] for k in ("consultation_id", "publisher", "code", "title", "url",
                                                        "status", "deadline", "quote", "source_id")})
    cells: dict = {}
    for r in rows:
        cell = cells.setdefault((r["company_id"], r["topic"]), {"company_id": r["company_id"], "company": r["company"],
                                                               "topic": r["topic"], "counts": {}, "positions": []})
        cell["counts"][r["stance"]] = cell["counts"].get(r["stance"], 0) + 1
        cell["positions"].append(r)
    for cell in cells.values():   # the stance said most often; ties go to the most recent statement's stance
        top = max(cell["counts"].values())
        cell["stance"] = next(p["stance"] for p in cell["positions"] if cell["counts"][p["stance"]] == top)
        cell["wordings"] = sorted({p["wording"] for p in cell["positions"] if p["wording"] != cell["topic"]})
    companies = sorted({(c["company_id"], c["company"]) for c in [*cells.values(), *responses.values()]},
                       key=lambda x: (x[0] is None, x[1].lower()))     # organisations in the graph first
    topic_n: dict = {}
    for c in [*cells.values(), *responses.values()]:
        topic_n[c["topic"]] = topic_n.get(c["topic"], 0) + 1
    topics = sorted(topic_n, key=lambda t: (-topic_n[t], t.lower()))
    return {"companies": [{"id": i, "name": n} for i, n in companies], "topics": topics,
            "cells": list(cells.values()), "stances": [s for s in STANCE_ORDER if include_neutral or s != "neutral"],
            "responses": list(responses.values()), "positions": len(rows),
            "note": "Each position was extracted from a document and checked against its exact quote. own_source: "
                    "the organisation's own publication; otherwise reported by the publisher. Topics are merged by "
                    "code to one Topics key; 'wordings' shows the original labels merged into a cell. 'responses': "
                    "the organisation answered that public consultation (the regulator's page lists it); its answer "
                    "is not read, so no stance is shown."}


@app.get("/companies", tags=["companies"],
         summary="Tracked companies and public bodies (never people), with how many verified facts each has")
def companies_list(user=Depends(require("read"))):
    from agent import companies as co
    with _llm_conn() as conn:
        return co.list_companies(conn)


@app.get("/companies/{cid}", tags=["companies"],
         summary="Company profile: other names, verified facts (quote, link, dates), documents, alerts, watchers")
def company_profile(cid: int, user=Depends(require("read"))):
    from agent import companies as co
    with _llm_conn() as conn:
        p = co.profile(conn, cid)
    if not p:
        raise HTTPException(404, "Not a tracked company (see GET /companies)")
    return p


@app.post("/companies/{cid}/watch", tags=["companies"], status_code=201,
          summary="Watch this company: new alerts about it (facts, documents) reach me")
def company_watch(cid: int, body: CompanyWatchIn, user=Depends(current_user), conn=Depends(db)):
    c = conn.execute("SELECT id, name FROM companies WHERE id = %s", (cid,)).fetchone()
    if not c:
        raise HTTPException(404, "Not a tracked company (see GET /companies)")
    wid = conn.execute("""INSERT INTO watches (owner, name, companies, min_severity, channel, timing)
                          VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                       (user["username"], body.name or f"Company: {c['name']}", [cid], body.min_severity,
                        body.channel, body.timing)).fetchone()["id"]
    return {"watch_id": wid, "company": c["name"], "alerts_delivered": _deliver(conn)}


# ------------------------------------------------------------------ company positions + pre-meeting briefings (24)
class CompanyIn(BaseModel):
    name: str = Field(description="the organisation's name (companies only, never people)")
    country: str | None = None
    description: str | None = None


class CompanySourceIn(BaseModel):
    url: str = Field(description="its own news / press / position-paper page or feed")
    kind: Literal["portal", "news", "press", "consultation", "positions"]
    publisher: str | None = None
    dry_run: bool = True


class MeetingBriefIn(BaseModel):
    topic: str | None = Field(default=None, description="the meeting topic, e.g. aFRR, flexibility, network tariffs")


@app.post("/companies", tags=["companies"], status_code=201,
          summary="Add a company to follow (needs 'propose'). Returns its id; then add its pages")
def company_add(body: CompanyIn, user=Depends(current_user), conn=Depends(db)):
    # Companies agent: the resolver first looks for the same organisation under another name ("Fluxys Belgium SA"
    # = "Fluxys Belgium", "ETB" = "Elia Transmission Belgium"). A certain match is used instead of a new bubble;
    # a likely one is returned so the user can check (the resolver's review queue handles it later anyway).
    from agent import resolver
    name, linked, maybe = body.name, None, []
    for r in conn.execute("""SELECT e.id, e.name FROM entities e WHERE e.kind IN ('organisation', 'tso', 'regulator')
                             AND canonical_entity(e.id) = e.id""").fetchall():
        m = resolver.compare(body.name, r["name"])
        if m and m[1] in resolver.AUTO_METHODS:
            linked = {"id": r["id"], "name": r["name"], "method": m[1], "evidence": m[2]}
            name = r["name"]
            break
        if m:
            maybe.append({"id": r["id"], "name": r["name"], "score": m[0], "method": m[1], "evidence": m[2]})
    cid = conn.execute("SELECT add_company(%s, %s, %s, %s) AS id",
                       (user["username"], name, body.country, body.description)).fetchone()["id"]
    return {"id": cid, "name": name, "linked_to": linked,
            "possible_matches": sorted(maybe, key=lambda x: -x["score"])[:5] if not linked else []}


@app.get("/companies/{cid}/sources", tags=["companies"],
         summary="The company's own pages we follow, with their registry status (proposed / approved ...)")
def company_sources(cid: int, user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""SELECT id, registry_id, kind, name, publisher, type, start_url, status, documents,
                                  added_by, at FROM company_source_links WHERE company_id = %s ORDER BY id""",
                        (cid,)).fetchall()


@app.post("/companies/{cid}/sources", tags=["companies"],
          summary="Add one of the company's pages: the onboarding check runs (domain fence, robots.txt, type, "
                  "preview). dry_run=false writes a PROPOSED source tied to the company; someone else approves it")
def company_source_add(cid: int, body: CompanySourceIn, user=Depends(require("onboard")), conn=Depends(db)):
    c = conn.execute("SELECT name FROM companies WHERE id = %s", (cid,)).fetchone()
    if not c:
        raise HTTPException(404, "Not a tracked company (see GET /companies)")
    from collector import company as cc
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cc.link(Namespace(company=c["name"], url=body.url, kind=body.kind, publisher=body.publisher,
                                 name=None, by=user["username"], dry_run=body.dry_run))
    sid = None
    if code == 0 and not body.dry_run:
        r = conn.execute("""SELECT registry_id FROM company_source_links WHERE company_id = %s AND start_url = %s
                            ORDER BY id DESC LIMIT 1""", (cid, body.url)).fetchone()
        sid = r and r["registry_id"]
    return {"ok": code == 0, "dry_run": body.dry_run, "registry_id": sid, "log": out.getvalue().splitlines()}


@app.get("/companies/{cid}/positions", tags=["companies"],
         summary="Verified positions: topic, stance, statement, exact quote, source, dates (newest first). "
                 "group=topic: grouped by Topics key, with the latest stance and whether it changed")
def company_positions(cid: int, topic: str | None = None, group: Literal["topic"] | None = None,
                      user=Depends(require("read"))):
    from agent import positions as po
    with _llm_conn() as conn:
        return po.by_topic(conn, cid) if group == "topic" else po.positions(conn, cid, topic)


@app.get("/companies/{cid}/timeline", tags=["companies"],
         summary="Everything dated about one company, oldest first: verified positions and statements, verified "
                 "facts (fines, decisions ...) and alerts about it; each with its source and dates")
def company_timeline(cid: int, start: str | None = Query(default=None, alias="from"),
                     end: str | None = Query(default=None, alias="to"), user=Depends(require("read")),
                     conn=Depends(db)):
    if not conn.execute("SELECT 1 FROM companies WHERE id = %s", (cid,)).fetchone():
        raise HTTPException(404, "Not a tracked company (see GET /companies)")
    from agent import positions as po
    try:
        with _llm_conn() as c:
            return po.timeline(c, cid, start, end)
    except ValueError:
        raise HTTPException(422, "from / to must be dates like 2026-01-31")


@app.post("/companies/{cid}/briefing", tags=["companies"], status_code=201,
          summary="Pre-meeting briefing for this company and topic (LLM about $0.001; every line sourced)")
def company_briefing(cid: int, body: MeetingBriefIn, user=Depends(require("ask")), conn=Depends(db)):
    c = conn.execute("SELECT name FROM companies WHERE id = %s", (cid,)).fetchone()
    if not c:
        raise HTTPException(404, "Not a tracked company (see GET /companies)")
    from agent import positions as po
    with _llm_conn() as lconn:
        return po.brief(lconn, user["username"], c["name"], body.topic)


@app.get("/meeting-briefs", tags=["companies"], summary="My pre-meeting briefings (newest first)")
def meeting_briefs(user=Depends(current_user), conn=Depends(db)):
    return conn.execute("""SELECT b.id, b.created_at, b.company_id, e.name AS company, b.topic, b.cost_usd
                           FROM meeting_briefs b JOIN entities e ON e.id = b.company_id
                           WHERE b.owner = %s ORDER BY b.id DESC LIMIT 100""", (user["username"],)).fetchall()


@app.get("/meeting-briefs/{bid}", tags=["companies"],
         summary="One briefing: Markdown, sentences (text + sources + verdict) and what the checks removed")
def meeting_brief(bid: int, user=Depends(current_user), conn=Depends(db)):
    b = conn.execute("""SELECT b.*, e.name AS company FROM meeting_briefs b JOIN entities e ON e.id = b.company_id
                        WHERE b.id = %s AND b.owner = %s""", (bid, user["username"])).fetchone()
    if not b:
        raise HTTPException(404, "No such briefing of yours")
    return b


# ------------------------------------------------------------------ agent operations (admins)
# Every agent already leaves a trail, so these endpoints only READ it; nothing new is logged:
#   llm_usage       one row per model call; `question` names the job ("verify ask <run>", "digest watch 1 for ana")
#   verifier_log    the verifier's verdict per sentence (call_id = llm_usage.run_id)
#   collector_runs, changes, delivery_log, eval_runs, source_registry.onboarding_report
# Admins only (manage_users), like /chat/messages: the trail holds every user's questions.
AGENTS = ("onboarding", "collector", "detector", "graph", "positions", "companies", "resolver", "technology",
          "geopolitics", "financial",
          "news", "strategy", "report",
          "ask", "digest", "briefer", "verifier", "evals", "delivery")
LLM_AGENTS = {"graph", "positions", "companies", "resolver", "technology", "geopolitics", "financial", "news", "strategy", "ask", "digest", "briefer", "verifier"}

# Which agent made a model call, from the label it logged. Anchored patterns, so a user question that
# happens to start with "verify" or "positions" stays with the Q&A agent.
AGENT_OF_CALL = r"""CASE
    WHEN question ~ '^verify (ask|digest|trap|graph|position|meeting|topic|technology|geopolitics|financial|news) ' THEN 'verifier'
    WHEN question ~ '^digest watch \d+ for '                         THEN 'digest'
    WHEN question ~ '^graph extract chunk \d+'                       THEN 'graph'
    WHEN question ~ '^resolver suggestions for \d+ pairs'            THEN 'resolver'
    WHEN question ~ '^meeting brief \d+'                             THEN 'briefer'
    WHEN question ~ '^positions \d+ chunk \d+'                       THEN 'positions'
    WHEN question ~ '^positions consult v\d+ \d+'                    THEN 'positions'
    WHEN question ~ '^strategy narrative '                           THEN 'strategy'
    WHEN question ~ '^company types for \d+ names'                   THEN 'companies'
    WHEN question ~ '^technology signals (v\d+ )?doc \d+'          THEN 'technology'
    WHEN question ~ '^geopolitics signals v\d+ doc \d+'            THEN 'geopolitics'
    WHEN question ~ '^financials (v\d+ doc \d+|dry-run )'           THEN 'financial'
    WHEN question ~ '^news v\d+ doc \d+'                             THEN 'news'
    ELSE 'ask' END"""

CHECK_TITLE = {"ask": "Checked an answer", "digest": "Checked a digest", "trap": "Trap test",
               "graph": "Checked extracted facts", "position": "Checked a position",
               "meeting": "Checked a meeting brief", "topic": "Checked dated events",
               "technology": "Checked technology signals", "geopolitics": "Checked geopolitical signals",
               "financial": "Checked financial facts",
               "news": "Checked a news brief"}


def _verdicts(rows) -> dict:
    out = {"supported": 0, "partly": 0, "not_supported": 0, "not_verified": 0}
    for r in rows:
        for k in out:
            out[k] += r.get(k, 0) or 0
    return out


def _verdict_text(v: dict) -> str:
    parts = [f"{v['supported']} supported"]
    if v["partly"]:
        parts.append(f"{v['partly']} partly")
    if v["not_supported"]:
        parts.append(f"{v['not_supported']} not supported")
    if v["not_verified"]:
        parts.append(f"{v['not_verified']} not verified")
    return ", ".join(parts)


def _ev(agent, at, title, outcome="ok", badge=None, detail=None, run_id=None, ref=None,
        cost_usd=0, tokens=0, key=None) -> dict:
    """One action of one agent. outcome drives health: ok | warning | error | neutral."""
    return {"key": key or f"{agent}:{run_id or ''}:{at.isoformat()}", "agent": agent, "at": at, "title": title,
            "detail": detail, "outcome": outcome, "badge": badge, "run_id": run_id, "ref": ref,
            "cost_usd": float(cost_usd or 0), "tokens": int(tokens or 0)}


def _llm_events(conn, since, until) -> list[dict]:
    calls = conn.execute(f"""
        SELECT run_id::text AS run_id, question, {AGENT_OF_CALL} AS agent, min(at) AS at, count(*) AS steps,
               sum(tokens_in + tokens_out) AS tokens, sum(cost_usd) AS cost_usd, string_agg(DISTINCT model, ', ') AS models
        FROM llm_usage WHERE at >= %(since)s AND (%(until)s::timestamptz IS NULL OR at < %(until)s)
        GROUP BY run_id, question""", {"since": since, "until": until}).fetchall()
    if not calls:
        return []
    runs = list({c["run_id"] for c in calls})
    # verdicts of each verifier call, and of the checks made on each answer (verify ask <run_id>)
    vrows = conn.execute("""
        SELECT call_id::text AS call_id, kind, ref,
               count(*) FILTER (WHERE verdict = 'supported')     AS supported,
               count(*) FILTER (WHERE verdict = 'partly')        AS partly,
               count(*) FILTER (WHERE verdict = 'not_supported') AS not_supported,
               count(*) FILTER (WHERE verdict = 'not_verified')  AS not_verified
        FROM verifier_log WHERE call_id::text = ANY(%(r)s) OR (kind = 'ask' AND ref = ANY(%(r)s))
        GROUP BY 1, 2, 3""", {"r": runs}).fetchall()
    by_call = {v["call_id"]: v for v in vrows}
    checks_of: dict[str, list] = {}
    for v in vrows:
        if v["kind"] == "ask":
            checks_of.setdefault(v["ref"], []).append(v)
    # names for "positions 5 chunk 9" / "meeting brief 5"
    ids = {int(m.group(1)) for c in calls if (m := re.match(r"^(?:positions|meeting brief) (\d+)", c["question"] or ""))}
    names = {r["id"]: r["name"] for r in conn.execute(
        "SELECT id, name FROM entities WHERE id = ANY(%s)", (list(ids),))} if ids else {}

    out = []
    for c in calls:
        q, a = c["question"] or "", c["agent"]
        outcome, badge, detail, ref = "ok", None, f"{c['steps']} model call{'s' if c['steps'] != 1 else ''} · {c['models']}", None
        if a == "ask":
            title = q[:160]
            checks = checks_of.get(c["run_id"])
            if checks:
                v = _verdicts(checks)
                detail += f" · verifier: {_verdict_text(v)}"
                removed = v["not_supported"] + v["not_verified"]
                outcome, badge = ("warning", f"{removed} removed") if removed else ("ok", "verified")
            else:
                outcome, badge = "neutral", "not checked"
        elif a == "verifier":
            m = re.match(r"^verify (\w+) ?(.*)$", q)
            kind, vref = (m.group(1), m.group(2)) if m else ("", "")
            shown = vref if kind in ("digest", "trap") else ""   # ask/meeting/position refs say nothing new
            title = CHECK_TITLE.get(kind, "Checked sentences") + (f" · {shown}" if shown else "")
            v = by_call.get(c["run_id"])
            if v:
                v = _verdicts([v])
                detail = f"{_verdict_text(v)} · {c['models']}"
                bad = v["not_supported"] + v["not_verified"]
                if kind == "trap":   # traps are planted errors: catching them is the point
                    outcome, badge = "neutral", f"caught {bad}"
                else:
                    outcome, badge = ("warning", f"{bad} rejected") if bad else ("ok", "all supported")
            else:
                outcome, badge = "neutral", "no verdicts"
            if kind == "ask" and vref:
                ref = {"type": "run", "id": vref}
        elif a == "digest":
            m = re.match(r"^digest watch (\d+) for (\S+)", q)
            title = f"Wrote a digest for {m.group(2)} (watch {m.group(1)})" if m else q
        elif a == "graph":
            title = f"Extracted facts from chunk {q.rsplit(' ', 1)[-1]}"
        elif a == "positions":
            m = re.match(r"^positions (\d+) chunk (\d+)", q)
            title = f"Read positions of {names.get(int(m.group(1)), 'company ' + m.group(1))} (chunk {m.group(2)})" if m else q
        elif a == "briefer":
            m = re.match(r"^meeting brief (\d+)", q)
            title = f"Wrote a meeting brief on {names.get(int(m.group(1)), 'company ' + m.group(1))}" if m else q
        elif a == "resolver":
            title = "Suggested merges for " + q.removeprefix("resolver suggestions for ")
        elif a == "companies":
            title = "Classified " + q.removeprefix("company types for ")
        elif a == "technology":
            title = f"Read technology signals in document {q.rsplit(' ', 1)[-1]}"
        elif a == "geopolitics":
            title = f"Read geopolitical signals in document {q.rsplit(' ', 1)[-1]}"
        elif a == "news":
            title = f"Wrote the brief for news story {q.split(' doc ', 1)[-1]}"
        elif a == "financial":
            title = (f"Read financial facts in document {q.rsplit(' ', 1)[-1]}" if " doc " in q
                     else "Dry run: " + q.removeprefix("financials dry-run "))
        else:
            title = q
        out.append(_ev(a, c["at"], title, outcome, badge, detail, c["run_id"], ref, c["cost_usd"], c["tokens"],
                       key=f"llm:{c['run_id']}:{q[:40]}"))
    return out


def _agent_events(conn, since, until=None, agents: set[str] | None = None) -> list[dict]:
    """Every agent action in [since, until), newest first."""
    want = agents or set(AGENTS)
    p = {"since": since, "until": until}
    win = "%(since)s AND (%(until)s::timestamptz IS NULL OR {col} < %(until)s)"
    out: list[dict] = []
    if want & LLM_AGENTS:
        out += [e for e in _llm_events(conn, since, until) if e["agent"] in want]
    if "collector" in want:
        for r in conn.execute(f"""
                SELECT c.id, c.source_id, s.name, c.started_at, c.finished_at, c.status, c.items_new, c.items_unchanged, c.error
                FROM collector_runs c JOIN source_registry s ON s.id = c.source_id
                WHERE c.started_at >= {win.format(col='c.started_at')}""", p):
            outcome = {"ok": "ok", "refused": "warning", "running": "neutral"}.get(r["status"], "error")
            detail = r["error"] or f"{r['items_new']} new · {r['items_unchanged']} unchanged"
            verb = {"refused": "Refused to collect", "error": "Failed to collect", "running": "Collecting"}.get(r["status"], "Collected")
            out.append(_ev("collector", r["started_at"], f"{verb} {r['name']}", outcome, r["status"], detail,
                           ref={"type": "source", "id": r["source_id"]}, key=f"collector:{r['id']}"))
    if "detector" in want:
        for r in conn.execute(f"""
                SELECT id, rule, severity, summary, publisher, detected_at, supersedes FROM changes
                WHERE detected_at >= {win.format(col='detected_at')}""", p):
            detail = r["rule"].replace("_", " ") + (f" · {r['publisher']}" if r["publisher"] else "") \
                + (f" · corrects #{r['supersedes']}" if r["supersedes"] else "")
            out.append(_ev("detector", r["detected_at"], r["summary"], "ok", r["severity"], detail,
                           ref={"type": "change", "id": r["id"]}, key=f"detector:{r['id']}"))
    if "delivery" in want:
        for r in conn.execute(f"""
                SELECT id, at, channel, owner, kind, status, target, detail FROM delivery_log
                WHERE at >= {win.format(col='at')}""", p):
            outcome = {"sent": "ok", "failed": "error", "error": "error"}.get(r["status"] or "", "neutral")
            title = f"{(r['kind'] or 'message').capitalize()} to {r['owner']} via {r['channel']}"
            out.append(_ev("delivery", r["at"], title, outcome, r["status"] or "logged", r["detail"] or r["target"],
                           key=f"delivery:{r['id']}"))
    if "evals" in want:
        for r in conn.execute(f"""
                SELECT id, at, model, questions, passed, error_rate, cost_usd FROM eval_runs
                WHERE at >= {win.format(col='at')}""", p):
            er = float(r["error_rate"])
            out.append(_ev("evals", r["at"], f"Evaluation: {r['passed']} of {r['questions']} questions passed",
                           "warning" if er > 0.2 else "ok", f"{er:.0%} errors", f"model {r['model']}",
                           cost_usd=r["cost_usd"], ref={"type": "eval", "id": r["id"]}, key=f"evals:{r['id']}"))
    if "report" in want:                 # the Reporting & Recommendation agent ($0): editions and register changes
        for r in conn.execute(f"""SELECT id, created_at, title, stats FROM reports
                                  WHERE created_at >= {win.format(col='created_at')}""", p):
            st = r["stats"] or {}
            out.append(_ev("report", r["created_at"], f"Built {r['title']}", "ok", f"{st.get('cards', 0)} cards",
                           f"{len(st.get('rec_keys') or [])} recommendations · no model",
                           ref={"type": "report", "id": r["id"]}, key=f"report:{r['id']}"))
        for r in conn.execute(f"""SELECT e.id, e.at, e.actor, e.status, e.note, e.recommendation_id
                                  FROM recommendation_events e WHERE e.at >= {win.format(col='e.at')}""", p):
            out.append(_ev("report", r["at"], f"Recommendation #{r['recommendation_id']} marked {r['status']}",
                           "neutral", r["status"], f"by {r['actor']}" + (f": {r['note']}" if r["note"] else ""),
                           ref={"type": "recommendation", "id": r["recommendation_id"]}, key=f"recev:{r['id']}"))
    if "onboarding" in want:
        # Only the latest check of each source is kept (it lives on the registry row).
        for r in conn.execute(f"""
                SELECT id, name, (onboarding_report->>'checked_at')::timestamptz AS at, onboarding_report->>'checked_by' AS by,
                       onboarding_report->>'detected_type' AS type,
                       coalesce(jsonb_array_length(CASE WHEN jsonb_typeof(onboarding_report->'warnings') = 'array'
                                                        THEN onboarding_report->'warnings' END), 0) AS warnings
                FROM source_registry WHERE onboarding_report ? 'checked_at'
                  AND (onboarding_report->>'checked_at')::timestamptz >= {win.format(col="(onboarding_report->>'checked_at')::timestamptz")}""", p):
            n = r["warnings"]
            detail = f"detected {r['type'] or 'unknown type'}" + (f" · asked by {r['by']}" if r["by"] else "")
            out.append(_ev("onboarding", r["at"], f"Checked {r['name']}", "warning" if n else "ok",
                           f"{n} warning{'s' if n != 1 else ''}" if n else "clean", detail,
                           ref={"type": "source", "id": r["id"]}, key=f"onboarding:{r['id']}"))
    out.sort(key=lambda e: e["at"], reverse=True)
    return out


def _last_seen(conn) -> dict:
    """When each agent last did anything, ever (so an idle agent still says when it last ran)."""
    seen = {r["agent"]: r["at"] for r in conn.execute(
        f"SELECT {AGENT_OF_CALL} AS agent, max(at) AS at FROM llm_usage GROUP BY 1")}
    for agent, sql in (("collector", "SELECT max(started_at) FROM collector_runs"),
                       ("detector", "SELECT max(detected_at) FROM changes"),
                       ("delivery", "SELECT max(at) FROM delivery_log"),
                       ("evals", "SELECT max(at) FROM eval_runs"),
                       ("report", "SELECT max(created_at) FROM reports"),
                       ("onboarding", "SELECT max((onboarding_report->>'checked_at')::timestamptz) FROM source_registry")):
        seen[agent] = conn.execute(sql).fetchone()["max"]
    return seen


def _health(evs: list[dict]) -> dict:
    if not evs:
        return {"state": "idle", "label": "Idle"}
    # evs is newest first. An error counts only while it is unresolved: no later non-error action on the same thing
    # (e.g. the same source collected fine again). Errors without a ref stay counted for the whole window.
    seen_ok: set = set()
    errors = 0
    for e in evs:
        ref = e.get("ref")
        rk = (ref.get("type"), ref.get("id")) if isinstance(ref, dict) and ref.get("id") is not None else None
        if e["outcome"] == "error":
            errors += rk is None or rk not in seen_ok
        elif rk is not None and e["outcome"] in ("ok", "warning"):
            seen_ok.add(rk)
    warnings = sum(e["outcome"] == "warning" for e in evs)
    if evs[0]["outcome"] == "error":
        return {"state": "failing", "label": "Last action failed"}
    if errors:
        return {"state": "degraded", "label": f"{errors} error{'s' if errors != 1 else ''}"}
    if warnings / len(evs) > 0.25:
        return {"state": "attention", "label": f"{warnings} of {len(evs)} need a look"}
    return {"state": "healthy", "label": "Healthy"}


def _metrics(agent: str, evs: list[dict], conn, since) -> list[dict]:
    """A few numbers that say how well this agent works, beyond 'how often'."""
    m: list[dict] = []
    if agent == "ask" and evs:
        removed = sum(int(e["badge"].split()[0]) for e in evs if e["badge"] and e["badge"].endswith("removed"))
        m += [{"label": "Answers with a sentence removed", "value": sum(e["outcome"] == "warning" for e in evs), "unit": "count"},
              {"label": "Sentences removed", "value": removed, "unit": "count"},
              {"label": "Average cost per answer", "value": sum(e["cost_usd"] for e in evs) / len(evs), "unit": "usd"}]
    elif agent == "verifier":
        v = conn.execute("""SELECT count(*) AS n, count(*) FILTER (WHERE verdict = 'supported') AS ok,
                                   count(*) FILTER (WHERE verdict IN ('not_supported', 'not_verified')) AS bad
                            FROM verifier_log WHERE at >= %s AND kind <> 'trap'""", (since,)).fetchone()
        m += [{"label": "Sentences judged (excl. traps)", "value": v["n"], "unit": "count"},
              {"label": "Supported", "value": v["ok"] / v["n"] if v["n"] else None, "unit": "pct"},
              {"label": "Rejected", "value": v["bad"], "unit": "count"}]
    elif agent == "collector":
        r = conn.execute("""SELECT coalesce(sum(items_new), 0) AS new, count(*) FILTER (WHERE status = 'refused') AS refused
                            FROM collector_runs WHERE started_at >= %s""", (since,)).fetchone()
        m += [{"label": "New items stored", "value": r["new"], "unit": "count"},
              {"label": "Runs refused (source not approved)", "value": r["refused"], "unit": "count"}]
    elif agent == "detector":
        for sev in ("major", "notable"):
            m.append({"label": f"{sev.capitalize()} changes", "value": sum(e["badge"] == sev for e in evs), "unit": "count"})
    elif agent == "delivery":
        m += [{"label": "Failed", "value": sum(e["outcome"] == "error" for e in evs), "unit": "count"},
              {"label": "Simulated, stub or skipped", "value": sum(e["outcome"] == "neutral" for e in evs), "unit": "count"}]
    elif agent == "report":
        r = conn.execute("""SELECT count(*) FILTER (WHERE supported) AS sup,
                                   count(*) FILTER (WHERE status IN ('accepted', 'in_progress', 'done')) AS acted,
                                   count(*) FILTER (WHERE status = 'dismissed') AS dis FROM recommendation_status""").fetchone()
        m += [{"label": "Recommendations still supported", "value": r["sup"], "unit": "count"},
              {"label": "Acted on (accepted, in progress, done)", "value": r["acted"], "unit": "count"},
              {"label": "Dismissed", "value": r["dis"], "unit": "count"}]
    elif agent == "evals":
        last = conn.execute("SELECT error_rate, model FROM eval_runs ORDER BY id DESC LIMIT 1").fetchone()
        if last:
            m.append({"label": f"Latest error rate ({last['model']})", "value": float(last["error_rate"]), "unit": "pct"})
    return m


@app.get("/agents", tags=["agents"],
         summary="Agent operations (admins): every agent's health, numbers and an activity heatmap for the window")
def agents_overview(days: int = 7, user=Depends(require("manage_users")), conn=Depends(db)):
    days = max(1, min(days, 90))
    now = conn.execute("SELECT now() AS n").fetchone()["n"]
    since = now - timedelta(days=days)
    events = _agent_events(conn, since)
    seen = _last_seen(conn)

    bucket = 3600 if days <= 1 else 4 * 3600 if days <= 7 else 86400
    start = datetime.fromtimestamp(since.timestamp() // bucket * bucket, tz=timezone.utc)
    n = int((now - start).total_seconds() // bucket) + 1
    heat = {a: [[0, 0.0] for _ in range(n)] for a in AGENTS}
    by_agent: dict[str, list] = {a: [] for a in AGENTS}
    for e in events:
        by_agent[e["agent"]].append(e)
        cell = heat[e["agent"]][min(n - 1, int((e["at"] - start).total_seconds() // bucket))]
        cell[0] += 1
        cell[1] += e["cost_usd"]

    agents = []
    for a in AGENTS:
        evs = by_agent[a]
        agents.append({"key": a, "actions": len(evs), "last_at": seen.get(a),
                       "last_title": evs[0]["title"] if evs else None,
                       "cost_usd": sum(e["cost_usd"] for e in evs), "tokens": sum(e["tokens"] for e in evs),
                       "errors": sum(e["outcome"] == "error" for e in evs),
                       "warnings": sum(e["outcome"] == "warning" for e in evs),
                       "health": _health(evs), "metrics": _metrics(a, evs, conn, since)})

    today = conn.execute("SELECT coalesce(sum(cost_usd), 0) AS s FROM llm_usage WHERE at >= date_trunc('day', now())"
                         ).fetchone()["s"]
    v = conn.execute("""SELECT count(*) AS n, count(*) FILTER (WHERE verdict = 'supported') AS ok
                        FROM verifier_log WHERE at >= %s AND kind <> 'trap'""", (since,)).fetchone()
    return {"days": days, "since": since, "now": now, "agents": agents,
            "totals": {"actions": len(events), "cost_usd": sum(e["cost_usd"] for e in events),
                       "today_usd": float(today),
                       "daily_budget_usd": float(os.environ.get("LLM_DAILY_BUDGET_USD", "0.50")),
                       "supported_rate": v["ok"] / v["n"] if v["n"] else None, "sentences_judged": v["n"],
                       "needs_attention": sum(x["health"]["state"] in ("failing", "degraded", "attention") for x in agents)},
            "heat": {"start": start, "bucket_seconds": bucket, "buckets": n, "rows": heat}}


@app.get("/agents/activity", tags=["agents"],
         summary="Agent operations (admins): one timeline of every agent action, newest first; page with ?before=")
def agents_activity(agent: str | None = None, days: int = 7, problems: bool = False, before: str | None = None,
                    limit: int = 50, user=Depends(require("manage_users")), conn=Depends(db)):
    if agent and agent not in AGENTS:
        raise HTTPException(400, f"Unknown agent; one of {', '.join(AGENTS)}")
    days, limit = max(1, min(days, 90)), max(1, min(limit, 200))
    since = conn.execute("SELECT now() - make_interval(days => %s) AS s", (days,)).fetchone()["s"]
    evs = _agent_events(conn, since, before, {agent} if agent else None)
    if problems:
        evs = [e for e in evs if e["outcome"] in ("warning", "error")]
    page = evs[:limit]
    return {"items": page, "total": len(evs), "next_before": page[-1]["at"] if len(evs) > limit else None}


# ------------------------------------------------------------------ agent jobs (admins start agents from the app)
# The API only QUEUES a job by key; scripts/agent_runner.ps1 on the host runs it (migration 49).
# The whitelist is common/agent_jobs.json, shared with the runner: no command ever comes from a request.
def _agent_jobs_catalogue() -> list[dict]:
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.path.dirname(here), os.path.dirname(os.path.dirname(here))):   # /app (container) or the repo
        path = os.path.join(base, "common", "agent_jobs.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return [j for j in json.load(f)["jobs"] if j["agent"] in AGENTS]
    return []


def _job_row(r: dict, cat: dict) -> dict:
    j = cat.get(r["job"], {})
    return {**r, "label": j.get("label", r["job"]), "paid": bool(j.get("paid"))}


class AgentJobIn(BaseModel):
    job: str = Field(description="A key from GET /agents/jobs/catalogue")


@app.get("/agents/jobs/catalogue", tags=["agents"],
         summary="Agent operations (admins): the jobs an admin may start, per agent (a fixed whitelist)")
def agent_jobs_catalogue(user=Depends(require("manage_users"))):
    return {"jobs": [{k: j[k] for k in ("key", "agent", "label", "paid")} | {"command": f"{j['service']} {j['cmd']}"}
                     for j in _agent_jobs_catalogue()]}


@app.get("/agents/jobs", tags=["agents"],
         summary="Agent operations (admins): started jobs, newest first, with their status and last output lines")
def agent_jobs(agent: str | None = None, limit: int = 20, user=Depends(require("manage_users")), conn=Depends(db)):
    if agent and agent not in AGENTS:
        raise HTTPException(400, f"Unknown agent; one of {', '.join(AGENTS)}")
    cat = {j["key"]: j for j in _agent_jobs_catalogue()}
    rows = conn.execute("""SELECT id, job, agent, requested_by, requested_at, status, started_at, finished_at,
                                  exit_code, output FROM agent_jobs
                           WHERE (%(a)s::text IS NULL OR agent = %(a)s) ORDER BY id DESC LIMIT %(n)s""",
                        {"a": agent, "n": max(1, min(limit, 100))}).fetchall()
    # A runner that writes back within a few seconds is listening; without one, queued jobs just wait.
    beat = conn.execute("""SELECT max(greatest(started_at, finished_at)) AS at FROM agent_jobs""").fetchone()["at"]
    return {"items": [_job_row(r, cat) for r in rows], "runner_last_seen": beat}


@app.post("/agents/{agent}/jobs", tags=["agents"], status_code=201,
          summary="Agent operations (admins): queue one whitelisted job; the host runner starts it")
def start_agent_job(agent: str, body: AgentJobIn, user=Depends(require("manage_users")), conn=Depends(db)):
    cat = {j["key"]: j for j in _agent_jobs_catalogue()}
    j = cat.get(body.job)
    if not j or j["agent"] != agent:
        raise HTTPException(400, f"{agent} has no job '{body.job}'")
    busy = conn.execute("SELECT id FROM agent_jobs WHERE job = %s AND status IN ('queued', 'running') LIMIT 1",
                        (body.job,)).fetchone()
    if busy:
        raise HTTPException(409, f"This job is already queued or running (job #{busy['id']})")
    r = conn.execute("""INSERT INTO agent_jobs (job, agent, requested_by) VALUES (%s, %s, %s)
                        RETURNING id, job, agent, requested_by, requested_at, status, started_at, finished_at,
                                  exit_code, output""", (body.job, agent, user["username"])).fetchone()
    return _job_row(r, cat)


@app.post("/agents/jobs/{jid}/cancel", tags=["agents"],
          summary="Agent operations (admins): cancel a job that has not started yet")
def cancel_agent_job(jid: int, user=Depends(require("manage_users")), conn=Depends(db)):
    r = conn.execute("""UPDATE agent_jobs SET status = 'cancelled', finished_at = now()
                        WHERE id = %s AND status = 'queued' RETURNING id""", (jid,)).fetchone()
    if not r:
        raise HTTPException(409, "Only a queued job can be cancelled")
    return {"id": jid, "status": "cancelled"}


@app.get("/agents/runs/{run_id}", tags=["agents"],
         summary="Agent operations (admins): one run step by step: model calls, tokens, cost, verifier verdicts")
def agent_run(run_id: uuid.UUID, user=Depends(require("manage_users")), conn=Depends(db)):
    rid = str(run_id)
    steps = conn.execute(f"""SELECT id, at, model, step, question, tokens_in, tokens_out, cost_usd, {AGENT_OF_CALL} AS agent
                             FROM llm_usage WHERE run_id = %s ORDER BY at, step, id""", (rid,)).fetchall()
    if not steps:
        raise HTTPException(404, "No such run")
    verdicts = conn.execute("""SELECT n, at, kind, ref, sentence, cited, verdict, reason, model, latency_ms
                               FROM verifier_log WHERE call_id = %s ORDER BY n""", (rid,)).fetchall()
    checks: dict[str, dict] = {}
    for r in conn.execute("""SELECT call_id::text AS call_id, at, n, sentence, cited, verdict, reason, model, latency_ms
                             FROM verifier_log WHERE kind = 'ask' AND ref = %s ORDER BY at, n""", (rid,)):
        c = checks.setdefault(r["call_id"], {"run_id": r["call_id"], "at": r["at"], "model": r["model"], "verdicts": []})
        c["verdicts"].append(r)
    parent = None
    if verdicts and verdicts[0]["kind"] == "ask" and verdicts[0]["ref"]:
        p = conn.execute("SELECT question FROM llm_usage WHERE run_id::text = %s LIMIT 1", (verdicts[0]["ref"],)).fetchone()
        if p:
            parent = {"run_id": verdicts[0]["ref"], "question": p["question"]}
    chat = conn.execute("""SELECT id, at, channel, username, status, question FROM chat_messages
                           WHERE run_id = %s ORDER BY id""", (rid,)).fetchall()
    # the same readable title the activity log shows ("Checked a meeting brief", "Wrote a digest for ana …")
    ev = next((e for e in _llm_events(conn, steps[0]["at"], steps[-1]["at"] + timedelta(seconds=1))
               if e["run_id"] == rid), None)
    return {"run_id": rid, "agent": steps[0]["agent"], "label": steps[0]["question"],
            "title": ev["title"] if ev else steps[0]["question"], "outcome": ev["outcome"] if ev else None,
            "started_at": steps[0]["at"], "ended_at": steps[-1]["at"],
            "models": sorted({s["model"] for s in steps}),
            "tokens_in": sum(s["tokens_in"] for s in steps), "tokens_out": sum(s["tokens_out"] for s in steps),
            "cost_usd": sum(s["cost_usd"] for s in steps),
            "steps": steps, "verdicts": verdicts, "checks": list(checks.values()), "parent": parent, "chat": chat}


# ------------------------------------------------------------------ overview (the home screen)
# Everything here is read from approved data: Elia's quarter-hour claims and the change detector's
# current (approved_changes) findings. The takeaways and the validation trail are assembled from those
# rows by code, not written by a model, so every line can be traced to a record.
TICKERS = (("imbalance_price", "Imbalance price"), ("marginal_incremental_price", "Marginal incremental"),
           ("marginal_decremental_price", "Marginal decremental"), ("system_imbalance", "System imbalance"))
PRICE_RULES = ("price_spike", "negative_price", "daily_move")
RANGES = {"24h": 24, "7d": 168, "30d": 720, "90d": 2160}
SEV_RANK = {"major": 3, "notable": 2, "info": 1}


def _series_sql(predicate_param: str) -> str:
    # claims are append-only: a revised value is a new row, so take the latest learned value per quarter-hour
    return f"""SELECT DISTINCT ON (happened_at) happened_at AS t, value_num::float AS v FROM approved_claims
               WHERE subject = 'BE imbalance' AND predicate = {predicate_param} AND value_num IS NOT NULL
                 AND happened_at >= %(start)s AND happened_at < %(end)s
               ORDER BY happened_at, learned_at DESC"""


def _tickers(conn) -> dict:
    out, as_of = [], None
    for pred, label in TICKERS:
        rows = conn.execute("""SELECT DISTINCT ON (happened_at) happened_at AS t, value_num::float AS v, unit FROM approved_claims
                               WHERE subject = 'BE imbalance' AND predicate = %s AND value_num IS NOT NULL
                               ORDER BY happened_at DESC, learned_at DESC LIMIT 2""", (pred,)).fetchall()
        if not rows:
            continue
        last, prev = rows[0], rows[1] if len(rows) > 1 else None
        as_of = max(as_of, last["t"]) if as_of else last["t"]
        out.append({"key": pred, "label": label, "value": last["v"], "unit": last["unit"], "at": last["t"],
                    "previous": prev["v"] if prev else None})
    return {"as_of": as_of, "items": out}


def _rule_params(conn, rule: str) -> dict:
    r = conn.execute("SELECT params FROM change_rules WHERE name = %s", (rule,)).fetchone()
    return r["params"] if r else {}


def _change_stats(conn, c: dict) -> list[dict]:
    """The numbers behind a change, recomputed from the claims it covers."""
    if c["rule"] not in ("price_spike", "negative_price", "imbalance_extreme"):
        return []
    pred = "system_imbalance" if c["rule"] == "imbalance_extreme" else "imbalance_price"
    end = c["happened_to"] or c["happened_from"]
    pts = [r["v"] for r in conn.execute(_series_sql("%(pred)s"), {"pred": pred, "start": c["happened_from"],
                                                                  "end": end + timedelta(minutes=1)})]
    if not pts:
        return []
    b = c.get("baseline") or {}
    if c["rule"] == "price_spike":
        p99, major = b.get("p99"), b.get("major_above", 500)
        return [{"key": "flagged", "label": "Flagged quarter-hours", "value": sum(v > p99 for v in pts) if p99 else len(pts),
                 "unit": None, "hint": f"above the 7-day 99th percentile ({p99:g} €/MWh)" if p99 else None},
                {"key": "above", "label": f"Above {major:g} €/MWh", "value": sum(v > major for v in pts), "unit": None, "hint": None},
                {"key": "max", "label": "Max price", "value": max(pts), "unit": "€/MWh", "hint": None}]
    if c["rule"] == "negative_price":
        return [{"key": "flagged", "label": "Negative quarter-hours", "value": sum(v < 0 for v in pts), "unit": None, "hint": None},
                {"key": "min", "label": "Lowest price", "value": min(pts), "unit": "€/MWh", "hint": None}]
    lim = b.get("abs_above", 300)
    return [{"key": "flagged", "label": f"Quarter-hours beyond ±{lim:g} MW", "value": sum(abs(v) > lim for v in pts), "unit": None, "hint": None},
            {"key": "peak", "label": "Peak imbalance", "value": max(pts, key=abs), "unit": "MW", "hint": None}]


@app.get("/shell", tags=["overview"], summary="What every screen's frame shows: price tickers, badge counts, system health")
def shell(user=Depends(require("read")), conn=Depends(db)):
    unread = conn.execute("SELECT count(*) AS n FROM notifications WHERE owner = %s AND read_at IS NULL",
                          (user["username"],)).fetchone()["n"]
    waiting = conn.execute("SELECT count(*) AS n FROM source_registry WHERE status = 'proposed'").fetchone()["n"]
    pairs = conn.execute("SELECT count(*) AS n FROM resolver_queue").fetchone()["n"]
    # counts only (no questions), so every reader may see them; the detail stays on the admin-only /agents
    now = conn.execute("SELECT now() AS n").fetchone()["n"]
    evs = _agent_events(conn, now - timedelta(hours=24))
    by: dict[str, list] = {}
    for e in evs:
        by.setdefault(e["agent"], []).append(e)
    states = [_health(v)["state"] for v in by.values()]
    failing = sum(s in ("failing", "degraded") for s in states)
    return {"tickers": _tickers(conn), "unread": unread,
            "review": {"sources_waiting": waiting, "resolver_pairs": pairs, "total": waiting + pairs},
            "health": {"state": "degraded" if failing else "healthy", "active_agents": len(by),
                       "agents": len(AGENTS), "failing": failing, "attention": sum(s == "attention" for s in states)}}


@app.get("/overview", tags=["overview"],
         summary="Market overview for Belgium: imbalance price series, alert periods, KPIs, recent alerts, takeaways")
def overview(range: Literal["24h", "7d", "30d", "90d"] = "24h", day: str | None = None,
             user=Depends(require("read")), conn=Depends(db)):
    tick = _tickers(conn)
    hours = RANGES[range]
    if day:
        try:
            end = datetime.fromisoformat(day).replace(tzinfo=timezone.utc) + timedelta(days=1)
        except ValueError:
            raise HTTPException(400, "day must be YYYY-MM-DD")
    else:
        end = (tick["as_of"] or conn.execute("SELECT now() AS n").fetchone()["n"]) + timedelta(minutes=15)
    start = end - timedelta(hours=hours)
    win = {"start": start, "end": end}

    series = conn.execute(_series_sql("'imbalance_price'"), win).fetchall()
    threshold = float(_rule_params(conn, "price_spike").get("major_above", 500))

    changes = conn.execute("""
        SELECT id, rule, severity, subject, predicate, happened_from, happened_to, detected_at, new_value, unit,
               summary, title, publisher, supersedes, correction_reason, baseline, source_ids
        FROM approved_changes
        WHERE happened_from < %(end)s AND coalesce(happened_to, happened_from) >= %(start)s
        ORDER BY happened_from DESC""", win).fetchall()
    prev_n = conn.execute("""SELECT count(*) AS n FROM approved_changes WHERE rule = ANY(%(r)s)
                             AND happened_from < %(start)s AND coalesce(happened_to, happened_from) >= %(pstart)s""",
                          {"r": list(PRICE_RULES), "start": start, "pstart": start - timedelta(hours=hours)}).fetchone()["n"]
    price = [c for c in changes if c["rule"] in PRICE_RULES]
    bands = [{"id": c["id"], "from": c["happened_from"], "to": c["happened_to"] or c["happened_from"],
              "severity": c["severity"], "rule": c["rule"], "value": float(c["new_value"]) if c["new_value"] is not None else None}
             for c in price if c["rule"] != "daily_move"]

    peak = max(series, key=lambda p: p["v"]) if series else None
    peak_band = next((b for b in bands if peak and b["from"] <= peak["t"] <= b["to"]), None)
    publishers = [r["publisher"] for r in conn.execute(
        "SELECT DISTINCT publisher FROM source_registry WHERE status = 'approved' ORDER BY publisher")]
    sev = {s: sum(c["severity"] == s for c in changes) for s in SEVERITIES}

    ranked = sorted(changes, key=lambda c: (SEV_RANK[c["severity"]], c["happened_from"]), reverse=True)
    if not ranked:   # an empty window still shows the latest findings
        ranked = conn.execute("""SELECT id, rule, severity, subject, predicate, happened_from, happened_to, detected_at,
                                        new_value, unit, summary, title, publisher, supersedes, correction_reason
                                 FROM approved_changes ORDER BY happened_from DESC LIMIT 5""").fetchall()
    recent = [{k: c[k] for k in ("id", "rule", "severity", "happened_from", "happened_to", "new_value", "unit",
                                  "summary", "title", "publisher", "supersedes")} for c in ranked[:5]]

    # takeaways: plain sentences from the rows above, each pointing at the change it is about
    take: list[dict] = []
    spikes = sorted([c for c in price if c["rule"] == "price_spike"], key=lambda c: -float(c["new_value"] or 0))
    majors = [c for c in spikes if c["severity"] == "major"]
    if majors:
        vals = " and ".join(f"{float(c['new_value']):g}" for c in majors[:3])
        take.append({"text": f"{len(majors)} major imbalance price spike{'s' if len(majors) > 1 else ''} (peak {vals} €/MWh)",
                     "change_id": majors[0]["id"]})
        flagged = [s["value"] for c in majors[:3] for s in _change_stats(conn, c) if s["key"] == "flagged"]
        if flagged:
            take.append({"text": " and ".join(map(str, flagged)) + " flagged quarter-hours"
                                 + (", respectively" if len(flagged) > 1 else ""), "change_id": majors[0]["id"]})
    elif spikes:
        take.append({"text": f"{len(spikes)} notable price spike{'s' if len(spikes) > 1 else ''}, none above {threshold:g} €/MWh",
                     "change_id": spikes[0]["id"]})
    else:
        take.append({"text": "No imbalance price spikes in this window", "change_id": None})
    for c in price:
        if c["rule"] == "negative_price":
            take.append({"text": f"Negative imbalance price down to {float(c['new_value']):g} €/MWh", "change_id": c["id"]})
            break
    corrected = [c for c in changes if c["supersedes"]]
    if corrected:
        take.append({"text": f"{len(corrected)} alert summar{'ies' if len(corrected) > 1 else 'y'} corrected by a human reviewer",
                     "change_id": corrected[0]["id"]})
    docs = [c for c in changes if c["rule"] in ("new_document", "document_version", "graph_fact")]
    take.append({"text": f"{len(docs)} new document or fact alert{'s' if len(docs) != 1 else ''} from approved sources"
                 if docs else "No new developments from approved document sources", "change_id": docs[0]["id"] if docs else None})
    gi = sorted([c for c in changes if c["rule"] == "gridintel_event"],
                key=lambda c: (SEV_RANK[c["severity"]], c["happened_from"]), reverse=True)
    if gi:   # Grid Intel: day-ahead, load, wind, solar, flows ... in BE and its neighbours
        n_major = sum(c["severity"] == "major" for c in gi)
        take.append({"text": f"{len(gi)} market event{'s' if len(gi) > 1 else ''} from Grid Intel"
                             + (f" ({n_major} major)" if n_major else "") + f", e.g. {gi[0]['title'] or gi[0]['summary']}",
                     "change_id": gi[0]["id"]})
    ga = sorted([c for c in changes if c["rule"] == "gridintel_analysis"], key=lambda c: c["happened_from"], reverse=True)
    if ga:   # Grid Intel's specialist agents: why a rare change happened (model-written, labelled as such)
        take.append({"text": f"{len(ga)} unusual change{'s' if len(ga) > 1 else ''} explained by Grid Intel's agents, "
                             f"e.g. {ga[0]['title'] or ga[0]['summary']}", "change_id": ga[0]["id"]})
    # consultation deadlines are about the future, so they are not limited to the window
    due = conn.execute("""SELECT id, title, summary FROM approved_changes WHERE rule = 'consultation_deadline'
                          AND happened_from >= now() - interval '1 day' ORDER BY happened_from LIMIT 20""").fetchall()
    if due:
        take.append({"text": f"{len(due)} public consultation{'s' if len(due) > 1 else ''} closing soon; next: "
                             f"{(due[0]['summary'] or due[0]['title'] or '').split(': ')[0]}", "change_id": due[0]["id"]})

    now = conn.execute("SELECT now() AS n").fetchone()["n"]
    fresh = bool(tick["as_of"] and now - tick["as_of"] < timedelta(hours=1))   # Elia publishes every quarter-hour
    return {"range": range, "day": day, "start": start, "end": end, "as_of": tick["as_of"], "fresh": fresh, "region": "Belgium",
            "series": series, "threshold": threshold, "bands": bands,
            "kpis": {"peak": {"value": peak["v"], "at": peak["t"], "band": peak_band} if peak else None,
                     "price_events": {"count": len(price), "major": sum(c["severity"] == "major" for c in price),
                                      "previous": prev_n},
                     "sources": {"count": len(publishers), "publishers": publishers},
                     "alerts": {"count": len(changes), **sev}},
            "recent": recent, "takeaways": take, "default_alert": (majors or spikes or ranked or [None])[0]["id"]
            if (majors or spikes or ranked) else None}


# What else was true when an alert happened: published values and other alerts only, never a cause.
CONTEXT_SERIES = (("gi_be_price_da", "Day-ahead price, Belgium"), ("gi_fr_price_da", "Day-ahead price, France"),
                  ("gi_nl_price_da", "Day-ahead price, Netherlands"), ("gi_de_lu_price_da", "Day-ahead price, Germany-Luxembourg"),
                  ("jao_core_netpos_be", "Core net position, Belgium (JAO)"),
                  ("entsoe_be_afrr_price_up", "aFRR price up, Belgium (ENTSO-E, quarter-hour mean)"),
                  ("entsoe_be_afrr_price_down", "aFRR price down, Belgium (ENTSO-E, quarter-hour mean)"),
                  ("entsoe_be_mfrr_price", "mFRR price, Belgium (ENTSO-E)"),
                  ("imbalance_price", "Imbalance price, Belgium (Elia)"),
                  ("gi_be_wind_measured", "Wind generation measured, Belgium (Elia)"),
                  ("gi_be_wind_forecast_da", "Wind forecast day-ahead, Belgium (Elia)"),
                  ("gi_be_load_measured", "Load measured, Belgium (Elia)"))


def _same_time_context(conn, c: dict) -> dict:
    t = c.get("happened_from")
    if not t:
        return {"at": None, "values": [], "outages": [], "alerts": []}
    q = datetime.fromtimestamp(t.timestamp() // 900 * 900, tz=timezone.utc)      # the quarter-hour of the alert
    keys = [k for k, _ in CONTEXT_SERIES if k != c.get("predicate")]
    vals = conn.execute("""
        SELECT DISTINCT ON (predicate) id AS claim_id, source_id, predicate, value_num AS value, unit, happened_at
        FROM approved_claims WHERE predicate = ANY(%(k)s) AND happened_at = %(q)s
        ORDER BY predicate, learned_at DESC, id DESC""", {"k": keys, "q": q}).fetchall()
    label = dict(CONTEXT_SERIES)
    order = {k: i for i, (k, _) in enumerate(CONTEXT_SERIES)}
    values = sorted([{**v, "label": label[v["predicate"]], "value": float(v["value"])} for v in vals],
                    key=lambda v: order[v["predicate"]])
    try:
        outages = conn.execute("""
            SELECT id, asset_name, fuel, bidding_zone, unavailable_mw, planned, starts_at, ends_at, publisher, url, source_id
            FROM current_outages WHERE state <> 'cancelled' AND bidding_zone IN ('BE', 'FR', 'NL')
              AND starts_at <= %(q)s AND (ends_at IS NULL OR ends_at > %(q)s)
            ORDER BY planned, unavailable_mw DESC NULLS LAST LIMIT 6""", {"q": q}).fetchall()
    except psycopg.Error:
        conn.rollback()
        outages = []
    alerts = conn.execute("""
        SELECT id, rule, severity, happened_from, title, summary FROM approved_changes
        WHERE id <> %(id)s AND rule <> %(rule)s AND happened_from::date = %(d)s::date
          AND rule NOT IN ('consultation_deadline', 'consultation_open')
        ORDER BY CASE severity WHEN 'major' THEN 0 WHEN 'notable' THEN 1 ELSE 2 END, happened_from LIMIT 6""",
                          {"id": c["id"], "rule": c["rule"], "d": q}).fetchall()
    return {"at": q, "values": values, "outages": outages, "alerts": alerts,
            "note": "What else was true in the same quarter-hour (values) and on the same UTC day (alerts), from "
                    "approved sources. Context, not a cause: nothing here says why the alert happened."}


@app.get("/changes/{cid}/panel", tags=["overview"],
         summary="One change for the detail panel: the change, numbers recomputed from its data, validation trail, related")
def change_panel(cid: int, user=Depends(require("read")), conn=Depends(db)):
    c = change_detail(cid, user, conn)
    full = conn.execute("SELECT baseline FROM changes WHERE id = %s", (c["id"],)).fetchone()
    c["baseline"] = full["baseline"] if full else None
    c["stats"] = _change_stats(conn, c)

    # the chain of versions, oldest first: the original detection and each human correction
    chain = conn.execute("""WITH RECURSIVE back AS (SELECT id, supersedes, detected_at, correction_reason, 0 AS n
                                                     FROM changes WHERE id = %s
                              UNION ALL SELECT c.id, c.supersedes, c.detected_at, c.correction_reason, back.n + 1
                              FROM changes c JOIN back ON c.id = back.supersedes WHERE back.n < 20)
                            SELECT * FROM back ORDER BY n DESC""", (c["id"],)).fetchall()
    trail = []
    pub = [s["published_at"] for s in c["sources"] if s["published_at"]]
    got = [s["fetched_at"] for s in c["sources"] if s["fetched_at"]]
    who = c["publisher"] or (c["sources"][0]["publisher"] if c["sources"] else "the source")
    if pub:
        trail.append({"step": f"Published by {who}", "at": min(pub), "by": None, "detail": None})
    if got:
        trail.append({"step": f"Collected from {who} (approved source)", "at": min(got), "by": "Collector", "detail": None})
    for v in chain:
        if v["supersedes"] is None:
            trail.append({"step": "Detected by the change detector", "at": v["detected_at"], "by": "Change detector",
                          "detail": f"rule {c['rule'].replace('_', ' ')}"})
        else:
            m = re.search(r"\(([^,()]+),\s*\d{4}-\d{2}-\d{2}\)\s*$", v["correction_reason"] or "")
            trail.append({"step": "Human correction applied", "at": v["detected_at"], "by": m.group(1) if m else None,
                          "detail": v["correction_reason"]})
    ids = [v["id"] for v in chain]
    sent = conn.execute("""SELECT min(created_at) AS at, count(*) AS n, count(DISTINCT owner) AS people
                           FROM notifications WHERE change_id = ANY(%s)""", (ids,)).fetchone()
    if sent["n"]:
        trail.append({"step": f"Delivered to the feed{'' if sent['people'] == 1 else 's'} of {sent['people']} {'person' if sent['people'] == 1 else 'people'}",
                      "at": sent["at"], "by": "Delivery", "detail": None})
    trail.sort(key=lambda t: t["at"])
    c["trail"] = trail

    end = c["happened_to"] or c["happened_from"]
    # the alert's bubble in the knowledge graph (drawn from its first version)
    g = conn.execute("""SELECT e.id FROM graph_lines g JOIN entities e ON e.id IN (g.subject_cid, g.object_cid)
                        WHERE e.kind = 'event' AND g.change_id = ANY(%s) LIMIT 1""",
                     ([v["id"] for v in chain],)).fetchone()
    c["graph_entity"] = g["id"] if g else None
    c["related"] = conn.execute("""
        SELECT id, rule, severity, happened_from, happened_to, new_value, unit, summary, title FROM approved_changes
        WHERE id <> %(id)s AND happened_from < %(end)s + interval '1 day' AND coalesce(happened_to, happened_from) > %(start)s - interval '1 day'
          AND (subject = %(subject)s OR rule = %(rule)s)
        ORDER BY happened_from DESC LIMIT 6""",
        {"id": c["id"], "start": c["happened_from"], "end": end, "subject": c["subject"], "rule": c["rule"]}).fetchall()
    c["context"] = _same_time_context(conn, c)
    return c


# ------------------------------------------------------------------ Strategic Impact Intelligence (44)
# Read-only views of the latest strategy run (python -m agent strategy run). Facts are the cards (verified by the
# agent that made them); groupings, impact areas, kind / severity / confidence / horizon are inferred by named rules;
# departments are generic TSO functions (assumption); narratives are model text checked against the cards
# (prediction). No money is estimated anywhere.
STRATEGY_AREAS = {"capex_opex": "CAPEX and OPEX", "procurement": "Procurement and supply chain",
                  "regulatory": "Regulatory compliance", "infrastructure": "Infrastructure development",
                  "grid_capacity": "Grid capacity", "project_delivery": "Project delivery", "financing": "Financing",
                  "energy_security": "Energy security"}
STRATEGY_LABELS = {
    "verified": "A fact: an agent found it in an approved source and checked it (quote, number or official dataset).",
    "inferred": "Found by code rules: why cards are grouped, which business areas they touch, risk or opportunity, "
                "severity, confidence and horizon. Each rule is shown. A grouping is not a cause.",
    "assumption": "Departments are generic TSO functions that usually own the area, not Elia's organisation.",
    "prediction": "Model text (why it matters, what could happen next, what to look into), checked: it cites the "
                  "cards it uses, adds no number that is not in them and uses cautious words."}
STRATEGY_SEV = {"high": 0, "medium": 1, "low": 2}
STRATEGY_COLS = """id, run_id, kind, pattern, title, summary, severity, confidence, horizon, score, impact, departments,
    topics, company_ids, links, rationale, first_seen, last_seen, dedup_key, why, next, consider, narrative_model,
    jsonb_array_length(evidence) AS evidence_count"""


def _strategy_run(conn):
    return conn.execute("""SELECT id, started_at, finished_at, cards_read, items, narratives, cost_usd, window_days
                           FROM strategy_runs WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1""").fetchone()


def _strategy_item(r: dict) -> dict:
    r = dict(r)
    r["areas"] = [{"key": k, "name": STRATEGY_AREAS.get(k, k), "rules": v} for k, v in (r.pop("impact") or {}).items()]
    r["status"] = {"facts": "verified", "links": "inferred", "areas": "inferred", "departments": "assumption",
                   "narrative": "prediction" if r.get("why") else None}
    return r


@app.get("/strategy/overview", tags=["strategy"],
         summary="Strategic Impact: the latest run in numbers: risks / opportunities / watch items per business area, "
                 "severity, horizon and the functions concerned, plus what each label (verified / inferred / "
                 "assumption / prediction) means")
def strategy_overview(user=Depends(require("read")), conn=Depends(db)):
    run = _strategy_run(conn)
    if not run:
        return {"run": None, "areas": [], "labels": STRATEGY_LABELS,
                "note": "No strategy run yet: python -m agent strategy run"}
    rows = conn.execute(f"SELECT {STRATEGY_COLS} FROM current_strategy_items ORDER BY score DESC").fetchall()
    areas = []
    for k, name in STRATEGY_AREAS.items():
        its = [r for r in rows if k in (r["impact"] or {})]
        areas.append({"key": k, "name": name, "items": len(its),
                      "risk": sum(r["kind"] == "risk" for r in its),
                      "opportunity": sum(r["kind"] == "opportunity" for r in its),
                      "watch": sum(r["kind"] == "watch" for r in its),
                      "high": sum(r["severity"] == "high" for r in its),
                      "top": [{"id": r["id"], "title": r["title"], "kind": r["kind"], "severity": r["severity"]}
                              for r in its[:3]]})
    count = lambda f, vals: {v: sum(r[f] == v for r in rows) for v in vals}
    depts: dict = {}
    for r in rows:
        for d in r["departments"]:
            depts[d] = depts.get(d, 0) + 1
    return {"run": run, "items": len(rows), "kinds": count("kind", ("risk", "opportunity", "watch")),
            "severity": count("severity", ("high", "medium", "low")),
            "horizons": count("horizon", ("now", "months", "years")),
            "patterns": {p: sum(r["pattern"] == p for r in rows) for p in sorted({r["pattern"] for r in rows})},
            "areas": areas, "departments": dict(sorted(depts.items(), key=lambda x: -x[1])),
            "labels": STRATEGY_LABELS}


@app.get("/strategy/items", tags=["strategy"],
         summary="Risks, opportunities and watch items of the latest run, best first; filter by kind, business area, "
                 "department, horizon or severity")
def strategy_items(kind: Literal["risk", "opportunity", "watch"] | None = None, area: str | None = None,
                   department: str | None = None, horizon: Literal["now", "months", "years"] | None = None,
                   severity: Literal["high", "medium", "low"] | None = None, limit: int = Query(50, le=200),
                   user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute(f"""
        SELECT {STRATEGY_COLS},
               (SELECT jsonb_agg(jsonb_build_object('id', e->>'id', 'category', e->>'category', 'title', e->>'title'))
                FROM (SELECT e FROM jsonb_array_elements(evidence) e LIMIT 3) x) AS lead
        FROM current_strategy_items
        WHERE (%(k)s::text IS NULL OR kind = %(k)s) AND (%(a)s::text IS NULL OR impact ? %(a)s)
          AND (%(d)s::text IS NULL OR %(d)s = ANY(departments)) AND (%(h)s::text IS NULL OR horizon = %(h)s)
          AND (%(s)s::text IS NULL OR severity = %(s)s)
        ORDER BY score DESC, id LIMIT %(n)s""",
                        {"k": kind, "a": area, "d": department, "h": horizon, "s": severity, "n": limit}).fetchall()
    return {"run": _strategy_run(conn), "count": len(rows), "items": [_strategy_item(r) for r in rows],
            "labels": STRATEGY_LABELS}


@app.get("/strategy/items/{iid}", tags=["strategy"],
         summary="One item with all its evidence (the cards and their sources), why the cards were grouped, the rules "
                 "behind kind / severity / confidence / horizon, the checked narrative, verified knowledge-graph facts "
                 "about the organisations involved, and related items")
def strategy_item(iid: int, user=Depends(require("read")), conn=Depends(db)):
    r = conn.execute(f"SELECT {STRATEGY_COLS}, evidence FROM strategy_items i "
                     "LEFT JOIN LATERAL (SELECT why, next, consider, model AS narrative_model FROM strategy_narratives n "
                     "WHERE n.key = i.narrative_key AND n.status = 'checked') n ON true WHERE i.id = %s",
                     (iid,)).fetchone()
    if not r:
        raise HTTPException(404, "No such strategy item")
    item = _strategy_item(r)
    comp = list(r["company_ids"] or [])
    item["organisations"] = conn.execute("SELECT id, name, kind FROM entities WHERE id = ANY(%s)", (comp,)).fetchall()
    # the same organisation may still exist twice (company record and graph bubble, not merged yet): also read the
    # graph facts of same-name entities, so the page shows what the Knowledge Graph knows about it
    comp = comp + [r["id"] for r in conn.execute("""
        SELECT DISTINCT canonical_entity(e.id) AS id FROM entities e
        WHERE lower(e.name) IN (SELECT lower(name) FROM entities WHERE id = ANY(%s)) AND kind <> 'document'""",
        (comp,)).fetchall() if r["id"] not in comp]
    # verified knowledge-graph facts, read from the Knowledge Graph agent's view (ontology direction, MENTIONS left out;
    # 'inferred' co-mentions are never shown as facts here)
    item["graph"] = conn.execute("""
        SELECT r.id, r.relation_type, r.status, sub.id AS subject_id, sub.name AS subject, r.predicate,
               obj.id AS object_id, obj.name AS object, r.quote, coalesce(r.published_at, s.published_at) AS published_at,
               s.publisher, s.url
        FROM kg_relations r
        JOIN entities sub ON sub.id = r.ontology_subject_id JOIN entities obj ON obj.id = r.ontology_object_id
        JOIN approved_sources s ON s.id = r.source_id
        WHERE (r.ontology_subject_id = ANY(%(c)s) OR r.ontology_object_id = ANY(%(c)s))
          AND r.status IN ('confirmed', 'verified') AND r.relation_type <> 'MENTIONS'
          AND sub.kind <> 'document' AND obj.kind <> 'document'
        ORDER BY coalesce(r.published_at, s.published_at) DESC NULLS LAST LIMIT 15""", {"c": comp}).fetchall()         if comp else []
    item["related"] = conn.execute("""
        SELECT id, kind, title, severity FROM current_strategy_items
        WHERE id <> %(id)s AND (topics && %(t)s OR company_ids && %(c)s::bigint[])
        ORDER BY score DESC LIMIT 6""", {"id": iid, "t": r["topics"] or [], "c": comp}).fetchall()
    item["labels"] = STRATEGY_LABELS
    return item


@app.get("/strategy/briefing", tags=["strategy"],
         summary="Executive briefing from the latest run, built by code: headline numbers, top risks and "
                 "opportunities with their checked 'why it matters', what is new since the previous run, the busiest "
                 "business areas and what each function could look into. No new model call")
def strategy_briefing(user=Depends(require("read")), conn=Depends(db)):
    run = _strategy_run(conn)
    if not run:
        return {"run": None, "note": "No strategy run yet: python -m agent strategy run"}
    rows = [_strategy_item(r) for r in conn.execute(
        f"SELECT {STRATEGY_COLS} FROM current_strategy_items ORDER BY score DESC").fetchall()]
    prev = conn.execute("""SELECT id FROM strategy_runs WHERE finished_at IS NOT NULL AND id < %s
                           ORDER BY id DESC LIMIT 1""", (run["id"],)).fetchone()
    prev_keys = {k for (k,) in conn.execute("SELECT dedup_key FROM strategy_items WHERE run_id = %s",
                                             (prev["id"],)).fetchall()} if prev else set()
    pick = lambda k: [{"id": r["id"], "title": r["title"], "severity": r["severity"], "confidence": r["confidence"],
                       "horizon": r["horizon"], "areas": [a["name"] for a in r["areas"]], "why": r["why"],
                       "summary": r["summary"]} for r in rows if r["kind"] == k][:3]
    todo: dict = {}
    for r in rows[:12]:
        for c in r["consider"] or []:
            todo.setdefault(c["department"], []).append({"item_id": r["id"], "item": r["title"], "action": c["action"]})
    areas = sorted(((a["name"], sum(1 for r in rows if a["name"] in [x["name"] for x in r["areas"]]))
                    for a in [{"name": n} for n in STRATEGY_AREAS.values()]), key=lambda x: -x[1])
    return {"run": run, "generated_from": f"{run['cards_read']} verified cards of the last {run['window_days']} days",
            "headline": {"items": len(rows), "risks": sum(r["kind"] == "risk" for r in rows),
                         "opportunities": sum(r["kind"] == "opportunity" for r in rows),
                         "high": sum(r["severity"] == "high" for r in rows),
                         "act_now": sum(r["horizon"] == "now" and r["severity"] == "high" for r in rows)},
            "top_risks": pick("risk"), "top_opportunities": pick("opportunity"),
            "new_since_last_run": [{"id": r["id"], "title": r["title"], "kind": r["kind"]} for r in rows
                                   if prev and r["dedup_key"] not in prev_keys][:8],
            "areas": [{"name": n, "items": k} for n, k in areas if k], "by_department": todo,
            "caveats": ["Facts come from approved public sources; nothing about Elia's internal plans, costs or "
                        "organisation is known or assumed beyond generic TSO functions.",
                        "Groupings show signals that occur together, not causes.",
                        "No financial exposure is estimated.",
                        "'Why it matters' and suggested checks are model text, checked against the cited cards; "
                        "treat them as prompts for expert review."],
            "labels": STRATEGY_LABELS}


# The knowledge graph through the ontology (/kg/*): its own module, registered on this app.
from . import kg_routes  # noqa: E402,F401
from . import report_routes  # noqa: E402,F401   (the Reporting & Recommendation agent: /reports, /recommendations)
from . import persona_routes  # noqa: E402,F401  (personas and personalised workspaces: /personas, /me/profile, /me/workspace)
from . import live_routes  # noqa: E402,F401     (Grid Intel's live balancing data, relayed read-only: /live, /live/catalogue)
from . import meeting_routes  # noqa: E402,F401  (meetings for Key Account Managers, migration 56)
