"""News through Laya: classify every new news item fast, and decide whether the agents check the data and who is told.

    new news item -> card: the item alone (source kind, title, text, date)
                  -> Laya, one fast question: is it about electricity or energy at all? (general news mostly stops here)
                  -> Laya, the rest: topic; timing (already happened, announced for the future, background); importance;
                     region; which data it could move (prices, balancing, renewables, load, flows, outages, reserves);
                     should the agents check the data? and, per role profile, tell them?
                  -> news_decisions; if the data should be checked, an investigation (app/ai/investigate.py): the news
                     analyst and the specialists for that data check whether the news already shows in the data, or
                     what it will change; in live mode the roles Laya picks get a news alert.

Laya answers typed questions with probabilities and writes no text (training/laya/serve_laya.py, POST /v1/ask). Heads
for these questions are fitted on news labels (news_laya_labels; `python -m app.ai.news_laya --export` writes the rows
training/laya/fit_laya.py fits on). Without fitted heads the shipped model answers, and the rules below stay strict so
that an untrained Laya does not start checks or alerts on everything.
Modes (LAYA_NEWS_MODE, or Admin -> Laya): off; shadow (stored and shown on Admin -> Pipeline, checks still run);
live (Laya's picks also go to the inboxes).
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from psycopg.types.json import Jsonb

from .. import config, db
from . import agents as agent_reg, evidence as E, taxonomy
from .laya import AGENT_EVIDENCE, _rows

log = logging.getLogger(__name__)
BXL = ZoneInfo("Europe/Brussels")
MODES = ("off", "shadow", "live")
MODE_KEY = "laya:news_mode"
CUT = 0.5   # a yes when Laya is at least this sure


def _yn(yes: str, no: str) -> dict:
    return {"yes": yes, "no": no}


TOPICS = {
    "outages": "power plants: outages, closures, restarts or new plants",
    "grid": "the grid and cross-border flows: lines, interconnectors, congestion",
    "prices": "electricity, gas or carbon prices and trading",
    "balancing": "balancing, reserves and ancillary services",
    "renewables": "wind, solar and storage: output, forecasts or build-out",
    "rules": "regulation, policy, market design, tenders or consultations",
    "companies": "companies, deals, results or technology",
    "weather": "weather or climate that drives supply or demand",
    "other": "something else",
}
TIMING = {
    "now": "it already happened or is happening now",
    "future": "it is announced for the future: a planned outage, a rule change, an auction, a new asset, a forecast",
    "background": "analysis, opinion or background with no specific event",
}
LEVELS = ["not related to the electricity market", "low: the power sector, but hardly these teams",
          "medium: useful context for these teams", "high: changes rules, prices, products or a market party's position"]
IMPORTANCE = ["none", "low", "medium", "high"]   # the news label scale (app/ai/taxonomy.py)
REGIONS = {
    "BE": "Belgium",
    "neighbours": "a neighbour of Belgium: the Netherlands, France, Germany, Luxembourg or Great Britain",
    "EU": "the EU or Europe as a whole",
    "elsewhere": "outside Europe, or nowhere in particular",
}
# Data the news could move: what Laya is asked, the graph the agents start from, and the specialist for it.
CATEGORIES = {
    "prices": ("electricity prices in Belgium and its neighbours (day-ahead, intraday)", "be.price.da", "prices"),
    "balancing": ("the Belgian system imbalance and imbalance prices", "be.imbalance.price", "balancing"),
    "renewables": ("wind and solar output and their forecasts", "be.wind.measured", "renewables"),
    "load": ("electricity demand (load)", "be.load.measured", "renewables"),
    "flows": ("cross-border flows and interconnectors", "be.flow.france", "grid"),
    "outages": ("power plant availability: outages, closures, restarts", "be.outage.total", "grid"),
    "reserves": ("reserves and their prices (FCR, aFRR, mFRR)", "fcr.be.price", "reserves"),
}
QUESTION = {
    "now": "Has this news already shown up in the data? Compare the days before and after it was published: say where, "
           "when and how much, or that nothing is visible.",
    "future": "What will this change in the data, when and by how much? Use forecasts, planned outages and comparable "
              "past episodes; say what to watch.",
}


def mode() -> str:
    st = db.get_state(MODE_KEY)
    m = (st or {}).get("info") or config.LAYA_NEWS_MODE
    return m if m in MODES else "shadow"


def set_mode(m: str) -> str:
    if m not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    db.set_state(MODE_KEY, info=m)
    return m


def enabled() -> bool:
    return config.LAYA_API == "laya" and bool(config.LAYA_URL) and mode() != "off"


# ---------------------------------------------------------------- the card and the questions

def card(item: dict) -> str:
    """What Laya reads: the news item alone. (With the market data of the moment in the card, the shipped model called
    every item about power; the agents read the data when they check it.)"""
    return "\n".join(["NEWS ITEM", f"Kind of source: {item.get('scope') or 'unknown'}", taxonomy.item_text(item, 1200)])


def questions(profiles: list[dict]) -> tuple[dict, dict]:
    """The fast first question, and the rest (asked only when the item is about power)."""
    q1 = {"news_power": {"type": "choice",
                         "instructions": "Is this news item about electricity or energy: power markets and prices, the grid, power "
                                         "plants and outages, renewables, gas, energy rules or energy companies, or weather "
                                         "that drives them?",
                         "criteria": _yn("yes, it is about electricity or energy", "no, it is about something else")}}
    q2 = {
        "news_topic": {"type": "choice", "instructions": "What is this news item mainly about?", "criteria": TOPICS},
        "news_timing": {"type": "choice", "instructions": "When is the event this news item reports?", "criteria": TIMING},
        "news_importance": {"type": "score", "criteria": LEVELS,
                            "instructions": "How important is this for the market teams of Elia, the Belgian transmission "
                                            "system operator (balancing, congestion, capacity mechanism, flexibility, market "
                                            "coupling)?"},
        "news_region": {"type": "choice", "instructions": "Where does it happen, or which market does it concern?", "criteria": REGIONS},
        **{f"news_cat_{c}": {"type": "choice", "criteria": _yn("yes", "no"),
                             "instructions": f"Could this news move or explain data on {what} in Belgium, now or soon?"}
           for c, (what, _, _) in CATEGORIES.items()},
        "news_inspect": {"type": "choice",
                         "instructions": "Should analysts check the market data for this news item's effect: has it moved, "
                                         "or will it move, Belgian prices, balancing, flows or supply?",
                         "criteria": _yn("yes, check the data", "no, no measurable effect on the data expected")},
    }
    for p in profiles:
        q2[f"news_role_{p['id']}"] = {
            "type": "choice", "criteria": _yn("yes, tell them now", "no, not for them"),
            "instructions": f"Should this colleague be told about this news item now? Role: {p.get('label') or 'colleague'}. "
                            f"Focus: {(p.get('description') or '')[:300]}"}
    return q1, q2


def ask(state: str, qs: dict) -> tuple[dict, str, float]:
    """One call to Laya's server. Returns (answers, model, seconds)."""
    r = httpx.post(f"{config.LAYA_URL}/ask", json={"state": state, "questions": qs}, timeout=config.LAYA_TIMEOUT_S)
    r.raise_for_status()
    body = r.json()
    return body["answers"], body.get("model") or config.LAYA_MODEL, float(body.get("seconds") or 0)


def _p(ans: dict, qid: str) -> float:
    a = ans.get(qid) or {}
    p = (a.get("probabilities") or {}).get("yes")
    return float(p) if p is not None else (1.0 if a.get("choice") == "yes" else 0.0)


# ---------------------------------------------------------------- deciding

def _profiles() -> list[dict]:
    return _rows("SELECT id, label, description, news_alerts FROM profiles ORDER BY created_at")


NEAR = ("BE", "neighbours", "EU")
NOTIFY_RULE = ("A colleague is told when Laya is at least 50% sure the news is for their role, it is about Belgium, a "
               "neighbour or the EU, and it is of at least medium importance.")


def inspect_checks(d: dict) -> list[tuple[str, bool]]:
    """Why the agents check the data, or not: every condition must hold. Works on a decision being made and on a stored
    one (Admin -> Pipeline shows the same list)."""
    level = IMPORTANCE.index(d["importance"]) if d.get("importance") in IMPORTANCE else 0
    return [
        (f"Laya is at least {round(CUT * 100)}% sure the data should be checked", (d.get("p_inspect") or 0) >= CUT),
        ("It concerns Belgium, a neighbour or the EU", d.get("region") in NEAR),
        ("It already happened or is announced (not background)", d.get("timing") in ("now", "future")),
        (f"Some data it could move, at least {round(CUT * 100)}% sure", any(p >= CUT for p in (d.get("categories") or {}).values())),
        ("Of at least low importance", level >= 1),
    ]


def decide(item: dict, profiles: list[dict]) -> dict:
    """Ask Laya and apply the rules. Returns the decision's fields (not stored)."""
    text = card(item)
    q1, q2 = questions(profiles)
    t0 = time.monotonic()
    ans, model, _ = ask(text, q1)
    p_power = _p(ans, "news_power")
    out = {"card": text, "model": model, "power": p_power >= CUT or (item.get("scope") or "general") != "general",
           "p_power": round(p_power, 3), "topic": None, "timing": None, "importance": None, "region": None,
           "categories": {}, "inspect": False, "p_inspect": None, "roles": [], "agents": [], "answers": dict(ans)}
    if out["power"]:   # energy, regulator and TSO sources are about power by their nature; general news must convince Laya
        a2, model, _ = ask(text, q2)
        out["answers"].update(a2)
        level = max(0, min(3, int(round(float((a2.get("news_importance") or {}).get("score") or 0)))))
        cats = {c: round(_p(a2, f"news_cat_{c}"), 3) for c in CATEGORIES}
        out.update(topic=(a2.get("news_topic") or {}).get("choice"), timing=(a2.get("news_timing") or {}).get("choice"),
                   importance=IMPORTANCE[level], region=(a2.get("news_region") or {}).get("choice"), categories=cats,
                   p_inspect=round(_p(a2, "news_inspect"), 3))
        near = out["region"] in NEAR
        moves = [c for c, p in sorted(cats.items(), key=lambda x: -x[1]) if p >= CUT]
        out["inspect"] = all(ok for _, ok in inspect_checks(out))
        out["roles"] = [{"profile_id": str(p["id"]), "label": p.get("label"), "p": round(_p(a2, f"news_role_{p['id']}"), 3),
                         "notify": bool(_p(a2, f"news_role_{p['id']}") >= CUT and near and level >= 2)} for p in profiles]
        if out["inspect"]:
            out["agents"] = plan(moves, out["timing"])
    out["latency_ms"] = int((time.monotonic() - t0) * 1000)
    return out


def plan(moves: list[str], timing: str | None) -> list[dict]:
    """The news analyst first, then the specialists for the data the news may move (at most 3 agents)."""
    on = {a["id"] for a in agent_reg.all_agents(enabled_only=True)}
    ids = ["news"] + [CATEGORIES[c][2] for c in moves]
    ids = [i for i in dict.fromkeys(ids) if i in on][:3]
    q = QUESTION.get(timing or "now", QUESTION["now"])
    return [{"id": i, "evidence": list(dict.fromkeys(["window"] + AGENT_EVIDENCE.get(i, [])))[:3], "question": q} for i in ids]


def store(news_id: int, d: dict, run_mode: str) -> int:
    with db.pool.connection() as conn:
        return conn.execute(
            """INSERT INTO news_decisions (news_id, card, model, mode, power, p_power, topic, timing, importance, region,
                                           categories, inspect, p_inspect, roles, agents, answers, error, latency_ms)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (news_id, d["card"], d.get("model"), run_mode, d["power"], d.get("p_power"), d.get("topic"), d.get("timing"),
             d.get("importance"), d.get("region"), Jsonb(d.get("categories") or {}), d.get("inspect", False), d.get("p_inspect"),
             Jsonb(d.get("roles") or []), Jsonb(d.get("agents") or []), Jsonb(d.get("answers")), d.get("error"),
             d.get("latency_ms"))).fetchone()[0]


# ---------------------------------------------------------------- acting on it

def target(item: dict, d: dict) -> E.Target:
    """The graph and days the agents start from: the data the news most likely moves; after publication for news of
    something that happened, the last days for something announced."""
    cats = d.get("categories") or {}
    top = max(cats, key=cats.get) if cats else "prices"
    sid = CATEGORIES.get(top, CATEGORIES["prices"])[1]
    meta = (_rows("SELECT id, name, unit, category FROM series WHERE id = %s", (sid,)) or [{"name": sid, "unit": "", "category": None}])[0]
    today = datetime.now(BXL).date()
    pub = (item.get("published_at") or datetime.now(timezone.utc)).astimezone(BXL).date()
    if d.get("timing") == "future" or pub >= today:
        day_from, day_to = today - timedelta(days=2), today
    else:
        day_from, day_to = pub, min(today, pub + timedelta(days=7))
    return E.Target(sid, None, "series", meta["name"], meta["unit"] or "", meta["category"], day_from, day_to, [], sid)


def queue_check(decision_id: int, item: dict, d: dict, trigger: str = "auto") -> int | None:
    """Queue the agents' data check of a news item. Automatic ones stop at NEWS_INVESTIGATIONS_PER_DAY."""
    from . import llm   # late: llm pulls in the providers
    if llm.get() is None:
        return None
    if trigger == "auto":
        n = _rows("""SELECT count(*) AS n FROM investigations WHERE trigger = 'auto' AND news_id IS NOT NULL
                     AND created_at > now() - interval '1 day'""")[0]["n"]
        if n >= config.NEWS_INVESTIGATIONS_PER_DAY:
            return None
    agents = d.get("agents") or plan([c for c, p in sorted((d.get("categories") or {}).items(), key=lambda x: -x[1])][:2], d.get("timing"))
    t = target(item, d)
    with db.pool.connection() as conn:
        return conn.execute("""INSERT INTO investigations (news_id, news_decision_id, target, plan, trigger)
                               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                            (item["id"], decision_id, Jsonb(t.as_dict()), Jsonb(agents), trigger)).fetchone()[0]


def send(decision_id: int, item: dict, d: dict) -> int:
    """Live mode: a news alert for each role Laya picked (within NEWS_ALERTS_PER_DAY)."""
    sent = 0
    for r in d.get("roles") or []:
        if not r.get("notify"):
            continue
        n = _rows("""SELECT count(*) AS n FROM alerts WHERE profile_id = %s AND kind = 'news'
                     AND created_at > now() - interval '1 day'""", (r["profile_id"],))[0]["n"]
        if n >= config.NEWS_ALERTS_PER_DAY:
            continue
        why = (f"Laya: {d.get('importance')} importance, {TIMING.get(d.get('timing') or '', '')}; "
               f"{round(r['p'] * 100)}% sure it is for this role")
        with db.pool.connection() as conn:
            sent += conn.execute(
                """INSERT INTO alerts (profile_id, kind, news_id, news_decision_id, title, detail, why, ts_start, score)
                   VALUES (%s, 'news', %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (profile_id, news_id) WHERE news_id IS NOT NULL DO NOTHING""",
                (r["profile_id"], item["id"], decision_id, item["title"], f"{item['source']} · {d.get('importance')} importance",
                 why, item.get("published_at"), r["p"])).rowcount
    return sent


def decided_ids(ids: list[int]) -> set[int]:
    """News items Laya has already decided (live mode: the rest of the news ranking leaves them to Laya)."""
    if not ids:
        return set()
    return {r["news_id"] for r in _rows("SELECT DISTINCT news_id FROM news_decisions WHERE news_id = ANY(%s) AND mode <> 'rerun'", (ids,))}


def run() -> tuple[int, list[str]]:
    """Collector job: classify the newest items without a decision, start checks, and in live mode send alerts."""
    if not enabled():
        return 0, []
    run_mode = mode()
    items = _rows("""SELECT n.* FROM news_items n
                     WHERE n.fetched_at > now() - %s * interval '1 day'
                       AND NOT EXISTS (SELECT 1 FROM news_decisions d WHERE d.news_id = n.id)
                     ORDER BY n.published_at DESC NULLS LAST LIMIT %s""", (config.LAYA_NEWS_DAYS, config.LAYA_NEWS_PER_RUN))
    if not items:
        return 0, []
    profiles = _profiles()
    done, errors = 0, []
    for it in items:
        try:
            d = decide(it, profiles)
        except (httpx.HTTPError, KeyError, ValueError) as e:
            errors.append(f"news {it['id']}: {type(e).__name__}: {str(e)[:160]}")
            if isinstance(e, httpx.TransportError):
                break   # Laya's server is not running; try again next run
            continue
        did = store(it["id"], d, run_mode)
        done += 1
        if d["inspect"]:
            queue_check(did, it, d)
        if run_mode == "live":
            send(did, it, d)
    return done, errors[:5]


def rerun(decision_id: int) -> dict:
    """Ask Laya again on a news item (a fresh card) and store it as a new decision with mode "rerun"; nothing is sent."""
    r = _rows("SELECT news_id FROM news_decisions WHERE id = %s", (decision_id,))
    if not r:
        raise LookupError("decision not found")
    it = _rows("SELECT * FROM news_items WHERE id = %s", (r[0]["news_id"],))
    if not it:
        raise LookupError("the news item no longer exists")
    d = decide(it[0], _profiles())
    return {"id": store(it[0]["id"], d, "rerun"), "item": it[0], **d}


# ---------------------------------------------------------------- the block the agents read

def news_block(item: dict, d: dict) -> str:
    """The news as the agents and the lead read it (citation [1])."""
    pub = item.get("published_at")
    when = pub.astimezone(BXL).strftime("%a %d %b %Y %H:%M") if pub else "unknown"
    cats = ", ".join(f"{c} ({round(p * 100)}%)" for c, p in sorted((d.get("categories") or {}).items(), key=lambda x: -x[1]) if p >= 0.3)
    summary = " ".join((item.get("summary") or "").split())[:1500]
    return "\n".join(x for x in [
        "NEWS [1]", item["title"], f"Source: {item['source']}; published {when} (Brussels; today is {date.today().isoformat()}).",
        summary,
        f"Laya's reading: {d.get('topic') or '?'}; {TIMING.get(d.get('timing') or '', 'timing unclear')}; "
        f"{d.get('importance') or '?'} importance; region {d.get('region') or '?'}; may move: {cats or 'unclear'}.",
    ] if x)


# ---------------------------------------------------------------- labels -> fitting rows (training/laya/fit_laya.py)

def gold(labels: dict, profiles: list[dict]) -> dict:
    """A label (news_laya_labels.labels) as the answers Laya is fitted towards. Items not about power answer only the
    first question, as in decide()."""
    def yn(b) -> str:
        return "yes" if b else "no"
    g = {"news_power": yn(labels.get("power"))}
    if not labels.get("power"):
        return g
    cats = set(labels.get("categories") or [])
    roles = {str(r) for r in labels.get("roles") or []}
    g.update({"news_topic": labels["topic"], "news_timing": labels["timing"], "news_importance": int(labels["importance"]),
              "news_region": labels["region"], "news_inspect": yn(labels.get("inspect")),
              **{f"news_cat_{c}": yn(c in cats) for c in CATEGORIES},
              **{f"news_role_{p['id']}": yn(str(p["id"]) in roles) for p in profiles}})
    return g


def split_of(news_id: int, origin: str) -> str:
    """Colleagues' labels are the test set; the rest go to valid (1 in 4, by id) or train."""
    from .laya_label import _bucket
    return "test" if origin == "human" else ("valid" if _bucket(news_id) < 25 else "train")


def export() -> list[dict]:
    """One fitting row per labelled news item: a colleague's label wins over the teacher's (labeler 'claude')."""
    profiles = _profiles()
    rows = _rows("""SELECT l.labeler, l.labels, n.* FROM news_laya_labels l JOIN news_items n ON n.id = l.news_id
                    ORDER BY n.id, (l.labeler = 'claude')""")
    out, seen = [], set()
    for r in rows:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        origin = "teacher" if r["labeler"] == "claude" else "human"
        out.append({"news_id": r["id"], "scope": r.get("scope"), "split": split_of(r["id"], origin), "origin": origin,
                    "state": card(r), "gold": gold(r["labels"] or {}, profiles)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Laya's news questions and fitting rows, for training/laya/fit_laya.py.")
    ap.add_argument("--export", action="store_true", help="the labelled rows as JSONL on stdout")
    ap.add_argument("--questions", action="store_true", help="the news questions (both stages) as JSON on stdout")
    a = ap.parse_args()
    db.pool.open()
    if a.questions:
        q1, q2 = questions(_profiles())
        print(json.dumps({**q1, **q2}, indent=2, ensure_ascii=False))
    if a.export:
        for row in export():
            sys.stdout.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
