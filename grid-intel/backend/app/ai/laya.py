"""Laya: the local model that triages change stories for each colleague.

The detectors (app/ai/detectors.py, app/ai/techniques.py) find what changed and how rare it is. For each colleague and
story, a template "card" puts together what the statistics found, who the colleague is (role, graphs followed,
setting, thumbs on similar alerts), what else changed at the same time, outages and news, and the menu of specialist
agents and evidence products. Laya reads the card and answers in JSON:

    {"important": bool, "score": 0-100, "reason": "...",
     "agents": [{"id": "balancing", "evidence": ["window", "drivers"], "question": "..."}]}

One model does both jobs (importance and routing). Two ways to run it (LAYA_API):
  laya    convaiinnovations/laya (the `laya` package), served on the Mac by training/laya/serve_laya.py with heads fitted
          on Claude's and colleagues' labels (training/laya/fit_laya.py). It answers typed questions with calibrated
          probabilities (send it? how important? which specialists?) and writes no text: the reason and each
          specialist's question come from templates, the evidence from the technique.
  openai  any OpenAI-compatible server with a generative model, which writes the whole JSON answer itself.
Modes:
  rules   Laya is not asked; the rarity rules decide and pick agents by graph category.
  shadow  The rules decide who is told; Laya's decision is stored next to them, to measure it before trusting it.
  live    Laya decides; if it is unreachable, the rules decide.
Labels (laya_labels) come from Claude (python -m app.ai.laya_label), colleagues on the admin page, and thumbs on alerts.
"""
from __future__ import annotations

import json
import logging
import re
import time

import httpx
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .. import config, db
from . import agents as agent_reg, detectors as D, evidence as E

log = logging.getLogger(__name__)
PROMPT_VERSION = "laya-1"
MODES = ("rules", "shadow", "live")
MODE_KEY = "laya:mode"

SYSTEM = """You are Laya, the triage model of the market intelligence tool at Elia, the Belgian electricity transmission \
system operator. Statistical detectors watch about a hundred graphs (prices, balancing, renewables, load, cross-border \
flows, power plant outages, reserves) and report changes, each with how rare it is in that graph's own last 13 months \
("about once every N days"). You read one change story and one colleague's card, and decide:

1. important: should this colleague be told now? Weigh their role and the graphs they follow; how rare the change is; \
whether it looks like a real market or system event rather than a holiday, a seasonal drift, a data gap or a copy of \
another graph; whether other graphs changed at the same time (a broader event matters more); outages or news that make \
it matter; and their feedback on similar alerts. A rare change on a graph they follow is usually important. A routine \
seasonal change, a tiny effect or a change far from their role usually is not.
2. score: 0 to 100, how much this colleague would want to read it now.
3. agents: if important, 1 to 3 specialist agents who should explain it (ids from the list), each with 1 to 4 evidence \
products (ids from the list) and one short question for that agent. Pick the specialists whose field the change is in. \
Add the time-series statistician when it is unclear whether the change is real or what kind it is (step, trend, spike, \
cycle). Add the news analyst when news or an outage may explain it. If not important, agents is empty.
4. reason: one sentence for the colleague, saying why.

Answer with one JSON object only: {"important": true or false, "score": 0-100, "reason": "...", \
"agents": [{"id": "...", "evidence": ["..."], "question": "..."}]}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "important": {"type": "boolean"},
        "score": {"type": "integer", "minimum": 0, "maximum": 100},
        "reason": {"type": "string"},
        "agents": {"type": "array", "maxItems": 3, "items": {
            "type": "object",
            "properties": {"id": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
                           "question": {"type": "string"}},
            "required": ["id", "evidence", "question"], "additionalProperties": False}},
    },
    "required": ["important", "score", "reason", "agents"],
    "additionalProperties": False,
}

# Evidence that suits each technique, and each specialist (used by the rules, and to fill in what Laya leaves out).
TECH_EVIDENCE = {
    "shift": ["window", "changepoints", "drivers"], "volatility": ["window", "distribution", "acf"],
    "trend": ["changepoints", "decomposition"], "shape": ["daily_profile", "band"], "record": ["window", "history"],
    "decouple": ["correlations", "window"], "cycle": ["daily_profile", "decomposition"], "step": ["changepoints", "window"],
    "distribution": ["distribution", "window"], "band": ["band", "window"], "extremes": ["distribution", "window"],
    "persistence": ["acf", "decomposition"], "fundamentals": ["drivers", "outages"], "convergence": ["correlations", "window"],
    "joint": ["related_changes", "window"],
}
AGENT_EVIDENCE = {
    "balancing": ["drivers", "outages"], "prices": ["drivers", "outages"], "renewables": ["drivers", "daily_profile"],
    "grid": ["outages", "correlations"], "reserves": ["window", "distribution"],
    "statistician": ["acf", "decomposition", "changepoints", "distribution"], "news": ["news", "outages"],
}


# LAYA_API=laya: Laya picks the specialists; these are the questions they are given.
DEFAULT_QUESTION = "What does this change show, and what most likely explains it?"
AGENT_QUESTION = {
    "balancing": "What drove the system imbalance and balancing prices here, and is it still going on?",
    "prices": "What explains this day-ahead price move: fuels, demand, renewables, outages or coupling?",
    "renewables": "Did wind, solar or load, or the errors in their forecasts, cause or follow this change?",
    "grid": "Do cross-border flows or power plant outages explain this change?",
    "reserves": "What does this mean for reserve needs and activations (FCR, aFRR, mFRR)?",
    "statistician": "Is this change real, and is it a step, a trend, a spike or a cycle?",
    "news": "Is there news, a REMIT message or an announcement that explains this change?",
}
LEVEL_TEXT = ["Routine for this role", "Worth a look for this role", "Important for this role", "Urgent for this role"]


def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else []


# ---------------------------------------------------------------- mode and status

def mode() -> str:
    st = db.get_state(MODE_KEY)
    m = (st or {}).get("info") or config.LAYA_MODE
    return m if m in MODES else "shadow"


def set_mode(m: str) -> str:
    if m not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    db.set_state(MODE_KEY, info=m)
    return m


def enabled() -> bool:
    return bool(config.LAYA_URL) and mode() != "rules"


def status() -> dict:
    out = {"mode": mode(), "api": config.LAYA_API, "url": config.LAYA_URL or None, "model": config.LAYA_MODEL if config.LAYA_URL else None,
           "reachable": None, "prompt_version": PROMPT_VERSION}
    if config.LAYA_URL:
        try:
            r = httpx.get(f"{config.LAYA_URL}/models", timeout=3)
            out["reachable"] = r.status_code == 200
            if out["reachable"] and config.LAYA_API == "laya":
                out["server"] = (r.json().get("data") or [None])[0]   # engine, questions, fit results
        except (httpx.HTTPError, ValueError):
            out["reachable"] = False
    return out


# ---------------------------------------------------------------- the card

def _short(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1].rsplit(" ", 1)[0] + "…"


def card(prof: dict, story: list[dict], lead: dict, why: str, ctx: dict, feedback: dict, sent_today: int,
         agent_list: list[dict], cut: float) -> str:
    """The template text Laya reads: the colleague, the change story with its statistics, and the menu."""
    names = {r["id"]: r["name"] for r in _rows("SELECT id, name FROM series")}
    followed = [names.get(i["key"], i["key"]) for i in prof.get("items", []) if i["kind"] == "series" and i["state"] == "track"]
    label = D.DETECTORS.get(lead["detector"], (lead["detector"], ""))
    lines = [
        "COLLEAGUE",
        f"Role: {prof.get('label') or 'colleague'}",
        f"Focus: {_short(prof.get('description') or '', 400)}",
        f"Follows: {', '.join(followed[:15]) or 'no graphs yet'}{' and more' if len(followed) > 15 else ''}",
        f"Setting: changes rarer than about 1 in {int(round(cut))} days ({prof.get('change_sensitivity') or 'normal'})",
        f"Why it reached them: {why}",
        f"Thumbs on this kind of change on this graph: {feedback.get('up', 0)} useful, {feedback.get('down', 0)} not useful; "
        f"on this technique anywhere: {feedback.get('det_up', 0)} useful, {feedback.get('det_down', 0)} not useful",
        f"Change alerts already sent to them in the last 24 hours: {sent_today}",
        "",
        f"CHANGE STORY ({len(story)} change{'s' if len(story) != 1 else ''} on overlapping days)",
        f"Lead: {lead['title']}",
        f"Detail: {lead['detail']}",
        f"Technique: {label[0]}. {label[1]}",
        f"Rarity: {D.rarity(lead['every_days'], lead['beyond'], lead['history_days'])}",
        f"Graph: {names.get(lead['series_id'], lead['series_id'])} ({lead.get('category') or 'other'})"
        + (f" and {names.get(lead['other_series'], lead['other_series'])}" if lead.get("other_series") else ""),
        f"Days: {D._span(lead['day_from'], lead['day_to'])}",
    ]
    others = [f for f in story if f["id"] != lead["id"]]
    if others:
        lines.append("Other changes in the story:")
        lines += [f"- {f['title']} [{D.DETECTORS.get(f['detector'], (f['detector'],))[0]}, "
                  f"{D.rarity(f['every_days'], f['beyond'], f['history_days'])}]" for f in others[:6]]
    if ctx.get("same_time"):
        lines.append("At the same time on connected graphs:")
        lines += [f"- {g['title']} [{D.rarity(g['every_days'], g['beyond'], 365)}]" for g in ctx["same_time"][:4]]
    if ctx.get("outages"):
        lines.append("Power plant outages in those days:")
        lines += [f"- {o.get('unit') or o.get('plant')} ({o['zone_label']}, {o['fuel']}): {o['unavailable_mw']:,.0f} MW, "
                  f"{'unplanned' if o['kind'] == 'forced' else 'planned'}" for o in ctx["outages"][:4]]
    if ctx.get("news"):
        lines.append("News in those days:")
        lines += [f"- {n['title']} ({n['source']})" for n in ctx["news"][:3]]
    lines += ["", "SPECIALIST AGENTS (id: name. field)"]
    lines += [f"- {a['id']}: {a['name']}. {_short(a['specialty'], 160)}" for a in agent_list]
    lines += ["", "EVIDENCE PRODUCTS (id: what it shows)"]
    lines += [f"- {k}: {_short(d, 110)}" for k, (_, d) in E.PRODUCTS.items()]
    return "\n".join(lines)


# ---------------------------------------------------------------- deciding

def rules_decision(lead: dict, story: list[dict], ctx: dict, important: bool, agent_ids: set[str]) -> dict:
    """What the rules say: important if rare enough for the setting; agents by graph category, plus the statistician
    for the subtler techniques and the news analyst when news or outages are in the context."""
    if not important:
        return {"important": False, "score": 20, "reason": "Below this colleague's rarity setting.", "agents": []}
    cats = {f.get("category") for f in story}
    ids = [agent_reg.CATEGORY_AGENT[c] for c in cats if c in agent_reg.CATEGORY_AGENT]
    if lead["detector"] in ("step", "distribution", "persistence", "cycle", "band", "joint", "trend", "shape"):
        ids.append("statistician")
    if ctx.get("news") or ctx.get("outages"):
        ids.append("news")
    ids = [i for i in dict.fromkeys(ids) if i in agent_ids][:3] or [i for i in ("statistician",) if i in agent_ids]
    tech = TECH_EVIDENCE.get(lead["detector"], ["window"])
    plan = [{"id": i, "evidence": list(dict.fromkeys(tech[:2] + AGENT_EVIDENCE.get(i, [])))[:4],
             "question": "What does this change show, and what most likely explains it?"} for i in ids]
    score = 90 if lead["beyond"] or lead["every_days"] >= 180 else 70 if lead["every_days"] >= 60 else 55
    return {"important": True, "score": score, "reason": "Rare enough for this colleague's setting.", "agents": plan}


def normalise(d: dict, lead: dict, agent_ids: set[str]) -> dict:
    important = bool(d.get("important"))
    try:
        score = max(0, min(100, int(d.get("score", 50))))
    except (TypeError, ValueError):
        score = 50
    plan, seen = [], set()
    for a in d.get("agents") or []:
        if not isinstance(a, dict):
            continue
        aid = str(a.get("id", "")).strip().lower()
        if aid not in agent_ids or aid in seen:
            continue
        seen.add(aid)
        ev = [e for e in dict.fromkeys(str(x).strip() for x in (a.get("evidence") or [])) if e in E.PRODUCTS][:4]
        if not ev:
            ev = list(dict.fromkeys(TECH_EVIDENCE.get(lead["detector"], ["window"]) + AGENT_EVIDENCE.get(aid, [])))[:3]
        plan.append({"id": aid, "evidence": ev, "question": _short(str(a.get("question") or ""), 240) or DEFAULT_QUESTION})
        if len(plan) == 3:
            break
    return {"important": important, "score": score, "reason": _short(str(d.get("reason") or ""), 300),
            "agents": plan if important else []}


def _parse(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"no JSON object in reply: {text[:200]!r}")
    return json.loads(m.group(0))


def from_laya(r: dict) -> dict:
    """Laya's probabilities as a decision. Specialists Laya is at least LAYA_AGENT_P sure of (at most 3, at least the
    likeliest one); the evidence is left to normalise(), which picks it from the technique."""
    important = bool(r.get("important"))
    p = float(r.get("p_important") or 0)
    level = max(0, min(3, int(r.get("level") or 0)))
    score = int(r.get("score") or 50)
    score = max(score, 50) if important else min(score, 45)   # the two heads can disagree; "send it?" wins
    plan = []
    if important:
        ranked = sorted(r.get("agents") or [], key=lambda a: -float(a.get("p") or 0))
        plan = [a for a in ranked if float(a.get("p") or 0) >= config.LAYA_AGENT_P][:3] or ranked[:1]
    return {"important": important, "score": score, "reason": f"{LEVEL_TEXT[level]}, {p:.0%} likely worth sending",
            "agents": [{"id": a["id"], "evidence": [], "question": AGENT_QUESTION.get(a["id"], DEFAULT_QUESTION)}
                       for a in plan]}


def ask(card_text: str, *, url: str | None = None, model: str | None = None) -> tuple[dict, str, int]:
    """One call to Laya. Returns (parsed answer, raw text, latency in ms)."""
    if config.LAYA_API == "laya":
        t0 = time.monotonic()
        r = httpx.post(f"{url or config.LAYA_URL}/decide", json={"card": card_text}, timeout=config.LAYA_TIMEOUT_S)
        r.raise_for_status()
        return from_laya(r.json()), r.text, int((time.monotonic() - t0) * 1000)
    body = {"model": model or config.LAYA_MODEL,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": card_text}],
            "temperature": 0, "max_tokens": 700, "stream": False,
            "response_format": {"type": "json_schema", "json_schema": {"name": "decision", "schema": SCHEMA, "strict": True}}}
    t0 = time.monotonic()
    r = httpx.post(f"{url or config.LAYA_URL}/chat/completions", json=body, timeout=config.LAYA_TIMEOUT_S)
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"] or ""
    return _parse(text), text, int((time.monotonic() - t0) * 1000)


def decide(prof: dict, story: list[dict], lead: dict, why: str, ctx: dict, *, rules_important: bool, run_mode: str,
           feedback: dict, sent_today: int, cut: float, use_model: bool = True) -> dict:
    """Decide for one colleague and story, store the decision, and return it (with its id)."""
    agent_list = agent_reg.all_agents(enabled_only=True)
    agent_ids = {a["id"] for a in agent_list}
    text = card(prof, story, lead, why, ctx, feedback, sent_today, agent_list, cut)
    rules = rules_decision(lead, story, ctx, rules_important, agent_ids)
    out, source, model, raw, err, ms = rules, "rules", None, None, None, None
    if use_model and config.LAYA_URL and run_mode in ("shadow", "live"):
        try:
            got, raw, ms = ask(text)
            out, source, model = normalise(got, lead, agent_ids), "laya", config.LAYA_MODEL
            if config.LAYA_API == "laya":
                model = json.loads(raw).get("model") or model   # laya-fitted, or laya-zero-shot before any fit
        except (httpx.HTTPError, ValueError, KeyError, json.JSONDecodeError) as e:
            err = f"{type(e).__name__}: {str(e)[:200]}"
            log.warning("Laya failed for profile %s, finding %s: %s", prof.get("id"), lead["id"], err)
    with db.pool.connection() as conn:
        did = conn.execute(
            """INSERT INTO laya_decisions (profile_id, finding_id, findings, card, prompt_version, source, model, mode,
                                           rules_important, important, score, reason, agents, raw, error, latency_ms)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (str(prof["id"]) if prof.get("id") else None, lead["id"], [f["id"] for f in story], text, PROMPT_VERSION, source,
             model, run_mode, rules_important, out["important"], out["score"], out["reason"], Jsonb(out["agents"]),
             raw, err, ms)).fetchone()[0]
    return {"id": did, "source": source, "model": model, "error": err, "latency_ms": ms, "rules_important": rules_important,
            "rules": rules, **out}


def rerun(decision_id: int) -> dict:
    """Ask Laya again on a stored card (same colleague, same story) and store its answer as a new decision with mode
    "rerun". Raises LookupError if the decision or its change is gone; httpx and parse errors pass through."""
    r = _rows("SELECT * FROM laya_decisions WHERE id = %s", (decision_id,))
    if not r:
        raise LookupError("decision not found")
    d = r[0]
    lead = _rows("SELECT * FROM findings WHERE id = %s", (d["finding_id"],))
    if not lead:
        raise LookupError("the change no longer exists")
    agent_ids = {a["id"] for a in agent_reg.all_agents(enabled_only=True)}
    got, raw, ms = ask(d["card"])
    out = normalise(got, lead[0], agent_ids)
    model = (json.loads(raw).get("model") if config.LAYA_API == "laya" else None) or config.LAYA_MODEL
    with db.pool.connection() as conn:
        did = conn.execute(
            """INSERT INTO laya_decisions (profile_id, finding_id, findings, card, prompt_version, source, model, mode,
                                           rules_important, important, score, reason, agents, raw, error, latency_ms)
               VALUES (%s, %s, %s, %s, %s, 'laya', %s, 'rerun', %s, %s, %s, %s, %s, %s, NULL, %s) RETURNING id""",
            (d["profile_id"], d["finding_id"], d["findings"], d["card"], d["prompt_version"], model, d["rules_important"],
             out["important"], out["score"], out["reason"], Jsonb(out["agents"]), raw, ms)).fetchone()[0]
    return {"id": did, "lead": lead[0], **out}


def recent(profile_id: str, lead_id: int, days: int = 3) -> dict | None:
    """The decision notify reuses for a story it saw lately. Not one asked again by hand on Admin -> Pipeline: those
    never decide what reaches an inbox."""
    r = _rows("""SELECT * FROM laya_decisions WHERE profile_id = %s AND finding_id = %s AND mode <> 'rerun'
                   AND created_at > now() - %s * interval '1 day' ORDER BY id DESC LIMIT 1""", (profile_id, lead_id, days))
    return r[0] if r else None


# ---------------------------------------------------------------- labels

def label(decision_id: int, labeler: str, important: bool, agents: list[dict] | None = None, reason: str | None = None,
          score: int | None = None, model: str | None = None) -> None:
    with db.pool.connection() as conn:
        conn.execute("""INSERT INTO laya_labels (decision_id, labeler, important, score, agents, reason, model)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (decision_id, labeler) DO UPDATE SET important = EXCLUDED.important, score = EXCLUDED.score,
                            agents = EXCLUDED.agents, reason = EXCLUDED.reason, model = EXCLUDED.model, created_at = now()""",
                     (decision_id, labeler, important, score, Jsonb(agents) if agents is not None else None, reason, model))


def on_rating(alert_id: int, rating: int) -> None:
    """A thumb on a change alert is a personal label for Laya: useful = important for this colleague."""
    r = _rows("SELECT decision_id FROM alerts WHERE id = %s", (alert_id,))
    if not r or not r[0]["decision_id"]:
        return
    if rating == 0:
        with db.pool.connection() as conn:
            conn.execute("DELETE FROM laya_labels WHERE decision_id = %s AND labeler = 'thumb'", (r[0]["decision_id"],))
        return
    label(r[0]["decision_id"], "thumb", rating > 0)


def metrics(pairs: list[tuple[bool, bool]], f1s: list[float] | None = None) -> dict:
    """(said important, label important) pairs -> agreement, precision, recall, how often it says yes; agents' F1."""
    n = len(pairs)
    tp, said, gold = sum(a and b for a, b in pairs), sum(a for a, _ in pairs), sum(b for _, b in pairs)
    return {"n": n, "accuracy": round(sum(a == b for a, b in pairs) / n, 3) if n else None,
            "precision": round(tp / said, 3) if said else None, "recall": round(tp / gold, 3) if gold else None,
            "said_important": round(said / n, 3) if n else None, "gold_important": round(gold / n, 3) if n else None,
            "agents_f1": round(sum(f1s) / len(f1s), 3) if f1s else None}


def _f1(a: list | None, b: list | None) -> float | None:
    x, y = {i["id"] for i in a or []}, {i["id"] for i in b or []}
    return 2 * len(x & y) / (len(x) + len(y)) if x or y else None


def stats() -> dict:
    """Who decided (each Laya model apart, and the rules), how often each says important and agrees with the rules,
    and how each compares with the labels (Claude, colleagues, thumbs). The rules are scored on every labelled card;
    each model only on the cards it decided. Agents' F1 counts stories both call important."""
    base = _rows("""SELECT CASE WHEN source = 'laya' THEN coalesce(model, 'laya') ELSE 'rules' END AS who, count(*) AS n,
                           count(*) FILTER (WHERE important) AS imp, count(*) FILTER (WHERE important = rules_important) AS agree,
                           max(created_at) AS last
                    FROM laya_decisions GROUP BY 1""")
    models = {b["who"]: {"who": b["who"], "n": b["n"], "important": b["imp"], "last": b["last"],
                         "agree_rules": round(b["agree"] / b["n"], 3) if b["n"] else None, "vs": {}} for b in base}
    models.setdefault("rules", {"who": "rules", "n": 0, "important": 0, "last": None, "agree_rules": None, "vs": {}})
    rows = _rows("""SELECT d.source, d.model, d.important, d.rules_important, d.agents, l.labeler,
                           l.important AS l_imp, l.agents AS l_agents
                    FROM laya_decisions d JOIN laya_labels l ON l.decision_id = d.id""")
    pairs: dict[tuple[str, str], list] = {}
    f1s: dict[tuple[str, str], list] = {}
    for r in rows:
        whos = [("rules", r["rules_important"], r["agents"] if r["source"] == "rules" else None)]
        if r["source"] == "laya":
            whos.append((r["model"] or "laya", r["important"], r["agents"]))
        for who, said, plan in whos:
            pairs.setdefault((who, r["labeler"]), []).append((bool(said), bool(r["l_imp"])))
            if said and r["l_imp"] and plan is not None and r["l_agents"] is not None:
                f = _f1(plan, r["l_agents"])
                if f is not None:
                    f1s.setdefault((who, r["labeler"]), []).append(f)
    for (who, labeler), pr in pairs.items():
        models.setdefault(who, {"who": who, "n": 0, "important": 0, "last": None, "agree_rules": None, "vs": {}})
        models[who]["vs"][labeler] = metrics(pr, f1s.get((who, labeler)))
    return {"decisions": sum(b["n"] for b in base), "models": list(models.values()),
            "labels": {r["labeler"]: r["n"] for r in _rows("SELECT labeler, count(*) AS n FROM laya_labels GROUP BY 1")}}
