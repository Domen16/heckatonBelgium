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
    "consultation": (["consultations", "topic_timeline"], "public consultations (CREG, ACER): open ones, deadlines, "
                                                          "what was consulted on"),
    "topic":    (["topic_timeline", "graph_lookup"], "deadlines, consultations, decisions, dates of effect"),
    "company":  (["company_positions", "graph_lookup"], "what a company wants, proposes, supports or opposes"),
    "facts":    (["graph_lookup", "topic_timeline"], "who fined / decided / approved what, and when"),
    "why":      (["search_documents", "graph_lookup"], "why something happened; causes; explanations"),
    "documents": (["search_documents"], "what a regulator or document says"),
    "rules":    (["search_documents"], "what the rules require: network codes (EB GL, SO GL, NC ER), system states "
                                       "(alert, emergency, blackout, restoration), procedures, a TSO's or BSP's "
                                       "obligations, 'what must / should be done if ...'"),
    "outage":   (["outages_active", "market_stats"], "outages, unavailable units or grid elements, forced / planned"),
    "news":     (["news_stories", "search_documents"],
                 "the week's news, headlines, top stories, what happened in the energy sector"),
    "gridmix":  (["generation_mix", "market_stats"],
                 "Belgium's generation mix per fuel (nuclear, gas, wind, solar ...), demand / load, load forecast "
                 "error, residual load, renewable and low-carbon shares"),
    "financial": (["company_financials", "company_positions"],
                  "company results, revenue, EBITDA, profit, capex, investment plans, dividends, capital increases, "
                  "bonds, ratings, guidance"),
    "technology": (["technology_signals", "topic_timeline"],
                   "technology developments: storage, hydrogen, offshore wind / HVDC, solar, EVs, heat pumps, "
                   "grid technology, nuclear; projects, capacities, costs, targets"),
    "analysis": (["gridintel_analyses", "market_stats"],
                 "why a market series (price, load, wind, solar, flows, generation) changed unusually: Grid Intel's "
                 "agents' explanations; whether news shows in the data"),
    "geopolitics": (["geopolitical_signals", "search_documents"],
                    "geopolitics reaching energy: gas supply and LNG, Russia, sanctions, tariffs, export controls, "
                    "critical raw materials, China, sabotage, cyber attacks, wars, EU security of supply"),
    "outlook": (["outages_upcoming", "market_stats", "generation_mix"],
                "looking ahead: risks, forecasts, scenarios, what could happen in the coming days or weeks, how to "
                "prepare, whether there is enough generation / renewables / flexibility, what is being missed"),
}
FALLBACK = "search_documents"
MAX_INTENTS = 3

W = lambda *ws: re.compile(r"(?<![\w-])(?:" + "|".join(ws) + r")(?![\w-])", re.I)
RULES = [   # (intent, pattern); order = priority when more than MAX_INTENTS match
    ("outlook", W(r"forecast\w*", r"outlook", r"risks?", r"risk table", r"scenarios?", r"prepare\w*", r"preparation",
                  r"be ready", r"next (?:\d+ |few |two |three |couple of )?(?:days?|weeks?|months?)",
                  r"coming (?:days|weeks|months)", r"(?:this|next) winter", r"(?:could|might|may|can) (?:possibly )?"
                  r"happen", r"what (?:can|could|might) (?:possibly )?happen", r"what am I missing",
                  r"what (?:are|am) (?:we|I) missing", r"blind spots?", r"enough (?:renewables?|generation|capacity|"
                  r"wind|solar|flexibility|reserves?)", r"adequacy", r"expect\w*", r"predict\w*")),
    ("rules", W(r"network codes?", r"guidelines? on", r"EB ?GL", r"SO ?GL", r"NC ?ER", r"E&R", r"2017/2195",
                r"2017/2196", r"2017/1485", r"emergency (?:state|and restoration)", r"alert state", r"normal state",
                r"blackout state", r"restoration (?:state|plan)", r"system defen[cs]e plan", r"system states?",
                r"procedures?", r"obligations?", r"obliged", r"(?:must|should|shall) (?:the |a )?(?:TSO|BSP|BRP)s?",
                r"what (?:must|should|shall|do|does) (?:I|we|the TSO|a TSO|the operator|operators?) do",
                r"what (?:to do|happens) (?:if|when)", r"article \d+", r"balancing rules", r"T&C (?:BSP|BRP)",
                r"terms and conditions")),
    ("chart", W(r"chart", r"plot", r"graph of", r"visuali[sz]e", r"distribution", r"trend", r"show me")),
    ("stats", W(r"percentile", r"\d+(?:st|nd|rd|th) percentile", r"median", r"p\d\d", r"spread", r"volatil\w*",
                r"unusual", r"anomal\w*", r"calm", r"standard deviation", r"stddev", r"regime")),
    ("extreme", W(r"highest", r"lowest", r"max(?:imum)?", r"min(?:imum)?", r"peak\w*", r"record", r"top \d+",
                  r"spike\w*", r"extreme\w*")),
    ("average", W(r"average", r"mean", r"daily avg")),
    ("value_at", W(r"at \d{1,2}[:h]\d{2}", r"current\w*", r"latest", r"right now", r"now", r"yesterday", r"today")),
    ("consultation", W(r"consultations?", r"consult\w*", r"raadpleging\w*", r"open for comments?")),
    ("topic", W(r"deadline\w*", r"consultation\w*", r"coming up", r"upcoming", r"due", r"closes?", r"until when",
                r"appl(?:y|ies) from", r"effective", r"date of effect", r"transposition", r"timeline")),
    ("company", W(r"compan(?:y|ies)", r"propos\w*", r"position\w*", r"stance", r"lobby\w*", r"statement\w*")),
    ("facts", W(r"fined?", r"fines", r"fining", r"penalt\w*", r"sanction\w*", r"decid\w*", r"decision\w*",
                r"approv\w*", r"who", r"regulator\w*", r"connected to")),
    ("why", W(r"why", r"cause\w*", r"reason\w*", r"explain\w*", r"because", r"due to", r"what changed")),
    ("analysis", W(r"Grid Intel", r"specialist agents?", r"Laya", r"agents?(?:'|’)? (?:analys[ie]s|explanation\w*|conclusion\w*)",
                   r"unusual change\w*", r"rare change\w*", r"(?:show|shows|showing|visible) in the data",
                   r"level shift\w*", r"change points?", r"decoupl\w*")),
    ("outage", W(r"outages?", r"unavailab\w*", r"forced", r"tripp?ed", r"UMMs?", r"urgent market messages?",
                 r"maintenance", r"offline", r"down for")),
    ("news", W(r"news", r"headlines?", r"top stories", r"stories", r"this week in", r"what happened (?:this|last) week",
               r"what(?:'s| is) new", r"latest developments", r"nieuws", r"actualités", r"Nachrichten")),
    ("gridmix", W(r"generation mix", r"(?:energy|electricity|power|production|fuel) mix", r"mix",
                  r"generat(?:ed|ion|ing)", r"produc(?:ed|tion)", r"output", r"demand", r"(?:total |grid |peak )?load",
                  r"consumption", r"consumed", r"load forecast", r"residual load", r"low-carbon", r"renewable share",
                  r"share of (?:wind|solar|nuclear|gas|renewables?)", r"how much (?:wind|solar|nuclear|gas)")),
    ("financial", W(r"revenues?", r"turnover", r"EBITDA", r"EBIT", r"net (?:profit|income|result)", r"profits?",
                    r"earnings", r"capex", r"capital expenditure", r"investment (?:programme|program|plan)",
                    r"regulated asset base", r"RAB", r"net debt", r"dividends?", r"capital increase", r"rights issue",
                    r"bonds?", r"green bonds?", r"credit rating", r"Moody's", r"Fitch", r"guidance",
                    r"financial results?", r"financials?")),
    ("technology", W(r"technolog\w*", r"innovation\w*", r"hydrogen", r"electroly[sz]\w*", r"batter(?:y|ies)",
                     r"BESS", r"energy storage", r"storage projects?", r"HVDC", r"offshore wind", r"energy islands?",
                     r"Princess Elisabeth", r"heat pumps?", r"electric vehicles?", r"EVs?", r"V2G",
                     r"vehicle-to-grid", r"SMRs?", r"small modular", r"dynamic line rating", r"digital twins?",
                     r"grid-forming", r"photovoltaics?", r"solar (?:parks?|farms?|PV|projects?)", r"pilot projects?",
                     r"electrolysers?", r"electrolyzers?")),
    ("geopolitics", W(r"geopolitic\w*", r"sanctions? (?:package|against|on)", r"EU sanctions", r"embargo\w*",
                      r"(?:import |trade |US )?tariffs? on", r"trade war", r"export controls?", r"CBAM",
                      r"Russia\w*", r"Ukrain\w*", r"Kremlin", r"Gazprom", r"China", r"Chinese", r"LNG",
                      r"gas supply", r"gas supplies", r"Russian gas", r"Norwegian gas", r"gas storage",
                      r"rare earths?", r"critical raw materials", r"supply chains?", r"sabotage", r"subsea cables?",
                      r"undersea cables?", r"critical infrastructure", r"cyber\w*", r"hybrid threats?",
                      r"shadow fleet", r"wars?", r"conflicts?", r"Middle East", r"Red Sea", r"Hormuz", r"Iran",
                      r"security of supply", r"energy security", r"REPowerEU", r"energy independence")),
    ("documents", W(r"report\w*", r"publication\w*", r"document\w*", r"said", r"says?", r"note", r"according",
                    r"study", r"paper", r"news")),
]
DATA_WORDS = W(r"price\w*", r"imbalance", r"EUR/MWh", r"MW", r"system imbalance", r"activation", r"load",
               r"wind", r"solar", r"generation", r"nuclear", r"gas", r"flows?", r"day-ahead", r"FCR",
               r"aFRR", r"mFRR", r"balancing", r"net position", r"PICASSO", r"MARI")
ELSEWHERE = W(r"German\w*", r"Germany", r"Netherlands", r"Dutch", r"France", r"French", r"NL", r"DE", r"FR",
              r"Austria\w*", r"Spain", r"Spanish", r"Ital\w+", r"UK", r"British", r"Nordic")
NOTE_ELSEWHERE = ("The market data covers Belgium, plus (via Grid Intel, gi_* metrics) day-ahead prices for NL, FR and "
                  "DE-LU and their generation and unavailable capacity per fuel, (entsoe_* metrics) aFRR and mFRR "
                  "balancing energy prices for BE, NL, FR, DE and AT, and (jao_* metrics) Core net positions. This question is about another "
                  "country or market: use only metrics for that country; if no tool returns data for it, say you do "
                  "not have that data; never give Belgian values instead.")

NOTE_RULES = ("This is a rulebook question. The EU network codes are stored as documents: EB GL (Regulation 2017/2195, "
              "balancing), SO GL (2017/1485, system operation and system states) and NC ER (2017/2196, emergency and "
              "restoration), publisher 'Publications Office of the EU', published 2017. Call search_documents WITHOUT "
              "publisher or since filters, with the rule's own words (e.g. 'alert state', 'emergency state', 'system "
              "defence plan', 'frequency deviation'), and answer from the articles found, naming the regulation and "
              "article. Elia's Balancing Rules and T&C BSP / BRP are not collected: say so if asked about them.")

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
    if "rules" in hits and "company" not in hits:   # "what must a TSO do ...": the rulebook text, not graph facts
        hits.pop("facts", None)
    if "why" in hits:                   # "why did the price spike": the spike is the subject, not the ask
        hits.pop("extreme", None)
        if DATA_WORDS.search(question) and "analysis" not in hits:   # "why did BE day-ahead prices jump": the agents
            hits["analysis"] = [DATA_WORDS.search(question).group(0)]  # may already have explained that change
    if "outlook" in hits:               # "will prices spike next week": a look ahead, not past peaks or one value
        for k in ("extreme", "value_at", "average", "stats", "chart", "documents", "why"):
            hits.pop(k, None)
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
    if "rules" in intents:
        notes.append(NOTE_RULES)
    return {"intents": intents, "tools": tools_for(intents), "method": method,
            "evidence": {k: v[:5] for k, v in hits.items()}, "notes": notes}
