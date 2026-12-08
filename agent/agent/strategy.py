"""Strategic Impact Intelligence: what the verified intel means for a TSO's business (Elia Group and peers).

  python -m agent strategy run [--window 45] [--narratives 12] [--estimate]
  python -m agent strategy show [--kind risk|opportunity|watch]

Input: the intel cards (cards.py), i.e. everything the other agents found and verified, each with its source. No new
data is collected and no separate graph is built. One run:

  1. pick the cards that can matter (market flags, not routine daily statistics; outages / news / regulation /
     companies / procurement / technology / geopolitics / financial facts) in the last --window days, plus upcoming
     deadlines
  2. IMPACT, by code: named rules map each card to business areas (CAPEX/OPEX, procurement and supply chain,
     regulatory compliance, infrastructure development, grid capacity, project delivery, financing, energy security)
     and to generic TSO functions that usually own them. Every rule that fired is stored with the item.
  3. CROSS-SOURCE, by code: cards that share a topic or an organisation across two or more agents / publishers in
     the window, and market flags on the same day as a new outage, become one pattern. A grouping is a
     co-occurrence, never a cause, and is labelled 'inferred'.
  4. RISK / OPPORTUNITY, by code: signal words and card kinds decide risk / opportunity / watch; severity,
     confidence (how many independent publishers and agents agree) and time horizon each come with their reason.
  5. NARRATIVE, small model, only for the top --narratives items: why it matters to a TSO like Elia, what could
     happen next, and what the responsible function could look into. Checked by code like the digest estimate:
     it must cite the cards it uses, may not add numbers that are not in them, and must use cautious words. A
     narrative that fails a check is stored as rejected and not shown. Cached by evidence set: never paid twice.

Never computed or asked: euro exposure, internal Elia data, org charts. Departments are generic TSO functions.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
import uuid
from decimal import Decimal

from psycopg.types.json import Jsonb

from . import cards as cards_mod
from . import estimate, llm

UTC = dt.timezone.utc
PROMPT_VERSION = "strategy v4"
DUMP = {"dumps": lambda o: json.dumps(o, default=str)}

AREAS = {
    "capex_opex": "CAPEX and OPEX",
    "procurement": "Procurement and supply chain",
    "regulatory": "Regulatory compliance",
    "infrastructure": "Infrastructure development",
    "grid_capacity": "Grid capacity",
    "project_delivery": "Project delivery",
    "financing": "Financing",
    "energy_security": "Energy security",
}
DEPARTMENTS = ("Regulatory affairs", "System operations", "Market operations (balancing)", "Grid development",
               "Asset management", "Procurement", "Finance and treasury", "Strategy and public affairs",
               "Security (cyber and physical)")


def _kw(*words: str) -> re.Pattern:
    return re.compile(r"(?<![\w-])(?:" + "|".join(words) + r")(?![\w-])", re.I)


KW_SUPPLY = _kw("transformers?", "cables?", "suppliers?", "supply chains?", "shortages?", "lead times?",
                "critical (?:raw )?materials?", "copper", "aluminium", "rare earths?", "export controls?",
                "sanctions?", "import duties", "steel")
KW_INFRA = _kw("interconnectors?", "substations?", "HVDC", "offshore grid", "transmission lines?", "corridors?",
               "Ventilus", "Boucle du Hainaut", "Princess Elisabeth Island", "MOG ?II", "Nautilus", "TritonLink",
               "poste", "ligne", "hoogspanningslijn")
KW_CONNECT = _kw("grid connections?", "connection requests?", "connection queue", "flexible access",
                 "raccordements?", "aansluitingen?", "grid capacity", "hosting capacity", "congestion")
KW_DELIVERY = _kw("delays?", "delayed", "permits?", "permitting", "postponed?", "commissioning", "budget increases?",
                  "cost overruns?", "augmentations? du budget", "vergunning")
KW_FIN = _kw("bonds?", "loans?", "EIB", "ratings?", "WACC", "rates? of return", "capital increase", "financing",
             "investment plan", "dividends?", "green bonds?", "equity")
KW_SECURITY = _kw("adequacy", "security of supply", "blackouts?", "gas supply", "LNG", "cyber ?attacks?",
                  "sabotage", "subsea cables?", "drones?", "load shedding")
KW_TARIFF = _kw("tarif\\w*", "tariffs?", "nettarieven", "grid fees?")
KW_RISK = _kw("spikes?", "volatile", "extreme", "unusual", "forced", "fines?", "fined", "penalt\\w+", "sanctions?",
              "delays?", "delayed", "shortages?", "cyber ?attacks?", "attacks?", "sabotage", "outages?", "concern\\w*",
              "opposes?", "warns?", "risks?", "increases? in costs?", "budget increases?", "cost overruns?", "war",
              "conflict", "disruptions?", "curtail\\w*")
KW_OPP = _kw("funding", "grants?", "subsid\\w+", "cost (?:reduction|decline)s?", "cheaper", "record low",
             "supports?", "welcomes?", "agreement", "awarded", "partnership", "approved", "open-source",
             "new capacity", "commissioned", "innovation", "pilot")

# (area, rule name, departments, test(card, text, topics) -> bool). Read top to bottom; every rule that fires is kept.
RULES = [
    ("capex_opex", "balancing price or volume flag (aFRR / mFRR / FCR / imbalance): balancing procurement cost",
     ["Market operations (balancing)", "Finance and treasury"],
     lambda c, t, tp: c["category"] == "market" and bool(tp & {"afrr", "mfrr", "fcr", "balancing"})),
    ("capex_opex", "network tariffs: what can be recovered from grid users",
     ["Regulatory affairs", "Finance and treasury"], lambda c, t, tp: "tariffs" in tp or bool(KW_TARIFF.search(t))),
    ("capex_opex", "equipment tender or award: price and scope of grid assets",
     ["Procurement", "Finance and treasury"], lambda c, t, tp: c["category"] == "infrastructure"),
    ("capex_opex", "published financial figure", ["Finance and treasury"],
     lambda c, t, tp: c["category"] == "financial"),
    ("procurement", "grid equipment tender (TED)", ["Procurement"], lambda c, t, tp: c["category"] == "infrastructure"),
    ("procurement", "supply-chain words (transformers, cables, materials, sanctions ...)", ["Procurement"],
     lambda c, t, tp: bool(KW_SUPPLY.search(t))),
    ("procurement", "geopolitics: trade, sanctions or critical materials", ["Procurement", "Strategy and public affairs"],
     lambda c, t, tp: c["category"] == "geopolitics" and bool(tp & {"critical_materials", "sanctions_trade"})),
    ("regulatory", "regulator decision, deadline or consultation", ["Regulatory affairs"],
     lambda c, t, tp: c["category"] == "regulatory"),
    ("regulatory", "regulated topic (REMIT, network codes, cybersecurity, tariffs, capacity mechanism)",
     ["Regulatory affairs"], lambda c, t, tp: bool(tp & {"remit", "network_codes", "cybersecurity", "tariffs", "crm"})),
    ("regulatory", "a stakeholder's stated position on a regulated topic", ["Regulatory affairs",
                                                                            "Strategy and public affairs"],
     lambda c, t, tp: c["category"] == "companies"),
    ("infrastructure", "grid technology, offshore wind or HVDC", ["Grid development"],
     lambda c, t, tp: bool(tp & {"grid_tech", "offshore_hvdc"})),
    ("infrastructure", "infrastructure words (interconnector, substation, HVDC, named projects)", ["Grid development"],
     lambda c, t, tp: bool(KW_INFRA.search(t))),
    ("grid_capacity", "congestion or cross-border flows", ["System operations", "Grid development"],
     lambda c, t, tp: "congestion" in tp),
    ("grid_capacity", "generation unit or grid element unavailable", ["System operations", "Asset management"],
     lambda c, t, tp: c["category"] == "outages"),
    ("grid_capacity", "load growth drivers (demand, electrification, storage, flexibility)", ["Grid development",
                                                                                            "System operations"],
     lambda c, t, tp: bool(tp & {"demand", "electrification", "storage", "flexibility"})),
    ("grid_capacity", "connection words (grid connection, flexible access, raccordement ...)", ["Grid development"],
     lambda c, t, tp: bool(KW_CONNECT.search(t))),
    ("project_delivery", "tender with a deadline", ["Procurement", "Grid development"],
     lambda c, t, tp: c["category"] == "infrastructure" and "deadline" in (c.get("headline") or "")),
    ("project_delivery", "delivery words (delay, permit, commissioning, budget increase ...)", ["Grid development"],
     lambda c, t, tp: bool(KW_DELIVERY.search(t))),
    ("financing", "financial fact", ["Finance and treasury"], lambda c, t, tp: c["category"] == "financial"),
    ("financing", "financing words (bond, loan, EIB, rating, rate of return ...)", ["Finance and treasury"],
     lambda c, t, tp: bool(KW_FIN.search(t))),
    ("energy_security", "geopolitical signal", ["Strategy and public affairs", "Security (cyber and physical)"],
     lambda c, t, tp: c["category"] == "geopolitics"),
    ("energy_security", "forced outage", ["System operations"], lambda c, t, tp: c["kind"] == "outage_forced"),
    ("energy_security", "adequacy, nuclear, gas supply or attack words", ["System operations",
                                                                         "Security (cyber and physical)"],
     lambda c, t, tp: bool(tp & {"crm", "nuclear", "cybersecurity", "infrastructure_security"})
     or bool(KW_SECURITY.search(t))),
]

SEV = {"major": 3, "notable": 2, "info": 1}
GENERIC_TOPICS = {"other", "technology", "geopolitics", "outages"}


# ---------------------------------------------------------------- 1. which cards
def _text(c: dict) -> str:
    return f"{c.get('title') or ''} {c.get('headline') or ''} {c.get('text') or ''}"


def _when(c: dict) -> dt.datetime | None:
    w = c.get("happened_at")
    if isinstance(w, str):
        w = dt.datetime.fromisoformat(w)
    if isinstance(w, dt.date) and not isinstance(w, dt.datetime):
        w = dt.datetime.combine(w, dt.time(), UTC)
    return w.replace(tzinfo=w.tzinfo or UTC) if w else None


def relevant(c: dict, now: dt.datetime, window_days: int) -> bool:
    """Pure. Cards that can matter for business impact, in the window (future dates: up to 90 days ahead)."""
    if c.get("status") != "verified" or c["category"] == "summary":
        return False
    w = _when(c)
    if w is None or w < now - dt.timedelta(days=window_days) or w > now + dt.timedelta(days=90):
        return False
    if c["category"] == "market":            # daily / monthly statistics are routine: only flagged days
        return c["kind"] == "market_flag" and c["severity"] in ("major", "notable")
    if c["category"] == "outages":
        return c["severity"] in ("major", "notable")
    if c["category"] == "gridmix":
        return c["severity"] in ("major", "notable")
    return True


def topics_of(c: dict, topic_words: dict[str, re.Pattern]) -> tuple[set[str], bool]:
    """The card's own topic tags; if it has none, topics whose keywords appear in it (by code). -> (topics, by_kw)"""
    tp = set((c.get("tags") or {}).get("topics") or [])
    if tp:
        return tp, False
    t = _text(c)
    return {k for k, p in topic_words.items() if p.search(t)}, True


def topic_patterns(conn) -> tuple[dict[str, re.Pattern], dict[str, str]]:
    pats, names = {}, {}
    for key, name, kws in conn.execute("SELECT key, name, keywords FROM topics WHERE key <> 'other'"):
        names[key] = name
        parts = [re.escape(k) if (k.isupper() and " " not in k) else f"(?i:{re.escape(k)})" for k in kws or []
                 if len(k) >= 3]
        if parts:
            pats[key] = re.compile(r"(?<![\w-])(?:" + "|".join(parts) + r")(?![\w-])")
    return pats, names


# ---------------------------------------------------------------- 2. impact
def impact_of(c: dict, tp: set[str]) -> tuple[dict[str, list[str]], set[str]]:
    """Pure. {area: [rules that fired]} and the generic functions they point to."""
    t = _text(c)
    areas: dict[str, list[str]] = {}
    depts: set[str] = set()
    for area, name, dl, test in RULES:
        try:
            hit = test(c, t, tp)
        except Exception:
            hit = False
        if hit:
            areas.setdefault(area, []).append(name)
            depts.update(dl)
    return areas, depts


# ---------------------------------------------------------------- 3. cross-source patterns
def clusters(picked: list[dict], now: dt.datetime) -> list[dict]:
    """Pure. Groups of cards: a topic or an organisation seen by 2+ agents (categories) and 2+ publishers, and market
    flags on the day an outage started. Each group: {pattern, key, label, cards, links}."""
    out = []
    by_topic: dict[str, list[dict]] = {}
    by_comp: dict[int, list[dict]] = {}
    for c in picked:
        for t in c["_topics"] - GENERIC_TOPICS:
            by_topic.setdefault(t, []).append(c)
        for cid in (c.get("tags") or {}).get("companies") or []:
            by_comp.setdefault(cid, []).append(c)

    def spread(cs):
        return len({c["category"] for c in cs}), len({s["publisher"] for c in cs for s in c.get("sources") or []})

    for t, cs in by_topic.items():
        cats, pubs = spread(cs)
        if len(cs) >= 3 and cats >= 2 and pubs >= 2:
            out.append({"pattern": "topic_cluster", "key": f"topic:{t}", "topic": t, "cards": cs,
                        "links": [{"type": "shared_topic", "value": t, "cards": len(cs), "categories": cats,
                                   "publishers": pubs, "status": "inferred",
                                   "why": "the cards share this topic (tag or keyword); co-occurrence, not a cause"}]})
    for cid, cs in by_comp.items():
        cats, pubs = spread(cs)
        if len(cs) >= 2 and (cats >= 2 or pubs >= 2):
            out.append({"pattern": "company_cluster", "key": f"company:{cid}", "company_id": cid, "cards": cs,
                        "links": [{"type": "shared_organisation", "value": cid, "cards": len(cs), "categories": cats,
                                   "publishers": pubs, "status": "inferred",
                                   "why": "the cards name the same organisation; co-occurrence, not a cause"}]})
    flags = [c for c in picked if c["kind"] == "market_flag"]
    by_market: dict[str, list[dict]] = {}
    for f in flags:                           # unusual market days on one topic (e.g. balancing prices): one pattern
        for t in sorted(f["_topics"] - GENERIC_TOPICS)[:1] or ["market"]:
            by_market.setdefault(t, []).append(f)
    for t, cs in by_market.items():
        if len(cs) >= 2:
            out.append({"pattern": "market_cluster", "key": f"market:{t}", "topic": t, "cards": cs,
                        "links": [{"type": "same_market_topic", "value": t, "cards": len(cs),
                                   "series": len({(c.get('ref') or {}).get('series') for c in cs}), "status": "inferred",
                                   "why": "unusual days of related market series in the same window; they may share a "
                                          "driver, which these data do not show"}]})
    starts = [c for c in picked if c["category"] == "outages"]
    for f in flags:
        day = _when(f).date()
        same = [o for o in starts if abs((_when(o).date() - day).days) <= 0]
        if same:
            out.append({"pattern": "same_day", "key": f"day:{day}:{f['id']}", "cards": [f, *same],
                        "links": [{"type": "same_day", "value": str(day), "status": "inferred",
                                   "why": "a flagged market day and an outage that started that day; they happened "
                                          "together, which does not show that one caused the other"}]})
    return out


# ---------------------------------------------------------------- 4. risk / opportunity, severity, confidence, horizon
def classify(cs: list[dict], now: dt.datetime) -> dict:
    """Pure. kind, severity, confidence, horizon, score, each with the reasons that decided it."""
    risk, opp = [], []
    for c in cs:                              # at most one risk and one opportunity signal per card
        t = _text(c)
        nr, no = len(risk), len(opp)
        if c["kind"] in ("outage_forced",) or c["category"] == "geopolitics":
            risk.append(f"{c['kind']}: {c['title'][:60]}")
        elif c.get("headline") in ("opposes", "concerned"):
            risk.append(f"stance {c['headline']}: {c['title'][:60]}")
        elif c["kind"] == "consultation_open":
            opp.append(f"open consultation, a chance to shape the outcome: {c['title'][:60]}")
        elif c.get("headline") in ("supports",):
            opp.append(f"stance supports: {c['title'][:60]}")
        m_r, m_o = KW_RISK.search(t), KW_OPP.search(t)
        if m_r and len(risk) == nr:
            risk.append(f"'{m_r.group(0)}' in {c['title'][:50]}")
        if m_o and len(opp) == no:
            opp.append(f"'{m_o.group(0)}' in {c['title'][:50]}")
    kind = "risk" if len(risk) > len(opp) else "opportunity" if len(opp) > len(risk) else "watch"

    top = max(SEV.get(c["severity"], 1) for c in cs)
    cats = {c["category"] for c in cs}
    pubs = {s["publisher"] for c in cs for s in c.get("sources") or []}
    soon = [c for c in cs if (w := _when(c)) and now <= w <= now + dt.timedelta(days=14)]
    pts = top * 2 + min(len(cats), 3) + (2 if soon else 0) + (1 if len(cs) >= 5 else 0)
    severity = "high" if pts >= 8 else "medium" if pts >= 5 else "low"
    sev_why = [f"highest card severity: {max(cs, key=lambda c: SEV.get(c['severity'], 1))['severity']}",
               f"{len(cats)} agent(s): {', '.join(sorted(cats))}", f"{len(cs)} card(s)"]
    if soon:
        sev_why.append(f"{len(soon)} date(s) within 14 days")

    confidence = "high" if len(pubs) >= 3 and len(cats) >= 2 else "medium" if len(pubs) >= 2 or top == 3 else "low"
    conf_why = (f"{len(pubs)} independent publisher(s), {len(cats)} agent(s). Confidence is about the pattern and its "
                "relevance; each fact itself was verified by the agent that found it.")

    future = [w for c in cs if (w := _when(c)) and w > now]
    if soon or cats & {"market", "outages"} or any(c["kind"] == "consultation_open" for c in cs):
        horizon, h_why = "now", "market or outage data, or a date within the next weeks"
    elif cats & {"regulatory", "infrastructure", "companies", "financial", "news", "geopolitics"} or future:
        horizon, h_why = "months", "regulation, procurement, stakeholder or geopolitical developments"
    else:
        horizon, h_why = "years", "technology and structural trends"
    score = pts + (1 if confidence == "high" else 0) + (0.5 if kind != "watch" else 0)
    return {"kind": kind, "severity": severity, "confidence": confidence, "horizon": horizon, "score": score,
            "rationale": {"kind": {"risk_signals": risk[:6], "opportunity_signals": opp[:6]},
                          "severity": sev_why, "confidence": conf_why, "horizon": h_why}}


# ---------------------------------------------------------------- 5. narrative (model, checked, cached)
NARRATIVE = """You support strategy work at a European electricity transmission system operator (TSO), such as Elia
Group (Belgium; also 50Hertz in Germany). A TSO runs the high-voltage ELECTRICITY grid and balances it; it does not
operate gas networks, LNG terminals or power plants. Link gas, fuel or plant news to the TSO only through electricity
(prices, adequacy, balancing, grid connections, flows). Below are VERIFIED CARDS (facts with sources) that code grouped together.
Return JSON only:
{"why": "1-2 sentences: why this may matter to a TSO like Elia",
 "next": "1 sentence: what could happen next",
 "consider": [{"department": "one of DEPARTMENTS", "action": "one full sentence starting with a verb", "cards": ["C2"]}],
 "cards": ["C1", ...]}
Example consider item: {"department": "Regulatory affairs", "action": "Review the draft decision and check which
connection rules it changes [C2]", "cards": ["C2"]}
Rules: this is interpretation, not fact: use may / could / might in "why" and "next". Cite cards right after each
sentence and action, like [C1][C3], using only the labels given. Do not add any number, date, amount or name that is
not in the cards you cite. Never claim knowledge of Elia's internal plans, costs, contracts or organisation, and
never estimate money. 2-3 "consider" items, each for a department from the list.
DEPARTMENTS: {departments}"""
VERB = re.compile(r"^(?:check|review|assess|audit|monitor|track|compare|confirm|prepare|consider|map|evaluate|engage|"
                  r"respond|ask|verify|follow|analyse|analyze|estimate|identify|brief|watch|screen|test|update|"
                  r"coordinate|plan|investigate|clarify|quantify|document|discuss)\b", re.I)


def bracket_labels(s) -> str:
    """'(C3, C4)' or 'C3 and C4' -> '[C3][C4]', so a card label is never read as a number. Pure."""
    s = str(s or "")
    s = re.sub(r"\((\s*C\d+(?:\s*(?:,|and|&)\s*C\d+)*\s*)\)", lambda m: "".join(
        f"[{x}]" for x in re.findall(r"C\d+", m.group(1))), s)
    return re.sub(r"(?<![\[\w])C(\d+)(?![\]\w])", lambda m: f"[C{m.group(1)}]", s)


def narrative_key(card_ids: list[str]) -> str:
    return hashlib.md5((PROMPT_VERSION + "|" + "|".join(sorted(card_ids))).encode()).hexdigest()


def check_narrative(data: dict, alias: dict[str, str], by_id: dict[str, dict], depts: list[str]) -> str | None:
    """Pure. None if the narrative may be shown, else why not."""
    def cites(s: str) -> list[str]:
        return [alias[x] for x in re.findall(r"\[(C\d+)\]", s) if x in alias]

    for field in ("why", "next"):
        s = str(data.get(field) or "")
        if re.findall(r"\[(C\d+)\]", s) and not cites(s):
            return f"{field}: cites cards it was not given"
        why = estimate.check(re.sub(r"\[C\d+\]", "", s), cites(s), by_id)
        if why:
            return f"{field}: {why}"
    cons = data.get("consider") or []
    if not isinstance(cons, list) or not cons:
        return "no 'consider' items"
    for it in cons[:3]:
        a = str((it or {}).get("action") or "")
        if not VERB.match(a.strip()):
            return f"action does not start with a verb to look into something: {a[:60]!r}"
        if (it or {}).get("department") not in depts:
            return f"department not in the list: {(it or {}).get('department')!r}"
        c = list(dict.fromkeys(cites(a) + [alias[x] for x in (it or {}).get("cards") or [] if x in alias]))
        if len(a.split()) < 4:
            return f"action is not a sentence: {a!r}"
        if not c:
            return f"action cites no card: {a[:60]!r}"
        bad = [n for n in estimate._nums(re.sub(r"\[C\d+\]", "", a))
               if n not in set().union(*[estimate._nums(_text(by_id[x])) for x in c])]
        if bad:
            return f"action has numbers not in its cards: {bad}"
    if re.search(r"\b(?:EUR|€|million|billion|m€|k€)\b", json.dumps(data), re.I) and not any(
            re.search(r"(?:EUR|€|million|billion)", _text(c), re.I) for c in by_id.values()):
        return "mentions money that is not in the cards"
    return None


def _cite_ids(s: str, alias: dict[str, str]) -> str:
    return re.sub(r"\[(C\d+)\]", lambda m: f"[card:{alias.get(m.group(1), m.group(1))}]", s or "")


def narrate(conn, run_id: uuid.UUID, item: dict) -> tuple[str | None, float, bool]:
    """-> (narrative key or None, cost, new?). Reuses an earlier narrative for the same evidence."""
    from .__main__ import log, spent_today
    ev = item["evidence"][:8]
    ids = [c["id"] for c in ev]
    key = narrative_key(ids)
    if conn.execute("SELECT 1 FROM strategy_narratives WHERE key = %s", (key,)).fetchone():
        return key, 0.0, False
    if spent_today(conn) >= llm.DAILY_BUDGET - Decimal("0.02"):
        return None, 0.0, False
    alias = {f"C{i}": c["id"] for i, c in enumerate(ev, 1)}
    by_id = {c["id"]: c for c in ev}
    depts = item["departments"] or list(DEPARTMENTS)
    lines = "\n".join(f"[{a}] ({by_id[cid]['category']}, {str(by_id[cid].get('happened_at'))[:10]}) "
                      f"{by_id[cid]['title']} | {by_id[cid].get('headline') or ''} | {(by_id[cid].get('text') or '')[:280]}"
                      for a, cid in alias.items())
    msg, u = llm.chat([{"role": "system", "content": NARRATIVE.replace("{departments}", ", ".join(depts))},
                       {"role": "user", "content": f"PATTERN: {item['title']}\nCARDS\n{lines}"}], max_tokens=1500)
    log(conn, run_id, 1, f"strategy narrative {key}", u)
    try:
        data = json.loads(re.search(r"\{.*\}", msg["content"] or "", re.S).group(0))
        data["why"], data["next"] = bracket_labels(data.get("why")), bracket_labels(data.get("next"))
        for it in data.get("consider") or []:
            if isinstance(it, dict):
                it["action"] = bracket_labels(it.get("action"))
    except Exception:
        data, reason = {}, "no JSON in the answer"
    else:
        reason = check_narrative(data, alias, by_id, depts)
    cons = [{"department": it.get("department"), "action": _cite_ids(str(it.get("action")), alias),
             "cards": [alias[x] for x in it.get("cards") or [] if x in alias]}
            for it in (data.get("consider") or [])[:3] if isinstance(it, dict)]
    conn.execute("""INSERT INTO strategy_narratives (key, why, next, consider, card_ids, status, reason, model,
                                                     tokens_in, tokens_out, cost_usd)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (key) DO NOTHING""",
                 (key, _cite_ids(str(data.get("why") or ""), alias), _cite_ids(str(data.get("next") or ""), alias),
                  Jsonb(cons), ids, "rejected" if reason else "checked", reason, llm.MODEL, u.tokens_in,
                  u.tokens_out, u.cost))
    if reason:
        print(f"    narrative rejected: {reason}")
    return key, float(u.cost), True


# ---------------------------------------------------------------- the run
def _slim(c: dict) -> dict:
    return {k: c.get(k) for k in ("id", "category", "kind", "title", "headline", "text", "severity", "happened_at",
                                  "sources", "tags", "ref", "status")} | {"topics": sorted(c["_topics"]),
                                                                           "topics_by_keyword": c["_topics_kw"],
                                                                           "impact": c["_impact"]}


def build(conn, window_days: int = 45, now: dt.datetime | None = None) -> tuple[list[dict], int]:
    """All items of one run, best first, without narratives. -> (items, cards read). No model."""
    now = now or dt.datetime.now(UTC)
    words, tnames = topic_patterns(conn)
    all_cards = cards_mod.cards(conn, limit=5000)
    picked = []
    for c in all_cards:
        if not relevant(c, now, window_days):
            continue
        c["_topics"], c["_topics_kw"] = topics_of(c, words)
        areas, depts = impact_of(c, c["_topics"])
        if not areas:
            continue
        c["_impact"], c["_depts"] = areas, depts
        picked.append(c)
    names = dict(conn.execute("SELECT id, name FROM entities WHERE id = ANY(%s)",
                              ([i for c in picked for i in (c.get("tags") or {}).get("companies") or []],)).fetchall())
    groups = clusters(picked, now)
    grouped = {c["id"] for g in groups for c in g["cards"]}
    for c in picked:                          # strong single cards that no pattern covers
        if c["id"] not in grouped and (c["severity"] == "major" or (
                c["severity"] == "notable" and c["category"] in ("regulatory", "geopolitics", "infrastructure",
                                                                 "companies", "financial", "news"))):
            groups.append({"pattern": "single", "key": f"card:{c['id']}", "cards": [c], "links": []})
    items, seen = [], []
    for g in groups:
        cs = sorted(g["cards"], key=lambda c: (-SEV.get(c["severity"], 1), -(_when(c).timestamp())))
        ids = {c["id"] for c in cs}
        if any(ids <= s for s in seen):        # the same evidence already makes an item
            continue
        seen.append(ids)
        cl = classify(cs, now)
        impact: dict[str, list[str]] = {}
        depts: set[str] = set()
        for c in cs:
            for a, rs in c["_impact"].items():
                impact.setdefault(a, [])
                impact[a] += [r for r in rs if r not in impact[a]]
            depts |= c["_depts"]
        topics = sorted({t for c in cs for t in c["_topics"]} - {"other"})
        comps = sorted({i for c in cs for i in (c.get("tags") or {}).get("companies") or []})
        if g["pattern"] == "topic_cluster":
            title = f"{tnames.get(g['topic'], g['topic'])}: {len(cs)} signals from {len({c['category'] for c in cs})} sources"
        elif g["pattern"] == "company_cluster":
            title = f"{names.get(g['company_id'], 'Organisation')}: {len(cs)} signals across sources"
        elif g["pattern"] == "market_cluster":
            title = f"{tnames.get(g['topic'], 'Market')}: {len(cs)} unusual market days in {window_days} days"
        elif g["pattern"] == "same_day":
            title = f"{cs[0]['title'][:70]} on the day an outage started"
        else:
            title = cs[0]["title"][:110]
        lead = cs[:3]
        summary = " ".join(f"{c['title'].rstrip('.')}" + (f" ({c['headline']})" if c.get("headline") else "") + "."
                           for c in lead) + (f" Plus {len(cs) - 3} more." if len(cs) > 3 else "")
        dates = [_when(c) for c in cs]
        items.append({"kind": cl["kind"], "pattern": g["pattern"], "title": title, "summary": summary[:900],
                      "severity": cl["severity"], "confidence": cl["confidence"], "horizon": cl["horizon"],
                      "score": cl["score"], "impact": impact, "departments": sorted(depts), "topics": topics,
                      "company_ids": comps, "evidence": [_slim(c) for c in cs[:12]], "links": g["links"],
                      "rationale": cl["rationale"], "first_seen": min(dates), "last_seen": max(dates),
                      "dedup_key": g["key"]})
    items.sort(key=lambda i: -i["score"])
    return items, len(picked)


def run(conn, window_days: int = 45, narratives: int = 12, estimate_only: bool = False) -> int:
    from .__main__ import spent_today
    items, n_cards = build(conn, window_days)
    todo = [i for i in items[:narratives]
            if not conn.execute("SELECT 1 FROM strategy_narratives WHERE key = %s",
                                (narrative_key([c["id"] for c in i["evidence"][:8]]),)).fetchone()]
    est_in, est_out = len(todo) * 1700, len(todo) * 700
    usd = (Decimal(est_in) * llm.PRICE_IN + Decimal(est_out) * llm.PRICE_OUT) / Decimal(1_000_000)
    print(f"ESTIMATE: {n_cards} cards -> {len(items)} items; {len(todo)} new narratives "
          f"(~{est_in + est_out:,} tokens, <= ${float(usd):.4f}); {min(narratives, len(items)) - len(todo)} reused; "
          f"spent today ${float(spent_today(conn)):.4f} of ${llm.DAILY_BUDGET}")
    if estimate_only:
        return 0
    rid = conn.execute("INSERT INTO strategy_runs (window_days, cards_read) VALUES (%s, %s) RETURNING id",
                       (window_days, n_cards)).fetchone()[0]
    run_uuid, cost, new = uuid.uuid4(), 0.0, 0
    for n, it in enumerate(items):
        key = None
        if n < narratives:
            key, c, made = narrate(conn, run_uuid, it)
            cost, new = cost + c, new + made
        conn.execute("""INSERT INTO strategy_items (run_id, kind, pattern, title, summary, severity, confidence, horizon,
                            score, impact, departments, topics, company_ids, evidence, links, rationale, narrative_key,
                            first_seen, last_seen, dedup_key)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (rid, it["kind"], it["pattern"], it["title"], it["summary"], it["severity"], it["confidence"],
                      it["horizon"], it["score"], Jsonb(it["impact"]), it["departments"], it["topics"],
                      it["company_ids"], Jsonb(it["evidence"], **DUMP), Jsonb(it["links"], **DUMP),
                      Jsonb(it["rationale"], **DUMP), key, it["first_seen"], it["last_seen"], it["dedup_key"]))
    conn.execute("""UPDATE strategy_runs SET finished_at = now(), items = %s, narratives = %s, cost_usd = %s
                    WHERE id = %s""", (len(items), new, cost, rid))
    kinds = {k: sum(i["kind"] == k for i in items) for k in ("risk", "opportunity", "watch")}
    print(f"run {rid}: {len(items)} items {kinds}, {new} new narratives, ${cost:.4f}")
    return 0


def show(conn, kind: str | None) -> int:
    rows = conn.execute("""SELECT kind, severity, confidence, horizon, title, impact, why FROM current_strategy_items
                           WHERE %s::text IS NULL OR kind = %s ORDER BY score DESC LIMIT 30""", (kind, kind)).fetchall()
    for k, s, c, h, t, imp, why in rows:
        print(f"[{k:11}] {s:6} conf {c:6} {h:6} {t[:80]}\n    areas: {', '.join(AREAS[a] for a in imp)}"
              + (f"\n    why: {why[:160]}" if why else ""))
    return 0


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    ap = argparse.ArgumentParser(prog="agent strategy")
    ap.add_argument("cmd", choices=["run", "show"])
    ap.add_argument("--window", type=int, default=45)
    ap.add_argument("--narratives", type=int, default=12)
    ap.add_argument("--estimate", action="store_true", help="print what a run would cost, store nothing")
    ap.add_argument("--kind")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return run(conn, a.window, a.narratives, a.estimate) if a.cmd == "run" else show(conn, a.kind)
