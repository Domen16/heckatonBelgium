"""Ask in Outlook mode: "what could happen in the next weeks, how do we prepare, what am I missing".

The normal Ask path keeps only sentences that state a cited fact, so a question about the future came back empty
("no traceable answer"). Outlook mode answers it in five labelled parts:

  answer   a direct reply to the user's own sub-questions     interpretation; rests on numbered facts
  fact     a measured fact that matters for the outlook       WRITTEN BY CODE from tool rows, with its citation
  risk     could happen | likelihood | why | early sign       interpretation; must rest on numbered facts
  prepare  an action for market engineers                     advice; may rest on numbered facts
  gap      what this data does not cover                      WRITTEN BY CODE (what is and is not collected)

How it stays traceable:
  1. Code runs a fixed set of $0 SQL tools (prices, imbalance, generation mix, wind, temperature, French nuclear
     unavailability, reserves offered, net position, outages now and starting soon, dated regulatory events,
     geopolitical signals) and turns their rows into short fact sentences F1..Fn, each with the citation of its
     row. A fact that fails the citation check is not shown at all.
  2. The model (OUTLOOK_MODEL, default gpt-5-mini) only PICKS facts by number and writes the interpretation
     around them, as JSON. It never types a fact's number itself.
  3. Code puts the picked facts' citations on each interpretation line. A line that states a number not in the
     facts it rests on is removed. The verifier then judges facts strictly and interpretation as hedged advice.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
from decimal import Decimal

import litellm

from . import briefs, citations, evidence, tools, verify

MODEL = os.environ.get("OUTLOOK_MODEL", "openai/gpt-5-mini")
PRICE_IN = Decimal(os.environ.get("OUTLOOK_PRICE_IN_PER_M", "0.25"))
PRICE_OUT = Decimal(os.environ.get("OUTLOOK_PRICE_OUT_PER_M", "2.00"))
MAX_TOKENS = 6000           # reasoning tokens count here too
SECTIONS = ("answer", "fact", "reference", "risk", "prepare", "ask", "gap")
VERIFIER_LABEL = {"fact": "fact", "answer": "interpretation: advice", "risk": "interpretation: risk",
                  "prepare": "interpretation: advice", "ask": "interpretation: question"}
NAMES = {"imbalance_price": "Belgian imbalance price"}
TAG = re.compile(r"\s*\[(?:claim|source|doc)\s*:\s*\d+\]", re.I)


# ------------------------------------------------------------------ 1. evidence -> numbered facts (code only)
def evidence_calls(today: dt.date) -> list[tuple[str, dict]]:
    d = lambda n: (today + dt.timedelta(days=n)).isoformat()
    week = {"start_date": d(-7), "end_date": d(1)}
    return [
        ("market_stats", {"series": "gi_be_price_da", "start_date": d(-14), "end_date": d(1)}),
        ("market_stats", {"series": "imbalance_price", **week}),
        ("generation_mix", {"date_from": d(-7), "date_to": d(0)}),
        ("market_stats", {"series": "gi_be_wind_measured", **week}),
        ("market_stats", {"series": "wx_brussels_temperature", **week}),
        ("market_stats", {"series": "gi_fr_outage_nuclear", **week}),
        ("market_stats", {"series": "gi_be_afrr_offered_up", **week}),
        ("market_stats", {"series": "gi_be_mfrr_offered_up", **week}),
        ("market_stats", {"series": "jao_core_netpos_be", **week}),
        ("outages_active", {"zone": "BE"}),
        ("outages_upcoming", {"zone": "BE", "days": 14}),
        ("topic_timeline", {"topic": "all", "from_date": d(0), "to_date": d(14)}),
        ("geopolitical_signals", {}),
        ("gridintel_analyses", {"from_date": d(-7), "limit": 6}),
    ]


def _n(v) -> str:
    """A number exactly as the row holds it (869.16 -> '869.16', 15154.0 -> '15154')."""
    t = repr(float(v))
    return t[:-2] if t.endswith(".0") else t


def _t(ts) -> str:
    return str(ts)[:16].replace("T", " ") + " UTC" if ts else "?"


def _series_name(series: str) -> str:
    name = NAMES.get(series) or re.sub(r"\s*\([^)]*\)$", "", tools.CATALOGUE.get(series, series))
    return name


def facts_from(name: str, args: dict, rows: list[dict]) -> list[tuple[str, str]]:
    """(topic, fact sentence with its citation) from one tool's rows. Only numbers the rows hold."""
    out: list[tuple[str, str]] = []
    if not rows:
        return out
    if name == "market_stats":
        s = args["series"]
        label, unit = _series_name(s), rows[0].get("unit") or ""
        span = f"{rows[0]['day_utc']} to {rows[-1]['day_utc']}"
        hi = max(rows, key=lambda r: r["max"])
        lo = min(rows, key=lambda r: r["min"])
        out.append((s, f"{label}: the highest value from {span} was {_n(hi['max'])} {unit} on {_t(hi['max_at'])} "
                       f"{hi['max_cite']}."))
        if s in ("gi_be_price_da", "imbalance_price", "jao_core_netpos_be", "wx_brussels_temperature",
                 "gi_be_wind_measured"):
            out.append((s, f"{label}: the lowest value from {span} was {_n(lo['min'])} {unit} on {_t(lo['min_at'])} "
                           f"{lo['min_cite']}."))
        first, last = rows[0], rows[-1]
        for r in ([first, last] if len(rows) > 1 else [last]):
            if r.get("mean") is not None and r.get("stats_cite"):
                out.append((s, f"{label}: the mean on {r['day_utc']} was {_n(r['mean'])} {unit} {r['stats_cite']}."))
        flagged = [r for r in rows if isinstance(r.get("flags"), list) and r["flags"]][-3:]
        for r in flagged:
            kinds = ", ".join(sorted({str(f.get("flag")).replace("_", " ") for f in r["flags"]}))
            out.append((s, f"{label}: the Markets agent flagged {r['day_utc']} as {kinds}; that day's maximum was "
                           f"{_n(r['max'])} {unit} {r['max_cite']}."))
    elif name == "generation_mix":
        done = [r for r in rows if r.get("complete") and r.get("renewable_share_pct") is not None] or rows
        cite = lambda r: " ".join(f"[source:{i}]" for i in r.get("source_ids") or [])
        last = done[-1]
        out.append(("mix", f"Belgian generation on {last['day']}: renewable share {_n(last['renewable_share_pct'])}%, "
                           f"low-carbon share {_n(last['low_carbon_share_pct'])}%, fossil share "
                           f"{_n(last['fossil_share_pct'])}% {cite(last)}."))
        for pick, word in ((min, "lowest"), (max, "highest")):
            v = pick(r["renewable_share_pct"] for r in done)
            days = [r for r in done if r["renewable_share_pct"] == v]
            if len(done) > 1:
                out.append(("mix", f"Among complete days from {done[0]['day']} to {done[-1]['day']}, the Belgian "
                                   f"renewable share of generation was {word} at {_n(v)}% on "
                                   f"{' and '.join(str(r['day']) for r in days)} "
                                   f"{' '.join(cite(r) for r in days)}."))
        newer = [r for r in rows if not r.get("complete") and r.get("renewable_share_pct") is not None
                 and str(r["day"]) > str(last["day"])]
        for r in newer[-1:]:
            out.append(("mix", f"Belgian generation on {r['day']} (day not complete yet): renewable share so far "
                               f"{_n(r['renewable_share_pct'])}% {cite(r)}."))
        if last.get("load_peak_mw") is not None:
            out.append(("mix", f"Belgian load peaked at {_n(last['load_peak_mw'])} MW on {_t(last['load_peak_at'])} "
                               f"{cite(last)}."))
    elif name in ("outages_active", "outages_upcoming"):
        when = "active now" if name == "outages_active" else "starting in the next 14 days"
        for r in rows[:6 if name == "outages_upcoming" else 4]:
            what = r.get("fuel") or r.get("asset_type") or "grid element"
            mw = (f"{_n(r['unavailable_mw'])} MW unavailable" if r.get("unavailable_mw") is not None
                  else (r.get("asset_detail") or "grid element"))
            out.append(("outage", f"Outage {when}: {'planned' if r['planned'] else 'forced'} outage of "
                                  f"{r['asset_name']} ({what}), {mw}, from {_t(r['starts_at'])} to "
                                  f"{_t(r['ends_at']) if r.get('ends_at') else 'open end'} {r['cite']}."))
    elif name == "topic_timeline":
        for r in rows[:6]:
            out.append(("regulation", f"{r['publisher']} ({r['event_type']}, {r['topic']}): \"{r['quote']}\" {r['cite']}."))
    elif name == "geopolitical_signals":
        for r in rows[:5]:
            if r.get("quote"):
                out.append(("geopolitics", f"{r['publisher']} reports ({r['theme']}): \"{r['quote']}\" {r['cite']}."))
    elif name == "gridintel_analyses":
        for r in rows[:4]:
            out.append(("analysis", f"Grid Intel's agents conclude ({r.get('confidence')} confidence): "
                                    f"{r['headline']} {r['cite']}."))
    return out


def comparisons(name: str, args: dict, rows: list[dict]) -> list[tuple[str, str]]:
    """For the verifier: what a period superlative or a flag in a fact is compared with (all the daily rows)."""
    out = []
    if name == "market_stats" and rows:
        label, unit = _series_name(args["series"]), rows[0].get("unit") or ""
        span = f"{rows[0]['day_utc']} to {rows[-1]['day_utc']}"
        maxima = ", ".join(f"{r['day_utc']}: {_n(r['max'])}" for r in rows)
        minima = ", ".join(f"{r['day_utc']}: {_n(r['min'])}" for r in rows)
        hi, lo = max(rows, key=lambda r: r["max"]), min(rows, key=lambda r: r["min"])
        out.append((hi["max_cite"].strip("[]"), f"HIGHEST value of {label} over {span}, the largest of all daily "
                                                f"maxima ({unit}): {maxima}"))
        out.append((lo["min_cite"].strip("[]"), f"LOWEST value of {label} over {span}, the smallest of all daily "
                                                f"minima ({unit}): {minima}"))
        for r in rows:
            if isinstance(r.get("flags"), list) and r["flags"]:
                why = "; ".join(f"{f.get('flag')}: {f.get('reason')}" for f in r["flags"])
                out.append((r["max_cite"].strip("[]"), f"the Markets agent flagged {label} on {r['day_utc']}: {why}"))
    if name == "generation_mix" and rows:
        shares = ", ".join(f"{r['day']}: {_n(r['renewable_share_pct'])}%"
                           + ("" if r.get("complete") else " (day not complete yet)") for r in rows
                           if r.get("renewable_share_pct") is not None)
        for r in rows:
            for i in r.get("source_ids") or []:
                out.append((f"source:{i}", f"Belgian renewable share per day (ENTSO-E generation mix): {shares}"))
    return out


def gaps(today: dt.date, empty: set[str], price_last_day: str | None) -> list[str]:
    """What this data does not cover: fixed facts about the collection (registry + market_series), not markets."""
    g = ["The data here does not include forward or futures power prices, so prices beyond the day-ahead auction "
         "are not covered.",
         "The data here does not include weather forecasts: temperature and wind are measured values only.",
         "The data here does not include a daily gas (TTF) price; gas prices are World Bank monthly averages only.",
         "The data here does not include outage messages for France, the Netherlands or Germany, only their "
         "unavailable capacity per fuel as aggregated by Grid Intel.",
         "The data here does not include cross-border capacity forecasts; Core net positions are known only "
         "after the day-ahead auction.",
         "The data here does not include Elia's internal (EMS/SCADA) data or Elia's Balancing Rules and T&C, "
         "which are not publicly collectable."]
    tomorrow = (today + dt.timedelta(days=1)).isoformat()
    if price_last_day and price_last_day < tomorrow:
        g.append(f"The Belgian day-ahead price for {tomorrow} was not yet in the data when this was answered.")
    if "gridintel_analyses" in empty:
        g.append("Grid Intel's agents have not explained any unusual market change in the last 7 days.")
    return g


def collect(conn, today: dt.date, question: str, brief: str = "outlook", day: dt.date | None = None,
            company: str | None = None):
    """Runs the tools, writes the facts, keeps those that pass the citation check (briefs.py adds per-brief facts)."""
    seen, facts, steps, empty, price_last = tools.Seen(), [], [], set(), None
    refs, extra_gaps = [], []
    calls = briefs.evidence_calls(brief, today, day) or evidence_calls(today)
    for name, args in calls:
        result, shown = tools.run(conn, name, json.dumps(args))
        rows = json.loads(result).get("rows") or []
        steps.append({"tool": name, "arguments": args, "rows": len(rows)})
        if not rows:
            empty.add(name)
            continue
        seen |= shown
        if name.startswith("outages_"):     # line names hold numbers ("GRAMME - RIMIERE 380.7"): the tool returned them
            for r in rows:
                seen.values.update(float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(r.get("asset_name") or "")))
        if name == "market_stats" and args["series"] == "gi_be_price_da":
            price_last = str(rows[-1]["day_utc"])
        facts += facts_from(name, args, rows)
        for item, meaning in comparisons(name, args, rows):
            seen.context.setdefault(item, []).append(meaning)
    if brief == "impact":
        cap, gap = briefs.capacity_facts(conn, today, seen)
        facts = cap + facts + briefs.document_facts(conn, [
            "procurement of balancing capacity for frequency restoration reserves, co-optimised or joint procurement",
            "aFRR capacity bids awarded by the regional procurement platform, mFRR capacity auction"], seen)
        extra_gaps += [gap] if gap else []
        extra_gaps.append("The data here does not include the bidders behind the capacity bids (Elia publishes them "
                          "anonymously), so it cannot show which BSPs offer the same MW in both auctions.")
    elif brief == "meeting" and day:
        alerts, refs = briefs.meeting_extras(conn, day, company, seen)
        facts = alerts + facts
        if company and not refs:
            extra_gaps.append(f"The reference list links none of the units in outage on {day} to {company}.")
        extra_gaps.append(f"The data here does not include {company or 'the client'}'s own positions, contracts or "
                          "imbalance exposure; Elia's internal settlement and BRP data are not public.")
    kept, dropped = [], []
    for topic, f in facts:
        ok, bad, _ = citations.check(conn, f, seen, question=question)
        (dropped if bad else kept).append((topic, f) if not bad else f"{f}   <- {bad[0].split('   <- ', 1)[-1]}")
    return kept, dropped, seen, steps, extra_gaps + gaps(today, empty, price_last), refs


# ------------------------------------------------------------------ 2. the model picks and interprets
PROMPT = """You help Elia's market engineers (Belgian TSO) look ahead. You get the user's QUESTION, numbered FACTS
(measured, each with its source) and numbered GAPS (what the data does not cover). Answer as JSON only:

{"answer":  [{"text": "...", "facts": ["F2","F7"]}],
 "facts":   ["F1","F4", ...],
 "risks":   [{"risk": "...", "likelihood": "low|medium|high", "why": "...", "watch": "...", "facts": ["F3"]}],
 "prepare": [{"text": "...", "facts": ["F5"]}],
 "gaps":    ["G1","G3"]}

- answer: 2-4 sentences that directly answer what the user asked (e.g. "are there enough renewables?"), each
  resting on the facts listed with it. This is your judgement: say so with "suggests", "may", "could".
- facts: the 6-12 facts that matter most for this question, most important first.
- risks: 3-6 things that COULD happen in the period asked, each with a likelihood (your judgement), why (which
  facts point to it) and an early sign to watch. Write "could" / "may", never "will". Every risk lists its facts.
- prepare: 3-6 concrete actions for market engineers (what to monitor, check, plan, or agree with whom).
- gaps: the gaps that matter most for this question ("what am I missing").
- NUMBERS: you may only write a number that appears in the facts you list for that item, copied exactly. Prefer
  no numbers at all in your own text: refer to the facts instead. Never invent a value, a date or a cause.
- Never state as true something the facts do not say (no "because of", no "due to" unless a fact says it)."""


BRIEF_PROMPT = {
    "impact": """You help {role}. The user is CONSIDERING A CHANGE to a product or market design (e.g. combining
auctions) and asks what it would do. The facts describe TODAY's market; ESTIMATE facts are what-if calculations by
code (say "estimate" when you use them). Answer as JSON only:

{{"answer":  [{{"text": "...", "facts": ["F2","F7"]}}],
 "facts":   ["F1","F4", ...],
 "risks":   [{{"risk": "<a possible effect>", "likelihood": "low|medium|high", "why": "...", "watch": "...", "facts": ["F3"]}}],
 "prepare": [{{"text": "<an analysis to run before deciding>", "facts": ["F5"]}}],
 "ask":     [{{"text": "<a question for BSPs, CREG or neighbouring TSOs>", "facts": []}}],
 "gaps":    ["G1","G3"]}}

- answer: 2-4 sentences on the likely DIRECTION of the effect on what the user asked (e.g. electricity prices):
  separate capacity costs (procurement, recovered by Elia) from energy prices (balancing energy, imbalance and
  wholesale prices) when the facts allow. Hedge: "suggests", "may", "could". Each sentence lists its facts.
- risks: 3-6 POSSIBLE EFFECTS of the change (on capacity costs, BSP bidding, liquidity, energy and imbalance prices,
  cross-border platforms), each with a likelihood (your judgement), why (facts) and what to watch.
- prepare: 3-6 analyses to run before deciding (data, simulations, impact on BSPs, consultation steps).
- ask: 3-5 open questions to put to stakeholders.""",
    "meeting": """You help {role} prepare a MEETING with {company} about an event on the grid. The event day is
{day_note}. FACTS are measured data with sources; REFERENCES (R1..) say which units {company} operates, from a
reference list (not measured). Answer as JSON only:

{{"answer":  [{{"text": "...", "facts": ["F2","F7"]}}],
 "facts":   ["F1","F4", ...],
 "risks":   [{{"risk": "<an issue that could come up>", "likelihood": "low|medium|high", "why": "...", "watch": "...", "facts": ["F3"]}}],
 "prepare": [{{"text": "<a talking point>", "facts": ["F5"]}}],
 "ask":     [{{"text": "<a question to ask {company}>", "facts": []}}],
 "gaps":    ["G1","G3"]}}

- answer: 2-4 sentences: what happened on the event day and what it may mean for {company} (start by naming the
  date). Hedge every consequence ("may", "could"). Each sentence lists its facts.
- risks: 3-5 issues {company} could raise or be exposed to (e.g. imbalance costs, unit availability, reserve
  offers), with likelihood, why (facts) and what to watch.
- prepare: 3-6 talking points for the account manager, each resting on facts where it states anything measured.
- ask: 3-5 questions to ask {company} (their units, their view of the event, their flexibility, follow-ups).
- Link {company} to a unit ONLY when a REFERENCE says so, and then write "per the reference list".""",
}
COMMON_RULES = """
- facts: the 6-12 facts that matter most for this question, most important first.
- gaps: the gaps that matter most for this question ("what am I missing").
- NUMBERS: you may only write a number that appears in the facts you list for that item, copied exactly. Prefer
  no numbers at all in your own text: refer to the facts instead. Never invent a value, a date or a cause.
- Never state as true something the facts do not say (no "because of", no "due to" unless a fact says it)."""


def prompt_for(brief: str, role: str, company: str | None, day_note: str) -> str:
    if brief not in BRIEF_PROMPT:
        return PROMPT
    return BRIEF_PROMPT[brief].format(role=role, company=company or "the client", day_note=day_note) + COMMON_RULES


def _call(question: str, facts: list[str], gaps_: list[str], today: dt.date, system: str = PROMPT,
          refs: list[str] = ()):
    user = (f"Today is {today:%Y-%m-%d} (UTC).\nQUESTION: {question}\n\nFACTS:\n"
            + "\n".join(f"F{i}: {TAG.sub('', f).strip()}" for i, f in enumerate(facts, 1))
            + "\n\nGAPS:\n" + "\n".join(f"G{i}: {g}" for i, g in enumerate(gaps_, 1))
            + ("\n\nREFERENCES (reference list, not measured):\n" + "\n".join(f"R{i}: {r}" for i, r in enumerate(refs, 1))
               if refs else ""))
    resp = litellm.completion(model=MODEL, timeout=120, max_tokens=MAX_TOKENS, reasoning_effort="low",
                              response_format={"type": "json_object"},
                              messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    u = resp.usage
    tin, tout = int(u.prompt_tokens or 0), int(u.completion_tokens or 0)
    cost = (tin * PRICE_IN + tout * PRICE_OUT) / Decimal(1_000_000)
    try:
        data = json.loads(resp.choices[0].message.content or "{}")
    except json.JSONDecodeError:
        data = {}
    return data, tin, tout, cost


def _refs(ids, n: int) -> list[int]:
    out = []
    for x in ids or []:
        m = re.fullmatch(r"\s*[FG]?(\d+)\s*", str(x))
        if m and 1 <= int(m.group(1)) <= n and int(m.group(1)) - 1 not in out:
            out.append(int(m.group(1)) - 1)
    return out


def _with_cites(text: str, refs: list[int], facts: list[str]) -> str:
    tags = list(dict.fromkeys(t for i in refs for t in re.findall(r"\[(?:claim|source|doc):\d+\]", facts[i])))
    text = text.strip().rstrip(".")
    return f"{text} {' '.join(tags)}.".replace("  ", " ") if tags else f"{text}."


def interpret(data: dict, facts: list[str], gaps_: list[str], question: str, brief: str = "outlook"):
    """JSON -> [(section, sentence with citations)], plus dropped lines with the reason."""
    lines, dropped = [], []
    asked = {citations._digits(t) for t in citations.NUM.findall(question)}

    def numbers_ok(text: str, refs: list[int]) -> str | None:
        known = set(asked)
        for i in refs:
            known |= {citations._digits(t) for t in citations.NUM.findall(TAG.sub("", facts[i]))}
        bad = [t for t in citations.NUM.findall(text) if citations._digits(t) not in known]
        return f"{bad[0]} is not in the facts it rests on" if bad else None

    def add(section: str, text: str, refs: list[int], need_refs: bool):
        text = re.sub(r"\s+", " ", (text or "")).strip()
        if not text:
            return
        text = re.sub(r"\(?\bfacts?:\s*\[[^\]]*\]\)?,?", "", text, flags=re.I)        # "(facts: ["F1"])" in the prose
        text = re.sub(r"\(\s*facts?:[^()\[\]]*\)", "", text, flags=re.I)                 # ... or "(facts: )", "(facts: F1, F2)"
        text = re.sub(r"\[?\bF\d+\b\]?,?", "", text)                            # "(F3)" left in the prose
        text = re.sub(r"\s*\(\s*[,;]?\s*\)", "", text).strip()                   # ... and the "( )" it leaves
        if need_refs and not refs:
            dropped.append(f"{section.upper()}: {text}   <- rests on no listed fact")
            return
        why = numbers_ok(text, refs)
        if why:
            dropped.append(f"{section.upper()}: {text}   <- {why}")
            return
        lines.append((section, _with_cites(text, refs, facts)))

    for a in data.get("answer") or []:
        if isinstance(a, dict):
            # an impact assessment may reason about a change that has no data yet: allowed without facts, still
            # labelled interpretation, still number-checked and judged by the verifier
            add("answer", a.get("text", ""), _refs(a.get("facts"), len(facts)), brief != "impact")
    for i in _refs(data.get("facts"), len(facts)) or list(range(min(8, len(facts)))):
        lines.append(("fact", facts[i]))
    for r in data.get("risks") or []:
        if not isinstance(r, dict):
            continue
        lik = str(r.get("likelihood") or "").lower().strip()
        lik = lik if lik in ("low", "medium", "high") else "unclear"
        cell = lambda k: re.sub(r"\|", ",", str(r.get(k) or "").strip().rstrip(".")) or "-"
        row = f"{cell('risk')} | likelihood {lik} | {cell('why')} | {cell('watch')}"
        add("risk", row, _refs(r.get("facts"), len(facts)), True)
    for p in data.get("prepare") or []:
        if isinstance(p, dict):
            add("prepare", p.get("text", ""), _refs(p.get("facts"), len(facts)), False)
    for q in data.get("ask") or []:
        text = q.get("text", "") if isinstance(q, dict) else str(q)
        add("ask", text, _refs(q.get("facts") if isinstance(q, dict) else [], len(facts)), False)
    picked = _refs(data.get("gaps"), len(gaps_)) or list(range(len(gaps_)))
    lines += [("gap", gaps_[i]) for i in picked]
    return lines, dropped


# ------------------------------------------------------------------ 3. output
def risk_cells(text: str) -> list[str]:
    cells = [c.strip() for c in TAG.sub("", text).rstrip(" .").split(" | ")]
    cells = (cells + ["", "", "", ""])[:4]
    cells[1] = cells[1].replace("likelihood ", "")
    return cells


def markdown(sents: list[dict], h: dict | None = None) -> str:
    """Grouped Markdown (CLI, saved chats, follow-up context)."""
    h = h or briefs.headings("outlook", None)
    by = {s: [x for x in sents if x.get("section") == s] for s in SECTIONS}
    out = []
    if by["answer"]:
        out += [f"**{h['answer']} (interpretation)**"] + [evidence.render(s, bullet=True) for s in by["answer"]]
    if by["fact"]:
        out += ["", f"**{h['fact']}**"] + [evidence.render(s, bullet=True) for s in by["fact"]]
    if by["reference"]:
        out += ["", f"**{h['reference']}**"] + [f"- {s['text']}" for s in by["reference"]]
    if by["risk"]:
        out += ["", f"**{h['risk']} (interpretation, not facts)**",
                f"| {h['risk_col']} | Likelihood | Why | Watch for | Based on |", "|---|---|---|---|---|"]
        for s in by["risk"]:
            links = " ".join(f"[{c['publisher']}]({c['url']})" for c in s["citations"])
            out.append("| " + " | ".join(c.replace("|", "/") for c in risk_cells(s["text"])) + f" | {links} |")
    if by["prepare"]:
        out += ["", f"**{h['prepare']}**"] + [evidence.render(s, bullet=True) for s in by["prepare"]]
    if by["ask"]:
        out += ["", f"**{h['ask']}**"] + [evidence.render(s, bullet=True) for s in by["ask"]]
    if by["gap"]:
        out += ["", f"**{h['gap']}**"] + [f"- {s['text']}" for s in by["gap"]]
    return "\n".join(out).strip()


def answer(conn, question: str, typed: str, run_id, rt: dict, rewrite, t0: float, verbose: bool,
           verify_on: bool | None, persona: str | None = None) -> dict:
    from . import llm
    from .__main__ import Refused, log, spent_today   # late import: __main__ imports this module lazily

    today = dt.date.today()
    brief = briefs.choose(question, persona, conn)
    company = briefs.company_in(question, conn)
    day, said = briefs.resolve_day(question, today)
    if brief == "meeting" and not day:
        day, said = today - dt.timedelta(days=1), "yesterday (no day named)"
    day_note = f"{day:%A %Y-%m-%d} (the question says '{said}')" if day else "not named"
    role = briefs.persona_ask(persona).get("role") or "Elia's market engineers (Belgian TSO)"
    facts_t, dropped, seen, steps, gaps_, refs = collect(conn, today, question, brief, day, company)
    facts = [f for _, f in facts_t]
    if verbose:
        print(f"  outlook: {len(facts)} facts from {sum(1 for s in steps if s['rows'])} tools, "
              f"{len(dropped)} failed the citation check")
    if spent_today(conn) >= llm.DAILY_BUDGET:
        raise Refused(f"Daily budget reached: ${spent_today(conn):.4f} of ${llm.DAILY_BUDGET}.", 3)
    data, tin, tout, cost = _call(question, facts, gaps_, today, prompt_for(brief, role, company, day_note), refs)
    with conn.transaction():
        conn.execute("""INSERT INTO llm_usage (run_id, model, step, question, tokens_in, tokens_out, cost_usd)
                        VALUES (%s, %s, 1, %s, %s, %s, %s)""", (run_id, MODEL, question[:200], tin, tout, cost))
    steps.append({"step": 1, "model": MODEL, "tokens_in": tin, "tokens_out": tout, "tool_calls": []})
    if verbose:
        print(f"  writer {MODEL}: {tin} in / {tout} out, ${cost:.6f}")

    # the event day and today are context the question set, not new facts: their numbers may be repeated
    lines, bad = interpret(data, facts, gaps_, f"{question} {day_note} {today.isoformat()}", brief)
    dropped += bad
    used = {"claim": set(), "source": set(), "doc": set()}

    verified, vcost, vlat, vmap, vmodel = "off", 0.0, 0.0, None, None
    judged = [(s, t) for s, t in lines if s != "gap"]
    if (verify.enabled() if verify_on is None else verify_on) and judged:
        v = verify.judge(conn, [t for _, t in judged], seen, kind="ask", ref=str(run_id), question=question,
                         labels=[VERIFIER_LABEL[s] for s, _ in judged], reader=role)
        vcost, vlat = v["cost_usd"], v["latency_s"]
        if v["error"]:
            verified = f"not verified ({v['error']})"
        else:
            verified = f"yes, by {v['model']}"
            vmap, vmodel = {x["sentence"]: x for x in v["verdicts"]}, v["model"]
            gone = {s for s, _ in v["removed"]}
            dropped += [f"{sent}   <- {why}" for sent, why in v["removed"]]
            lines = [(s, t) for s, t in lines if t not in gone]
        if verbose:
            print(f"  verifier: {verified}, removed {len(v['removed'])}, ${vcost:.6f}, {vlat:.1f}s")
    for _, t in lines:
        for k, i in citations.CITE.findall(t):
            used[k.lower()].add(int(i))

    fi = next((i for i, (s, _) in enumerate(lines) if s in ("risk", "prepare", "ask", "gap")), len(lines))
    lines = lines[:fi] + [("reference", r) for r in refs] + lines[fi:]      # reference list: code-written, not judged
    sents = evidence.build(conn, [t for _, t in lines], vmap, vmodel, labels=[s for s, _ in lines])
    heads = briefs.headings(brief, company)
    text = "\n".join(t for _, t in lines) or verify.IDK
    md = markdown(sents, heads) or verify.IDK
    footer = citations.sources_footer(conn, used)
    used_tools = list(dict.fromkeys(s["tool"] for s in steps if "tool" in s))
    with conn.transaction():
        conn.execute("""INSERT INTO ask_routes (run_id, question, intents, tools, method, evidence, fixes)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                     (run_id, question, rt["intents"], used_tools, rt["method"],
                      json.dumps({**rt["evidence"], "notes": rt["notes"]}), json.dumps([])))
    total_cost = float(rewrite.cost) + float(cost) + vcost
    result = {"question": typed, "asked_as": question, "run_id": str(run_id), "mode": "outlook", "brief": brief,
              "headings": heads, "event_day": day.isoformat() if day else None, "company": company,
              "route": {"intents": rt["intents"], "tools": used_tools, "method": rt["method"], "notes": rt["notes"]},
              "fixes": [], "answer": text, "answer_markdown": md, "sentences": sents,
              "removed": evidence.removed(dropped), "verified": verified, "verifier_cost_usd": vcost,
              "verifier_latency_s": vlat, "latency_s": round(time.monotonic() - t0, 2), "dropped": dropped,
              "sources": footer.splitlines() if footer else [],
              "used": {k: sorted(v) for k, v in used.items()}, "steps": steps,
              "tokens_in": rewrite.tokens_in + tin, "tokens_out": rewrite.tokens_out + tout, "cost_usd": total_cost,
              "spent_today_usd": float(spent_today(conn)), "daily_budget_usd": float(llm.DAILY_BUDGET),
              "model": MODEL, "chart_ids": []}
    result["blocks"] = [{"type": "text", "markdown": md, "sentences": sents, "removed": result["removed"]}]
    conn.rollback()
    return result
