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
import time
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
                           WHERE active ORDER BY username""").fetchall()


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
                                  updated_at FROM source_registry ORDER BY id""").fetchall()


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
def ask(body: AskIn, user=Depends(require("ask"))):
    from agent.__main__ import Refused, answer
    with _llm_conn() as conn:
        try:
            return answer(conn, body.question)
        except Refused as e:
            raise HTTPException(429 if e.code == 3 else 400, str(e))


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


# ------------------------------------------------------------------ Markets agent (read-only)
@app.get("/markets", tags=["markets"],
         summary="Tracked market series: what is live (Elia), what waits for a source or the ENTSO-E token, "
                 "with the latest day's statistics and flags")
def markets(user=Depends(require("read")), conn=Depends(db)):
    rows = conn.execute("""SELECT key, name, description, provider, dataset, unit, registry_id, status, status_note,
                                  products, topic_key, frequency FROM market_series
                           ORDER BY status = 'active' DESC, provider, key""").fetchall()
    for r in rows:
        if r["frequency"] == "month":       # World Bank Pink Sheet: one value per month
            r["latest"] = conn.execute("""SELECT month, value, change_pct, yoy_pct, min_12m, max_12m
                                          FROM market_monthly_stats WHERE series = %s ORDER BY month DESC LIMIT 1""",
                                       (r["key"],)).fetchone()
        else:
            r["latest"] = conn.execute("""SELECT day, points, min, max, mean, p50, complete FROM market_daily_stats
                                          WHERE series = %s ORDER BY day DESC LIMIT 1""", (r["key"],)).fetchone()
        r["flags_30d"] = conn.execute("""SELECT count(*) AS n FROM current_market_flags
                                         WHERE series = %s AND day >= current_date - 30""", (r["key"],)).fetchone()["n"]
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


# ------------------------------------------------------------------ Intel cards (one format, 4 categories + summary)
@app.get("/intel/cards", tags=["intel"],
         summary="Simple cards in one format: market | regulatory | companies | infrastructure | outages | summary. "
                 "Each has a title, a headline number or trend, short text, sources with dates, a status "
                 "(verified | estimate | unconfirmed) and a ready question for Ask. mine=true: only my watches' topics, "
                 "companies and products")
def intel_cards(category: Literal["market", "regulatory", "companies", "infrastructure", "outages", "summary"]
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
    return conn.execute(f"""
        SELECT * FROM (
          SELECT e.id, e.kind, e.name, e.country, e.description, {LINES_SQL} AS lines
          FROM entities e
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
    return {"center": start["id"], "depth": depth, "as_of": as_of, "nodes": nodes, "edges": list(edges.values())}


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
