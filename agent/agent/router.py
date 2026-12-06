"""Ask routing: pick the 2-3 tools a question needs, so the answer model chooses less.

Code rules first (keywords, company names from the database). The small model is asked only when the rules
are unsure (no intent matched, or more than MAX_INTENTS). The output is a fixed list of intents; each intent
maps to 2-3 tools; search_documents is always added as a fallback.
"""
from __future__ import annotations

import json
import re

from . import llm

INTENTS = {
    "extreme":  (["top_values", "daily_stats"], "highest / lowest / peak values in a period"),
    "value_at": (["value_at", "latest_values"], "the value at one time, or the latest value"),
    "average":  (["daily_stats", "market_stats"], "daily averages"),
    "stats":    (["market_stats", "daily_stats"], "percentiles, median, spread, unusual / volatile days"),
    "chart":    (["make_chart", "daily_stats"], "a chart, plot, trend or distribution"),
    "topic":    (["topic_timeline", "graph_lookup"], "deadlines, consultations, decisions, dates of effect"),
    "company":  (["company_positions", "graph_lookup"], "what a company wants, proposes, supports or opposes"),
    "facts":    (["graph_lookup", "topic_timeline"], "who fined / decided / approved what, and when"),
    "why":      (["search_documents", "graph_lookup"], "why something happened; causes; explanations"),
    "documents": (["search_documents"], "what a regulator or document says"),
    "outage":   (["outages_active", "market_stats"], "outages, unavailable units or grid elements, forced / planned"),
}
FALLBACK = "search_documents"
MAX_INTENTS = 3

W = lambda *ws: re.compile(r"(?<![\w-])(?:" + "|".join(ws) + r")(?![\w-])", re.I)
RULES = [   # (intent, pattern); order = priority when more than MAX_INTENTS match
    ("chart", W(r"chart", r"plot", r"graph of", r"visuali[sz]e", r"distribution", r"trend", r"show me")),
    ("stats", W(r"percentile", r"\d+(?:st|nd|rd|th) percentile", r"median", r"p\d\d", r"spread", r"volatil\w*",
                r"unusual", r"anomal\w*", r"calm", r"standard deviation", r"stddev", r"regime")),
    ("extreme", W(r"highest", r"lowest", r"max(?:imum)?", r"min(?:imum)?", r"peak\w*", r"record", r"top \d+",
                  r"spike\w*", r"extreme\w*")),
    ("average", W(r"average", r"mean", r"daily avg")),
    ("value_at", W(r"at \d{1,2}[:h]\d{2}", r"current\w*", r"latest", r"right now", r"now", r"yesterday", r"today")),
    ("topic", W(r"deadline\w*", r"consultation\w*", r"coming up", r"upcoming", r"due", r"closes?", r"until when",
                r"appl(?:y|ies) from", r"effective", r"date of effect", r"transposition", r"timeline")),
    ("company", W(r"compan(?:y|ies)", r"propos\w*", r"position\w*", r"stance", r"lobby\w*", r"statement\w*")),
    ("facts", W(r"fined?", r"fines", r"fining", r"penalt\w*", r"sanction\w*", r"decid\w*", r"decision\w*",
                r"approv\w*", r"who", r"regulator\w*", r"connected to")),
    ("why", W(r"why", r"cause\w*", r"reason\w*", r"explain\w*", r"because", r"due to", r"what changed")),
    ("outage", W(r"outages?", r"unavailab\w*", r"forced", r"tripp?ed", r"UMMs?", r"urgent market messages?",
                 r"maintenance", r"offline", r"down for")),
    ("documents", W(r"report\w*", r"publication\w*", r"document\w*", r"said", r"says?", r"note", r"according",
                    r"study", r"paper", r"news")),
]
DATA_WORDS = W(r"price\w*", r"imbalance", r"EUR/MWh", r"MW", r"system imbalance", r"activation")
ELSEWHERE = W(r"German\w*", r"Germany", r"Netherlands", r"Dutch", r"France", r"French", r"NL", r"DE", r"FR",
              r"Austria\w*", r"Spain", r"Spanish", r"Ital\w+", r"UK", r"British", r"Nordic")
NOTE_ELSEWHERE = ("The market data covers Belgium (Elia) only. This question is about another country or market: "
                  "if no tool returns data for it, say you do not have that data; never give Belgian values instead.")

PROMPT = """Classify an energy-market question into 1-3 intents from this list (JSON only):
{intents}
Return {{"intents":["..."]}}."""


def _company_names(conn) -> list[str]:
    try:
        return [n for (n,) in conn.execute("""
            SELECT name FROM companies WHERE org_type = 'company'
            UNION SELECT a.alias FROM entity_aliases a JOIN companies c ON c.id = canonical_entity(a.entity_id)
            WHERE c.org_type = 'company'""") if n and len(n) >= 3]
    except Exception:           # routing must never fail an answer
        conn.rollback()
        return []


def _topic_words(conn) -> list[str]:
    try:
        out = []
        for key, name, kws in conn.execute("SELECT key, name, keywords FROM topics WHERE key <> 'other'"):
            out += [key, name, *(kws or [])]
        return [w for w in out if w and len(w) >= 3]
    except Exception:
        conn.rollback()
        return []


def by_rules(question: str, company_names: list[str], topic_words: list[str] = ()) -> tuple[list[str], dict]:
    hits: dict[str, list[str]] = {}
    for intent, pat in RULES:
        found = [m.group(0) for m in pat.finditer(question)]
        if found:
            hits[intent] = found
    for n in company_names:             # a company named in the question
        pat = re.compile(r"(?<![\w-])" + re.escape(n) + r"(?![\w-])", 0 if n.isupper() else re.I)
        if pat.search(question):
            hits.setdefault("company", []).append(n)
    if "facts" in hits and "topic" not in hits:     # "what did CREG decide on the CRM": dated decisions too
        for w in topic_words:
            pat = re.compile(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", 0 if w.isupper() else re.I)
            if pat.search(question):
                hits["topic"] = [w]
                break
    if not hits and DATA_WORDS.search(question):
        hits["value_at"] = [DATA_WORDS.search(question).group(0)]
        hits["extreme"] = hits["value_at"]
    order = [i for i, _ in RULES]
    if "why" in hits:                   # "why did the price spike": the spike is the subject, not the ask
        hits.pop("extreme", None)
    intents = sorted(hits, key=order.index)
    return intents, hits


def tools_for(intents: list[str]) -> list[str]:
    out = []
    for i in intents:
        out += [t for t in INTENTS[i][0] if t not in out]
    return out + ([FALLBACK] if FALLBACK not in out else [])


def route(conn, question: str, log=None, run_id=None) -> dict:
    """{intents, tools, method, evidence, notes}. log(conn, run_id, step, label, usage) records a model call."""
    intents, hits = by_rules(question, _company_names(conn), _topic_words(conn))
    method = "rules"
    if not intents or len(intents) > MAX_INTENTS:
        try:
            msg, u = llm.chat([{"role": "system", "content": PROMPT.format(
                intents="\n".join(f"- {k}: {v[1]}" for k, v in INTENTS.items()))},
                {"role": "user", "content": question}], max_tokens=300)
            if log:
                log(conn, run_id, 0, f"route {question[:80]}", u)
            picked = [i for i in json.loads(re.search(r"\{.*\}", msg["content"], re.S).group(0)).get("intents", [])
                      if i in INTENTS][:MAX_INTENTS]
            if picked:
                intents, method = picked, "model"
        except Exception:
            pass
        if method != "model":
            intents, method = (intents[:MAX_INTENTS] or ["documents", "value_at"]), "fallback"
    notes = [NOTE_ELSEWHERE] if ELSEWHERE.search(question) else []
    return {"intents": intents, "tools": tools_for(intents), "method": method,
            "evidence": {k: v[:5] for k, v in hits.items()}, "notes": notes}
