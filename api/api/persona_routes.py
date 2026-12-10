"""Personas and personalised workspaces (migration 53, common/personas.json, agent/agent/relevance.py). No model, $0.

  GET  /personas                      the persona registry: personas, metric catalogue (with availability), widget
                                      types, and the option lists used by onboarding
  GET  /personas/{key}                one persona
  GET  /profile/options               onboarding choices from live data: topics, technologies, companies (+ registry)
  GET  /me/profile                    my profile and persona (needs_onboarding=true when I have none yet)
  PUT  /me/profile                    onboard, or change my preferences later; optionally create my persona's alerts
  PUT  /me/profile/widgets            my own widget layout (order, hide, titles); null = back to the persona's layout
  GET  /me/profile/history            my profile changes (append-only log)
  GET  /me/workspace                  my workspace: the widgets to render, suggested questions, briefing templates
                                      and the metrics that are NOT available here (with the reason)
  GET  /workspace/metrics?ids=        deterministic metric values: latest published point, the day's statistics,
                                      freshness and completeness, per catalogue metric id
  GET  /workspace/anomalies?series=   the Markets agent's flags with, for each, the most similar past events of the
                                      same series (same flag, closest value): historical event similarity
  GET  /me/intel                      intelligence events ranked for me, each with the reasons it is relevant
  POST /me/briefing                   a role-specific briefing from one of my persona's templates (structured + Markdown)

Personalisation never changes what a user MAY do: every route keeps the existing permission checks (require("read")),
a profile is only ever written for the logged-in user, and the persona has no say in app_users.role.
Everything shown is public data from approved sources or a labelled demo profile; nothing here reads or controls an
operational system (EMS, SCADA, SharePoint): metrics that would need one are listed as unavailable.
"""
from __future__ import annotations

import datetime as dt
import threading
import time
from typing import Literal

from fastapi import Depends, HTTPException, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from common import personas as reg_mod

from .main import (WatchIn, _actor, _llm_conn, app, consultations_list, create_watch, db, feed, outages_list,
                   require, strategy_items)

UTC = dt.timezone.utc
PROFILE_COLS = ("persona, markets, countries, products, companies, technologies, topics, briefing_frequency, widgets, "
                "onboarded_at, updated_at, is_demo")
# How old the latest point may be before a metric is "late" / "stale", by series frequency (hours).
FRESHNESS = {"quarter_hour": (3, 30), "half_hour": (3, 30), "hour": (6, 48), "four_hour": (30, 72),
             "day": (36, 96), "month": (24 * 45, 24 * 75)}
CARDS_TTL = 300                                   # seconds: building every card takes several seconds
_cards_cache: dict = {"at": 0.0, "cards": None}
_cards_lock = threading.Lock()


def _warm() -> None:
    try:
        _all_cards()
    except Exception:                             # a cold cache is only slower, never wrong
        pass


@app.on_event("startup")
def _warm_cards_on_startup() -> None:
    threading.Thread(target=_warm, daemon=True).start()


def _registry() -> dict:
    try:
        return reg_mod.registry()
    except reg_mod.RegistryError as e:
        raise HTTPException(500, str(e))


def _persona_or_404(key: str) -> dict:
    p = reg_mod.persona(key)
    if not p:
        raise HTTPException(404, f"No persona '{key}' (see GET /personas)")
    return p


def _metric_view(mid: str) -> dict:
    m = reg_mod.metric(mid) or {"id": mid, "label": mid, "availability": "not_connected"}
    return {**m, "availability_text": _registry()["availability"].get(m["availability"], "")}


def _profile(conn, username: str) -> dict | None:
    return conn.execute(f"SELECT {PROFILE_COLS} FROM user_profiles WHERE username = %s", (username,)).fetchone()


def _build_cards() -> list[dict]:
    from agent import cards as intel
    with _llm_conn() as c:
        cards = intel.cards(c, None, 150)
    _cards_cache.update(cards=cards, at=time.time(), refreshing=False)
    return cards


def _refresh_in_background() -> None:
    try:
        _build_cards()
    except Exception:                             # keep serving the previous cards; the next call tries again
        _cards_cache["refreshing"] = False


def _all_cards() -> list[dict]:
    """Every intel card (agent/agent/cards.py); the cards are the same for every user. Built once, then served from
    memory: after CARDS_TTL seconds the old cards are still served while a background thread rebuilds them."""
    if _cards_cache["cards"] is None:
        with _cards_lock:
            if _cards_cache["cards"] is None:
                return _build_cards()
    if time.time() - _cards_cache["at"] > CARDS_TTL and not _cards_cache.get("refreshing"):
        _cards_cache["refreshing"] = True
        threading.Thread(target=_refresh_in_background, daemon=True).start()
    return _cards_cache["cards"]


def _labels(conn) -> dict:
    return {"companies": {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM companies")},
            "topics": {r["key"]: r["name"] for r in conn.execute("SELECT key, name FROM topics")}}


# ------------------------------------------------------------------ registry
@app.get("/personas", tags=["personas"],
         summary="The persona registry: every persona (role, department, responsibilities, default metrics, products, "
                 "data sources, intel categories, widgets, suggested questions, alert preferences, briefing templates), "
                 "the metric catalogue with what is genuinely available, widget types and onboarding options")
def personas_list(user=Depends(require("read"))):
    r = _registry()
    return {"version": r["version"], "note": r["note"], "availability": r["availability"],
            "personas": r["personas"], "metrics": [{"id": k, **v} for k, v in r["metrics"].items()],
            "widgets": [{"type": k, **v} for k, v in r["widgets"].items()], "options": r["options"]}


@app.get("/personas/{key}", tags=["personas"], summary="One persona, with its metrics resolved")
def persona_get(key: str, user=Depends(require("read"))):
    p = _persona_or_404(key)
    return {**p, "metrics": [_metric_view(m) for m in p["default_metrics"]],
            "unavailable": [_metric_view(m) for m in p["unavailable_metrics"]]}


@app.get("/profile/options", tags=["personas"],
         summary="Onboarding choices: personas, markets, countries, products, briefing frequencies (registry) and "
                 "topics, technologies and companies (live data)")
def profile_options(user=Depends(require("read")), conn=Depends(db)):
    r = _registry()
    topics = conn.execute("SELECT key, name, parent FROM topics WHERE key <> 'other' ORDER BY parent NULLS FIRST, name").fetchall()
    companies = conn.execute("""SELECT DISTINCT ON (lower(name)) id, name, kind, country FROM companies
                                ORDER BY lower(name), facts DESC NULLS LAST, id""").fetchall()
    return {"personas": [{k: p[k] for k in ("key", "name", "short", "kind", "priority", "department", "summary",
                                             "source_note", "markets", "countries", "products", "topics",
                                             "technologies") if k in p} for p in r["personas"]],
            "markets": r["options"]["markets"], "countries": r["options"]["countries"],
            "products": r["options"]["products"], "frequencies": r["options"]["frequencies"],
            "topics": [t for t in topics if t["parent"] != "technology" and t["key"] != "technology"],
            "technologies": [t for t in topics if t["parent"] == "technology"],
            "companies": sorted(companies, key=lambda c: c["name"].lower())}


# ------------------------------------------------------------------ my profile
class ProfileIn(BaseModel):
    persona: str = Field(examples=["market_engineer"])
    markets: list[str] = Field(default_factory=list, examples=[["balancing_energy"]])
    countries: list[str] = Field(default_factory=list, examples=[["BE", "NL"]])
    products: list[str] = Field(default_factory=list, examples=[["aFRR", "imbalance"]])
    companies: list[int] = Field(default_factory=list, description="company ids from GET /profile/options")
    technologies: list[str] = Field(default_factory=list, examples=[["storage"]])
    topics: list[str] = Field(default_factory=list, examples=[["balancing", "network_codes"]])
    briefing_frequency: Literal["shift", "daily", "weekly", "off"] = "daily"
    create_alerts: bool = Field(default=False, description="also create my persona's default watch (alerts), once")


class WidgetIn(BaseModel):
    type: str
    title: str | None = Field(default=None, max_length=80)
    params: dict | None = None
    hidden: bool = False


class LayoutIn(BaseModel):
    widgets: list[WidgetIn] | None = Field(description="the full layout in order; null = back to the persona's own")


def _check_profile(conn, body: ProfileIn) -> None:
    _persona_or_404(body.persona)
    for field in ("markets", "countries", "products"):
        bad = set(getattr(body, field)) - reg_mod.option_keys(field)
        if bad:
            raise HTTPException(422, f"Unknown {field}: {', '.join(sorted(bad))} (see GET /profile/options)")
    topics = {r["key"]: r["parent"] for r in conn.execute("SELECT key, parent FROM topics")}
    bad = [t for t in body.topics if t not in topics]
    bad += [t for t in body.technologies if topics.get(t) != "technology"]
    if bad:
        raise HTTPException(422, f"Unknown topic or technology: {', '.join(bad)} (see GET /profile/options)")
    if body.companies:
        known = {r["id"] for r in conn.execute("SELECT id FROM companies WHERE id = ANY(%s)", (body.companies,))}
        missing = sorted(set(body.companies) - known)
        if missing:
            raise HTTPException(422, f"Unknown company id(s): {missing}")
    if len(body.companies) > 100 or len(body.topics) > 50:
        raise HTTPException(422, "Too many choices: at most 100 companies and 50 topics")


@app.get("/me/profile", tags=["personas"], summary="My profile and persona; needs_onboarding=true when I have none")
def my_profile(user=Depends(require("read")), conn=Depends(db)):
    prof = _profile(conn, user["username"])
    return {"username": user["username"], "needs_onboarding": prof is None, "profile": prof,
            "persona": reg_mod.persona(prof["persona"]) if prof else None,
            "note": "Personalisation only: your role and permissions do not change with your persona."}


@app.put("/me/profile", tags=["personas"],
         summary="Onboard or change my preferences: persona, markets, countries, products, companies, technologies, "
                 "topics and briefing frequency (all choices can be changed later). create_alerts=true adds my "
                 "persona's default watch once")
def put_my_profile(body: ProfileIn, user=Depends(require("read")), conn=Depends(db)):
    _check_profile(conn, body)
    me = user["username"]
    with conn.transaction():
        _actor(conn, me, "profile")
        before = _profile(conn, me)
        persona_changed = before is not None and before["persona"] != body.persona
        conn.execute("""
            INSERT INTO user_profiles (username, persona, markets, countries, products, companies, technologies, topics,
                                       briefing_frequency)
            VALUES (%(u)s, %(p)s, %(m)s, %(c)s, %(pr)s, %(co)s, %(t)s, %(tp)s, %(f)s)
            ON CONFLICT (username) DO UPDATE SET persona = EXCLUDED.persona, markets = EXCLUDED.markets,
                countries = EXCLUDED.countries, products = EXCLUDED.products, companies = EXCLUDED.companies,
                technologies = EXCLUDED.technologies, topics = EXCLUDED.topics,
                briefing_frequency = EXCLUDED.briefing_frequency, is_demo = false, updated_at = now(),
                widgets = CASE WHEN %(reset)s THEN NULL ELSE user_profiles.widgets END""",
                     {"u": me, "p": body.persona, "m": body.markets, "c": body.countries, "pr": body.products,
                      "co": body.companies, "t": body.technologies, "tp": body.topics, "f": body.briefing_frequency,
                      "reset": persona_changed})
    alerts = _persona_alerts(conn, user, reg_mod.persona(body.persona)) if body.create_alerts else None
    return {**my_profile(user, conn), "created": before is None, "layout_reset": persona_changed, "alerts": alerts}


def _persona_alerts(conn, user: dict, p: dict) -> dict:
    """The persona's alert preferences as ONE watch through the normal POST /watches path (template, rules that
    exist, severity, channel, timing). Skipped when I already have an active watch of that name."""
    name = f"{p['name']} alerts"
    if conn.execute("SELECT 1 FROM watches WHERE owner = %s AND name = %s AND active",
                    (user["username"], name)).fetchone():
        return {"watch": None, "note": f"You already have '{name}'."}
    a = p["alerts"]
    known = {r["name"] for r in conn.execute("SELECT name FROM change_rules")}
    tpl = a.get("template") if a.get("template") and conn.execute(
        "SELECT 1 FROM watch_templates WHERE key = %s", (a.get("template"),)).fetchone() else None
    body = WatchIn(name=name, template=tpl, rules=[r for r in a.get("rules", []) if r in known],
                   min_severity=a["min_severity"], channel=a.get("channel", "feed"), timing=a["timing"])
    made = create_watch(body, user, conn)
    return {"watch": made["id"], "delivered": made["delivered"], "name": name}


@app.put("/me/profile/widgets", tags=["personas"],
         summary="Save my own widget layout (order, hidden, titles, params) or null to use my persona's layout again")
def put_my_widgets(body: LayoutIn, user=Depends(require("read")), conn=Depends(db)):
    if not _profile(conn, user["username"]):
        raise HTTPException(409, "Choose a persona first (PUT /me/profile)")
    types = _registry()["widgets"]
    layout = None
    if body.widgets is not None:
        if not 1 <= len(body.widgets) <= 30:
            raise HTTPException(422, "A layout has 1 to 30 widgets")
        for w in body.widgets:
            if w.type not in types:
                raise HTTPException(422, f"Unknown widget type '{w.type}'")
            for mid in (w.params or {}).get("metrics", []):
                if (reg_mod.metric(mid) or {}).get("availability") != "published":
                    raise HTTPException(422, f"'{mid}' is not a published metric, so it cannot be shown as data")
        layout = [w.model_dump(exclude_none=True) for w in body.widgets]
    with conn.transaction():
        _actor(conn, user["username"], "layout")
        conn.execute("UPDATE user_profiles SET widgets = %s, updated_at = now() WHERE username = %s",
                     (Jsonb(layout) if layout is not None else None, user["username"]))
    return my_workspace(user, conn)


@app.get("/me/profile/history", tags=["personas"], summary="My profile changes, newest first (append-only)")
def my_profile_history(limit: int = 20, user=Depends(require("read")), conn=Depends(db)):
    return conn.execute("""SELECT id, at, by_user, action, before->>'persona' AS persona_before,
                                  after->>'persona' AS persona_after
                           FROM user_profile_log WHERE username = %s ORDER BY id DESC LIMIT %s""",
                        (user["username"], max(1, min(limit, 200)))).fetchall()


# ------------------------------------------------------------------ the workspace
@app.get("/me/workspace", tags=["personas"],
         summary="My workspace: the widgets to render (my layout or my persona's), suggested questions, briefing "
                 "templates, and the metrics that are not available here with the reason")
def my_workspace(user=Depends(require("read")), conn=Depends(db)):
    prof = _profile(conn, user["username"])
    if not prof:
        return {"needs_onboarding": True, "persona": None, "profile": None, "widgets": []}
    p = reg_mod.persona(prof["persona"])
    if not p:
        return {"needs_onboarding": True, "persona": None, "profile": prof, "widgets": [],
                "note": f"Your persona '{prof['persona']}' is no longer in the registry: choose one again."}
    types = _registry()["widgets"]
    layout = prof["widgets"] if prof["widgets"] is not None else p["widgets"]
    widgets = [{"id": f"w{i}", "type": w["type"], "title": w.get("title") or types[w["type"]]["title"],
                "description": types[w["type"]]["description"], "params": w.get("params") or {},
                "hidden": bool(w.get("hidden"))}
               for i, w in enumerate(layout) if w.get("type") in types]
    return {"needs_onboarding": False, "persona": p, "profile": prof, "customised": prof["widgets"] is not None,
            "widgets": widgets, "suggested_questions": p["suggested_questions"], "briefings": p["briefings"],
            "unavailable": [_metric_view(m) for m in p["unavailable_metrics"]],
            "note": "Public data from approved sources only. Internal EMS / SCADA values are not available here."}


def _freshness(latest: dt.datetime | None, frequency: str | None, now: dt.datetime) -> dict:
    if latest is None:
        return {"state": "no_data", "age_hours": None, "text": "No published value yet"}
    age = (now - latest).total_seconds() / 3600
    fresh, late = FRESHNESS.get(frequency or "", (6, 48))
    state = "fresh" if age <= fresh else "late" if age <= late else "stale"
    when = f"{age * 60:.0f} min" if age < 1 else f"{age:.0f} h" if age < 48 else f"{age / 24:.0f} days"
    return {"state": state, "age_hours": round(age, 2), "text": f"Latest point {when} ago",
            "expected": f"fresh within {fresh} h for {frequency or 'this'} data"}


def metric_values(conn, ids: list[str], now: dt.datetime | None = None) -> list[dict]:
    """Deterministic values for catalogue metrics (also used by briefings). Unpublished metrics come back with
    their availability and no value."""
    now = now or dt.datetime.now(UTC)
    views = [_metric_view(i) for i in ids]
    keys = [v["series"] for v in views if v.get("availability") == "published" and v.get("series")]
    series = {r["key"]: r for r in conn.execute("""
        SELECT m.key, m.name, m.unit, m.status, m.status_note, m.frequency, m.provider,
               l.happened_at AS latest_at, l.value_num AS latest_value, l.id AS latest_claim_id,
               l.source_id AS latest_source_id
        FROM market_series m
        LEFT JOIN LATERAL (SELECT c.id, c.happened_at, c.value_num, c.source_id FROM approved_claims c
                           WHERE m.status = 'active' AND c.predicate = m.predicate AND c.value_num IS NOT NULL
                             AND c.happened_at <= now() + interval '15 minutes'
                           ORDER BY c.happened_at DESC, c.learned_at DESC LIMIT 1) l ON true
        WHERE m.key = ANY(%s)""", (keys,)).fetchall()} if keys else {}
    days = {}
    if keys:
        for r in conn.execute("""
                SELECT DISTINCT ON (series) series, day, points, complete, min, max, mean, p50, min_at, max_at
                FROM market_daily_stats WHERE series = ANY(%s) AND day >= current_date - 7 AND day <= current_date
                ORDER BY series, day DESC""", (keys,)).fetchall():
            days[r.pop("series")] = r
    out = []
    for v in views:
        s = series.get(v.get("series") or "")
        if v.get("availability") != "published":
            out.append({**v, "value": None, "freshness": None, "day": None})
            continue
        if not s or s["status"] != "active":
            out.append({**v, "value": None, "day": None, "status": s["status"] if s else "missing",
                        "freshness": {"state": "no_data", "age_hours": None,
                                      "text": (s or {}).get("status_note") or "Series not active in market-radar"}})
            continue
        d = days.get(s["key"])
        out.append({**v, "status": "active", "frequency": s["frequency"], "provider": s["provider"],
                    "value": float(s["latest_value"]) if s["latest_value"] is not None else None,
                    "at": s["latest_at"], "claim_id": s["latest_claim_id"], "source_id": s["latest_source_id"],
                    "day": d, "freshness": _freshness(s["latest_at"], s["frequency"], now),
                    "quality": {"complete_day": bool(d and d["complete"]), "points": d["points"] if d else 0}})
    return out


# aFRR / mFRR capacity auctions (collector/collector/capacity.py, source 105): per Brussels day, the upward capacity
# cost of each product, the average awarded price, and the what-if estimate of one joint merit order
CAPACITY = {"afrr_cost": "elia_be_afrr_cap_up_cost", "mfrr_cost": "elia_be_mfrr_cap_up_cost",
            "afrr_price": "elia_be_afrr_cap_up_price_avg", "mfrr_price": "elia_be_mfrr_cap_up_price_avg",
            "separate_est": "elia_be_frr_cap_up_cost_separate_est", "joint_est": "elia_be_frr_cap_up_cost_joint_est"}


@app.get("/workspace/capacity", tags=["personas"],
         summary="Upward aFRR and mFRR capacity per Brussels day: cost and average awarded price per product, and "
                 "the what-if estimate of one joint auction (labelled an estimate, an upper bound on the saving)")
def workspace_capacity(days: int = Query(30, ge=7, le=120), user=Depends(require("read")), conn=Depends(db)):
    keys = list(CAPACITY.values())
    rows = conn.execute("""
        SELECT (c.happened_at AT TIME ZONE 'Europe/Brussels')::date AS day, m.key,
               sum(c.value_num) AS total, avg(c.value_num) AS mean, count(*) AS blocks, max(c.source_id) AS source_id
        FROM market_series m JOIN approved_claims c ON c.predicate = m.predicate AND c.value_num IS NOT NULL
        WHERE m.key = ANY(%s) AND c.happened_at >= now() - make_interval(days => %s)
        GROUP BY 1, 2 ORDER BY 1""", (keys, days)).fetchall()
    by_day: dict = {}
    for r in rows:
        d = by_day.setdefault(r["day"], {"day": r["day"], "blocks": 0, "source_id": None})
        name = next(k for k, v in CAPACITY.items() if v == r["key"])
        # costs add up over the day's 4-hour blocks; prices are the mean of the blocks' averages
        d[name] = round(float(r["mean"] if name.endswith("price") else r["total"]), 2)
        d["blocks"] = max(d["blocks"], r["blocks"])
        d["source_id"] = d["source_id"] or r["source_id"]
    out = [d for d in by_day.values() if d["blocks"] == 6]          # whole days only (6 blocks of 4 hours)
    tot = {k: round(sum(d.get(k) or 0 for d in out), 2) for k in ("afrr_cost", "mfrr_cost", "separate_est", "joint_est")}
    saving = tot["separate_est"] - tot["joint_est"]
    return {"days": out, "totals": {**tot, "saving_est": round(saving, 2),
                                    "saving_pct": round(100 * saving / tot["separate_est"], 2) if tot["separate_est"] else None},
            "note": "Costs are awarded bids at their own prices (pay-as-bid), upward direction. The joint auction is a "
                    "what-if estimate: one merit order in which aFRR bids may also cover mFRR needs; an upper bound, "
                    "because the anonymous bids cannot show the same MW offered in both auctions.",
            "source": "Elia Open Data ods207 (aFRR) and ods206 (mFRR) capacity bids"}


@app.get("/workspace/metrics", tags=["personas"],
         summary="Latest published value, the latest UTC day's statistics, freshness and completeness for catalogue "
                 "metric ids (comma-separated). Deterministic: values are copied from approved claims, never estimated")
def workspace_metrics(ids: str = Query(min_length=1, max_length=2000), user=Depends(require("read")), conn=Depends(db)):
    wanted = [i.strip() for i in ids.split(",") if i.strip()][:40]
    unknown = [i for i in wanted if not reg_mod.metric(i)]
    if unknown:
        raise HTTPException(404, f"Unknown metric id(s): {', '.join(unknown)} (see GET /personas)")
    return {"metrics": metric_values(conn, wanted),
            "note": "Times are UTC. 'value' is the latest published point; 'day' is the latest UTC day's statistics."}


def anomalies(conn, series: list[str], days: int, limit: int, similar: int = 3) -> list[dict]:
    rows = conn.execute("""
        SELECT f.id, f.series, m.name, m.unit, f.day, f.flag, f.severity, f.value, f.reason, f.baseline, f.context
        FROM current_market_flags f JOIN market_series m ON m.key = f.series
        WHERE f.series = ANY(%s) AND f.day >= current_date - %s::int AND f.severity IN ('major', 'notable')
        ORDER BY f.day DESC, array_position(ARRAY['major','notable'], f.severity), f.id DESC
        LIMIT %s""", (series, days, limit)).fetchall()
    for r in rows:
        # historical similarity: same series, same kind of flag, earlier day, closest value (plain arithmetic)
        r["similar"] = conn.execute("""
            SELECT id, day, severity, value, reason, (%(d)s::date - day) AS days_before,
                   CASE WHEN %(v)s::numeric IS NULL OR value IS NULL THEN NULL
                        ELSE round(abs(value - %(v)s::numeric) / greatest(abs(%(v)s::numeric), 1) * 100, 1) END
                       AS value_gap_pct
            FROM current_market_flags
            WHERE series = %(s)s AND flag = %(f)s AND day < %(d)s
            ORDER BY CASE WHEN %(v)s::numeric IS NULL OR value IS NULL THEN 1e12 ELSE abs(value - %(v)s::numeric) END,
                     day DESC
            LIMIT %(n)s""", {"s": r["series"], "f": r["flag"], "d": r["day"], "v": r["value"], "n": similar}).fetchall()
        r["context"] = (r["context"] or [])[:3]
    return rows


@app.get("/workspace/anomalies", tags=["personas"],
         summary="Notable and major flags of the Markets agent for the given series, each with its most similar past "
                 "events (same series, same flag kind, closest value). Similar is a comparison, not a cause")
def workspace_anomalies(series: str = Query(min_length=1, max_length=2000), days: int = Query(30, ge=1, le=365),
                        limit: int = Query(8, ge=1, le=50), user=Depends(require("read")), conn=Depends(db)):
    keys = [s.strip() for s in series.split(",") if s.strip()][:20]
    return {"anomalies": anomalies(conn, keys, days, limit),
            "note": "Flags come from fixed rules against each series' own recent days. 'Similar' ranks earlier flags of "
                    "the same kind by how close their value was; it is a comparison, not an explanation."}


# ------------------------------------------------------------------ personalised intelligence
def ranked_intel(conn, user: dict, limit: int, categories: list[str] | None = None,
                 min_level: str = "low") -> tuple[dict | None, list[dict]]:
    from agent import relevance
    prof = _profile(conn, user["username"])
    if not prof:
        return None, []
    p = reg_mod.persona(prof["persona"])
    if not p:
        return None, []
    return p, relevance.rank(_all_cards(), p, prof, _registry(), labels=_labels(conn), limit=limit,
                             min_level=min_level, categories=categories)


@app.get("/me/intel", tags=["personas"],
         summary="Intelligence events ranked for me (personalised relevance engine, no model): each card with a score, "
                 "a level (high / medium / low), one-line 'why' and every reason (role, products, countries, companies, "
                 "technologies, topics, significance, data quality, recency)")
def my_intel(limit: int = Query(20, ge=1, le=100), category: str | None = None,
             min_level: Literal["high", "medium", "low"] = "low", user=Depends(require("read")), conn=Depends(db)):
    cats = [c.strip() for c in category.split(",")] if category else None
    p, cards = ranked_intel(conn, user, limit, cats, min_level)
    if p is None:
        return {"needs_onboarding": True, "count": 0, "cards": []}
    return {"needs_onboarding": False, "persona": p["key"], "count": len(cards), "cards": cards,
            "method": "score = relevance x significance x data quality x recency; relevance = 0.15 + 0.5 x your role's "
                      "weight for the category + matches (companies 0.45, products 0.35, technologies 0.3, topics 0.3, "
                      "countries 0.15). Plain code in agent/agent/relevance.py; no model reads your profile."}


# ------------------------------------------------------------------ briefings
class BriefingIn(BaseModel):
    template: str = Field(examples=["shift"], description="a briefing key of my persona (GET /me/workspace)")


def _num(v) -> str:
    if v is None:
        return "n/a"
    f = float(v)
    return f"{f:,.0f}" if abs(f) >= 100 else f"{f:,.2f}"


@app.post("/me/briefing", tags=["personas"],
          summary="Generate a role-specific briefing from one of my persona's templates: metrics, alerts, anomalies, "
                  "outages, ranked intelligence, consultations, technology, companies, strategy, data quality and what "
                  "is not available. Deterministic ($0): every line is copied from verified data")
def my_briefing(body: BriefingIn, user=Depends(require("read")), conn=Depends(db)):
    prof = _profile(conn, user["username"])
    if not prof:
        raise HTTPException(409, "Choose a persona first (PUT /me/profile)")
    p = reg_mod.persona(prof["persona"])
    tpl = next((b for b in (p or {}).get("briefings", []) if b["key"] == body.template), None)
    if not tpl:
        raise HTTPException(404, f"No briefing '{body.template}' for your persona")
    now = dt.datetime.now(UTC)
    since = now - dt.timedelta(hours=tpl["hours"])
    sections: list[dict] = []
    md = [f"# {tpl['title']}: {p['name']}", "",
          f"For {user['display_name']}, {now:%a %d %b %Y %H:%M} UTC, covering the last {tpl['hours']} h. "
          "Public data from approved sources; no model wrote this.", ""]

    def add(key: str, title: str, items: list[dict], lines: list[str], empty: str):
        sections.append({"key": key, "title": title, "items": items, "empty": empty if not items else None})
        md.extend([f"## {title}", ""] + (lines or [f"_{empty}_"]) + [""])

    for key in tpl["sections"]:
        if key == "metrics":
            ms = [m for m in metric_values(conn, p["default_metrics"], now) if m.get("value") is not None]
            add(key, "Key metrics", ms,
                [f"- **{m['label']}**: {_num(m['value'])} {m.get('unit', '')} at {m['at']:%d %b %H:%M} UTC"
                 + (f" (day range {_num(m['day']['min'])} to {_num(m['day']['max'])})" if m.get("day") else "")
                 for m in ms], "No published values.")
        elif key == "data_quality":
            ms = metric_values(conn, p["default_metrics"], now)
            bad = [m for m in ms if (m.get("freshness") or {}).get("state") in ("late", "stale", "no_data")]
            add(key, "Data quality and freshness", bad,
                [f"- {m['label']}: {m['freshness']['state']}, {m['freshness']['text'].lower()}" for m in bad],
                f"All {len(ms)} metrics are fresh.")
        elif key == "alerts":
            rows = [r for r in feed(unread=True, limit=50, user=user, conn=conn) if r["happened_from"] >= since][:10]
            add(key, "My alerts", rows, [f"- [{r['severity']}] {r['summary']}" for r in rows],
                "No unread alerts in this period.")
        elif key == "anomalies":
            series = sorted({reg_mod.metric(m)["series"] for m in p["default_metrics"] if reg_mod.metric(m).get("series")})
            rows = anomalies(conn, series, max(2, tpl["hours"] // 24 + 1), 8, similar=1)
            add(key, "Market anomalies", rows,
                [f"- {r['day']:%d %b}: {r['name']}, {r['reason']}"
                 + (f" (most similar: {r['similar'][0]['day']:%d %b %Y})" if r["similar"] else "") for r in rows],
                "No notable or major flags in this period.")
        elif key == "outages":
            rows = outages_list(zone="BE", active=True, unplanned=None, at=None, limit=10, user=user, conn=conn)["outages"]
            seen, uniq = set(), []
            for r in rows:                                # one line per asset and period, not per message
                k = (r["asset_name"] or r["asset_eic"], r["starts_at"], r["ends_at"], r["planned"])
                if k not in seen:
                    seen.add(k)
                    uniq.append(r)
            add(key, "Active outages, Belgium", uniq,
                [f"- {r['asset_name'] or r['asset_eic']}: "
                 + (f"{_num(r['unavailable_mw'])} MW unavailable" if r["unavailable_mw"] is not None
                    else "grid element out of service")
                 + f", {'planned' if r['planned'] else 'forced'}"
                 + (f", until {r['ends_at']:%d %b %H:%M} UTC" if r["ends_at"] else "") for r in uniq],
                "No active outages from approved sources.")
        elif key in ("intel", "technology", "companies"):
            cats = {"intel": None, "technology": ["technology"], "companies": ["companies", "financial"]}[key]
            _, cards = ranked_intel(conn, user, 8, cats, "medium" if key == "intel" else "low")
            title = {"intel": "Most relevant for you", "technology": "Technology developments",
                     "companies": "Followed companies and stakeholders"}[key]
            add(key, title, cards, [f"- **{c['title']}**: {c['relevance']['why']}" for c in cards],
                "Nothing relevant in this period.")
        elif key == "consultations":
            rows = consultations_list(status="open", publisher=None, q=None, limit=6, user=user, conn=conn)["consultations"]
            add(key, "Open consultations", rows,
                [f"- {r['publisher']}: {r['title']}" + (f" (closes in {r['days_left']} days)" if r["days_left"] is not None else "")
                 for r in rows], "No open consultations.")
        elif key == "strategy":
            rows = strategy_items(kind=None, area=None, department=None, horizon=None, severity=None, limit=5,
                                  user=user, conn=conn)["items"]
            add(key, "Strategic impact", rows, [f"- [{r['kind']}, {r['severity']}] {r['title']}" for r in rows],
                "No strategy run yet.")
        elif key == "unavailable":
            ms = [_metric_view(m) for m in p["unavailable_metrics"]]
            add(key, "Not available in this platform", ms,
                [f"- {m['label']}: {m.get('note') or m['availability_text']}" for m in ms], "Nothing.")
    return {"template": tpl, "persona": p["key"], "generated_at": now, "since": since, "sections": sections,
            "markdown": "\n".join(md).strip() + "\n",
            "note": "Deterministic: copied from verified data and the persona's template. Not stored; generate again "
                    "for a newer view."}
