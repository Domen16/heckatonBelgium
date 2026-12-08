"""Investigations: the specialist agents Laya picked read the evidence it chose for them, may ask for more, and each
writes an interpretation from its field; the lead agent then concludes what happened.

    Laya decision -> evidence products (app/ai/evidence.py), computed once and numbered as sources [n]
                  -> each agent: role prompt + change + question + its evidence; tools: get_evidence (any product, any
                     graph) and the chat's read-only database tools; answers in a fixed form with citations
                  -> lead agent: all agents' texts -> JSON conclusion (headline, causes with confidence, disagreements,
                     what to watch)
                  -> check: every number the agents and the lead write must appear in the evidence or a tool result.

Agents run on the hosted LLM (LLM_PROVIDER). Automatic investigations are capped per day (INVESTIGATIONS_PER_DAY);
"Investigate" in the inbox runs one on request.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .. import config, db
from . import agents as agent_reg, detectors as D, evidence as E, laya, llm, news_laya, tools
from .analysts import numbers_in
from .verify import _close

log = logging.getLogger(__name__)

AGENT_TOOLS = {"series_stats", "what_changed", "outages", "search_news", "find_events", "get_latest", "list_series"}

AGENT_SYSTEM = """You are the {name} in the market intelligence team of Elia, the Belgian electricity transmission \
system operator. Your field: {specialty}

A statistical detector flagged a change. You get the change (citation [1]), the evidence chosen for you (statistics and \
plots, already computed, each with its own citation marker) and a question. Interpret the change from your field: what \
the data show, what most likely explains it, and how sure you are.

First check whether your evidence can answer the question. If it cannot (most often: the cause), request what is \
missing before you answer: get_evidence computes another product (drivers, outages, correlations, news, \
related_changes, ...), also for another graph by its id; the other tools read the database. Up to {steps} tool calls.

Rules:
- Every number you write must come from the change, the evidence or a tool result; end that sentence with its \
citation marker, like [3]. Use only markers you were given or tools returned.
- Keep what the data show apart from your reading: start interpretations with "Interpretation:".
- Say plainly when the evidence does not explain the change, or when it could be chance, a holiday, the season or a \
data problem. Correlation is not cause.
- English, at most 200 words, in exactly this form:
Finding: one sentence.
Evidence:
- 2 to 4 bullet points, each with citations.
Interpretation: 1 to 3 sentences.
Confidence: low, medium or high, and why in a few words.
Next: what to check next, or "nothing"."""

LEAD_SYSTEM = """You are the lead analyst in the market intelligence team of Elia, the Belgian electricity transmission \
system operator. Specialist agents have each interpreted the same change from their field. Conclude what happened, for \
a colleague who has two minutes.

Rules:
- Use only what the specialists wrote and the evidence list. Do not add numbers that are not in their texts. Keep their \
citation markers like [2] after the sentences that rest on them.
- Rank possible causes by how well the evidence supports them; say when the evidence does not settle it.
- If specialists disagree, say so in disagreements; otherwise write "none".
- Plain English, short sentences."""

CONCLUSION_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string", "description": "One sentence: what happened."},
        "what_happened": {"type": "string", "description": "2 to 4 sentences with citations."},
        "causes": {"type": "array", "maxItems": 4, "items": {
            "type": "object",
            "properties": {"cause": {"type": "string"}, "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
                           "support": {"type": "string"}, "agents": {"type": "array", "items": {"type": "string"}}},
            "required": ["cause", "confidence", "support", "agents"], "additionalProperties": False}},
        "not_explained": {"type": "string", "description": "What the evidence does not explain, or 'nothing'."},
        "disagreements": {"type": "string"},
        "watch_next": {"type": "array", "maxItems": 3, "items": {"type": "string"}},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
    },
    "required": ["headline", "what_happened", "causes", "not_explained", "disagreements", "watch_next", "confidence"],
    "additionalProperties": False,
}


def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else []


class _Sources(tools.Sources):
    """The chat's citation registry, safe for agents running in parallel."""

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()

    def add(self, *a, **k) -> str:
        with self._lock:
            return super().add(*a, **k)


# ---------------------------------------------------------------- queueing

def target_of(lead: dict, ids: list[int]) -> E.Target:
    story = _rows("SELECT day_from, day_to FROM findings WHERE id = ANY(%s)", (ids,))
    t = E.target_from(lead, ids)
    if story:
        t.day_from = min(min(r["day_from"] for r in story), lead["day_from"])
        t.day_to = max(max(r["day_to"] for r in story), lead["day_to"])
    return t


def queue(alert_id: int, decision: dict | None, lead: dict, ids: list[int], trigger: str = "auto") -> int | None:
    """Queue an investigation of an alert. Automatic ones stop at INVESTIGATIONS_PER_DAY."""
    if trigger == "auto":
        if not config.INVESTIGATE_AUTO or llm.get() is None:
            return None
        n = _rows("""SELECT count(*) AS n FROM investigations WHERE trigger = 'auto' AND news_id IS NULL
                     AND created_at > now() - interval '1 day'""")[0]["n"]
        if n >= config.INVESTIGATIONS_PER_DAY:
            return None
    plan = (decision or {}).get("agents") or []
    if not plan:
        ids_on = {a["id"] for a in agent_reg.all_agents(enabled_only=True)}
        plan = laya.rules_decision(lead, _rows("SELECT * FROM findings WHERE id = ANY(%s)", (ids,)) or [lead], {}, True,
                                   ids_on)["agents"]
    t = target_of(lead, ids)
    with db.pool.connection() as conn:
        return conn.execute("""INSERT INTO investigations (alert_id, decision_id, finding_id, target, plan, trigger)
                               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                            (alert_id, (decision or {}).get("id"), lead["id"], Jsonb(t.as_dict()), Jsonb(plan), trigger)).fetchone()[0]


# ---------------------------------------------------------------- running

# News (app/ai/news_laya.py): the same agents check whether a news item shows in the data, or what it will change.
NEWS_AGENT_SYSTEM = """You are the {name} in the market intelligence team of Elia, the Belgian electricity transmission \
system operator. Your field: {specialty}

A news item may affect the Belgian power market. You get the news (citation [1]) with how Laya, the triage model, read \
it, the evidence chosen for you (statistics and plots of the graph it most likely moves, already computed, each with its \
own citation marker) and a question. Check the data from your field: has the news already shown up in the data, or \
what will it change, when and by how much; and how sure you are.

First check whether your evidence can answer the question. If it cannot, request what is missing before you answer: \
get_evidence computes another product (window, drivers, outages, correlations, news, related_changes, ...), also for \
another graph by its id (list_series lists them); the other tools read the database. Up to {steps} tool calls.

Rules:
- Every number you write must come from the news, the evidence or a tool result; end that sentence with its citation \
marker, like [3]. Use only markers you were given or tools returned.
- Keep what the data show apart from your reading: start interpretations with "Interpretation:".
- A move in the data after the news does not prove the news caused it: say what else could explain it. If nothing is \
visible, say so plainly; that is a valid answer.
- English, at most 200 words, in exactly this form:
Finding: one sentence.
Evidence:
- 2 to 4 bullet points, each with citations.
Interpretation: 1 to 3 sentences.
Confidence: low, medium or high, and why in a few words.
Next: what to check next, or "nothing"."""

NEWS_LEAD_SYSTEM = """You are the lead analyst in the market intelligence team of Elia, the Belgian electricity \
transmission system operator. Specialist agents have each checked the market data for the effect of the same news item. \
Conclude for a colleague who has two minutes: does the news already show in the data, is an effect expected, how big.

Rules:
- Use only what the specialists wrote and the evidence list. Do not add numbers that are not in their texts. Keep their \
citation markers like [2] after the sentences that rest on them.
- impact: "already visible" if the data moved after the news in a way the specialists tie to it; "expected" if it is \
announced or under way and they expect a move; "none visible" if they found no effect; "unclear" if the evidence does \
not settle it.
- causes: the ways the news shows, or will show, in the data (one per mechanism), ranked by how well the evidence \
supports them.
- If specialists disagree, say so in disagreements; otherwise write "none".
- Plain English, short sentences."""

NEWS_CONCLUSION_SCHEMA = {
    **CONCLUSION_SCHEMA,
    "properties": {
        **CONCLUSION_SCHEMA["properties"],
        "headline": {"type": "string", "description": "One sentence: what the news means for the data."},
        "impact": {"type": "string", "enum": ["already visible", "expected", "none visible", "unclear"]},
        "impact_detail": {"type": "string", "description": "Where, when and how much, with citations; or why nothing is seen."},
    },
    "required": CONCLUSION_SCHEMA["required"] + ["impact", "impact_detail"],
}


def _evidence_block(items: list[dict]) -> str:
    return "\n".join(f"{e['cite']} {e['title']}: {e['text']}" for e in items)


def _change_block(lead: dict, story: list[dict]) -> str:
    label = D.DETECTORS.get(lead["detector"], (lead["detector"], ""))
    days = f"{lead['day_from']} to {lead['day_to']}" if lead.get("day_from") else ""
    lines = ["CHANGE [1]", lead["title"], lead["detail"],
             f"Days: {days} (year included; today is {date.today().isoformat()})." if days else "",
             f"Technique: {label[0]}. {label[1]} Rarity: {D.rarity(lead['every_days'], lead['beyond'], lead['history_days'])}."]
    others = [f for f in story if f["id"] != lead["id"]]
    if others:
        lines.append("Other changes in the same story:")
        lines += [f"- {f['title']} ({D.rarity(f['every_days'], f['beyond'], f['history_days'])})" for f in others[:6]]
    return "\n".join(x for x in lines if x)


_CITE = re.compile(r"\[\s*\d+(?:\s*[,;]\s*(?:\d+|[A-Za-z ]+))*\s*\]")


def _check(texts: dict[str, str], pool: list[str]) -> dict:
    """Numbers each text uses that appear nowhere in the evidence, the change or a tool result."""
    have = set()
    for p in pool:
        have.update(numbers_in(p))
    out = {}
    for who, text in texts.items():
        text = _CITE.sub(" ", text or "")  # [3] or [1, 2] are source markers, not numbers
        bad = [n for n in dict.fromkeys(numbers_in(text)) if not _close(n, have)]
        if bad:
            out[who] = bad[:12]
    return {"unverified_numbers": out, "ok": not out}


def run(inv_id: int) -> dict:
    with db.pool.connection() as conn:
        row = conn.execute("""UPDATE investigations SET status = 'running', started_at = now(), error = NULL
                              WHERE id = %s AND status IN ('queued', 'failed', 'done') RETURNING id""", (inv_id,)).fetchone()
    if not row:
        return {"id": inv_id, "status": "busy"}
    inv = _rows("SELECT * FROM investigations WHERE id = %s", (inv_id,))[0]
    try:
        out = _run(inv)
        status, err = "done", None
    except Exception as e:
        log.exception("investigation %s failed", inv_id)
        out, status, err = {}, "failed", f"{type(e).__name__}: {str(e)[:300]}"
    with db.pool.connection() as conn:
        conn.execute("""UPDATE investigations SET status = %s, error = %s, evidence = %s, agents = %s, conclusion = %s,
                               sources = %s, checks = %s, provider = %s, model = %s, finished_at = now() WHERE id = %s""",
                     (status, err, Jsonb(out.get("evidence")), Jsonb(out.get("agents")), Jsonb(out.get("conclusion")),
                      Jsonb(out.get("sources")), Jsonb(out.get("checks")), out.get("provider"), out.get("model"), inv_id))
    return {"id": inv_id, "status": status, "error": err}


def _run(inv: dict) -> dict:
    provider = llm.get()
    if provider is None:
        raise RuntimeError("no hosted LLM is configured (GEMINI_API_KEY or ANTHROPIC_API_KEY)")
    tg = inv["target"]
    t = E.Target(tg["a"], tg["b"], tg["kind"], tg["name"], tg["unit"], tg["category"], date.fromisoformat(tg["day_from"]),
                 date.fromisoformat(tg["day_to"]), tg["findings"], tg.get("signal") or tg["a"])
    bundle = E.Bundle(t)
    src = _Sources()
    evidence: dict[str, dict] = {}
    if inv.get("news_id"):   # a news item: do the data show it, or what will it change?
        item = _rows("SELECT * FROM news_items WHERE id = %s", (inv["news_id"],))
        if not item:
            raise RuntimeError("the news item this check was about no longer exists")
        item = item[0]
        nd = _rows("SELECT * FROM news_decisions WHERE id = %s", (inv["news_decision_id"],)) if inv.get("news_decision_id") else []
        change = news_laya.news_block(item, nd[0] if nd else {})
        pub = item.get("published_at")
        src.add(f"news:{item['id']}", "news", item["title"], item.get("url"), pub.date().isoformat() if pub else None, item["source"])
        pool: list[str] = [change]
        days = [t.day_from, t.day_to, date.today()] + ([pub.date()] if pub else [])
        agent_system, lead_system, schema = NEWS_AGENT_SYSTEM, NEWS_LEAD_SYSTEM, NEWS_CONCLUSION_SCHEMA
    else:
        story = _rows("SELECT * FROM findings WHERE id = ANY(%s) ORDER BY every_days DESC", (t.findings,))
        lead = next((f for f in story if f["id"] == inv["finding_id"]), story[0] if story else None)
        if lead is None:
            raise RuntimeError("the change this investigation was about no longer exists")
        src.add(f"finding:{lead['id']}", "data", f"Detector finding: {lead['title']}", None, lead["day_to"].isoformat(),
                "Grid Intel detectors")
        pool = [lead["title"], lead["detail"]] + [f["title"] for f in story]
        days = [lead["day_from"], lead["day_to"], date.today()]
        change = _change_block(lead, story)
        agent_system, lead_system, schema = AGENT_SYSTEM, LEAD_SYSTEM, CONCLUSION_SCHEMA
    pool.append(" ".join(str(x) for d in days for x in (d.year, d.month, d.day)))
    lock = threading.Lock()

    def add(product: str, series: str | None = None, who: str = "laya") -> dict:
        e = bundle.get(product, series)
        with lock:
            if e["key"] not in evidence:
                cite = src.add(f"evidence:{e['key']}", "data", e["title"], None, t.day_to.isoformat(), "Grid Intel statistics")
                evidence[e["key"]] = {**e, "cite": cite, "requested_by": who}
                pool.append(e["text"])
            return evidence[e["key"]]

    plan = inv["plan"] or []
    known = {a["id"]: a for a in agent_reg.all_agents()}
    plan = [p for p in plan if p["id"] in known] or [{"id": "statistician", "evidence": ["window"], "question": ""}]
    add("window")
    for p in plan:
        for prod in p["evidence"]:
            if prod in E.PRODUCTS:
                add(prod)

    def one(p: dict) -> dict:
        a = known[p["id"]]
        mine = [evidence[k] for k in [f"{prod}:{t.a}" for prod in ["window"] + p["evidence"]] if k in evidence]

        def get_evidence(product: str, series_id: str = "") -> dict:
            if product not in E.PRODUCTS:
                return {"error": f"product must be one of {list(E.PRODUCTS)}"}
            e = add(product, series_id or None, a["id"])
            return {"cite": e["cite"], "title": e["title"], "text": e["text"]}

        specs = [s for s in tools.make_tools(src) if s.name in AGENT_TOOLS]
        for s in specs:  # keep every tool result, so the numbers the agent quotes can be checked
            s.fn = _recording(s.fn, pool, lock)
        specs.append(llm.ToolSpec(
            "get_evidence", "Compute an evidence product (statistics and a plot) for the change's graph or another graph: "
            + "; ".join(f"{k}: {d}" for k, (_, d) in E.PRODUCTS.items()),
            {"type": "object", "properties": {"product": {"type": "string", "enum": list(E.PRODUCTS)},
                                              "series_id": {"type": "string", "description": "another graph's id; empty = the change's graph"}},
             "required": ["product"]}, get_evidence))
        system = agent_system.format(name=a["name"], specialty=a["specialty"], steps=config.AGENT_MAX_STEPS)
        prompt = (f"{change}\n\nQUESTION FROM LAYA\n{p.get('question') or 'What does this change show, and what most likely explains it?'}"
                  f"\n\nEVIDENCE\n{_evidence_block(mine)}")
        t0 = time.monotonic()
        try:
            r = provider.run_tools(system, [{"role": "user", "content": prompt}], specs, max_steps=config.AGENT_MAX_STEPS)
            text, steps, model, err = r.text.strip(), [s.__dict__ for s in r.steps], r.model, None
        except llm.LLMError as e:
            text, steps, model, err = "", [], None, str(e)
        return {"id": a["id"], "name": a["name"], "question": p.get("question"), "evidence": [e["key"] for e in mine],
                "text": text, "steps": steps, "model": model, "ms": int((time.monotonic() - t0) * 1000), "error": err}

    with ThreadPoolExecutor(max_workers=3) as ex:
        results = list(ex.map(one, plan))
    answered = [r for r in results if r["text"]]
    if not answered:
        raise RuntimeError("no agent answered: " + "; ".join(r["error"] or "empty" for r in results))
    ev_list = "\n".join(f"{e['cite']} {e['title']}" for e in evidence.values())
    lead_prompt = (f"{change}\n\nEVIDENCE LIST\n{ev_list}\n\nSPECIALISTS\n"
                   + "\n\n".join(f"## {r['name']} (id {r['id']})\nQuestion: {r['question']}\n{r['text']}" for r in answered))
    meta: dict = {}
    conclusion = provider.json(lead_system, lead_prompt, schema, meta=meta)
    texts = {r["id"]: r["text"] for r in answered}
    texts["lead"] = " ".join([conclusion.get("headline", ""), conclusion.get("what_happened", ""), conclusion.get("impact_detail", ""),
                              " ".join(c.get("support", "") + " " + c.get("cause", "") for c in conclusion.get("causes", []))])
    checks = _check(texts, pool)
    return {"evidence": list(evidence.values()), "agents": results, "conclusion": conclusion, "sources": src.items,
            "checks": checks, "provider": provider.name, "model": meta.get("model") or getattr(provider, "model", None)}


def _recording(fn, pool: list[str], lock: threading.Lock):
    def wrapped(**kw):
        out = fn(**kw)
        with lock:
            pool.append(json.dumps(out, default=str, ensure_ascii=False)[:20000])
        return out
    return wrapped


def run_queued(limit: int = 2) -> tuple[int, list[str]]:
    """Collector job: run the oldest queued investigations."""
    done, errors = 0, []
    for r in _rows("SELECT id FROM investigations WHERE status = 'queued' ORDER BY created_at LIMIT %s", (limit,)):
        res = run(r["id"])
        if res["status"] == "done":
            done += 1
        elif res.get("error"):
            errors.append(f"investigation {r['id']}: {res['error']}")
    return done, errors


def latest(alert_id: int) -> dict | None:
    r = _rows("SELECT * FROM investigations WHERE alert_id = %s ORDER BY id DESC LIMIT 1", (alert_id,))
    return r[0] if r else None
