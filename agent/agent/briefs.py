"""Persona briefs for Ask's Outlook mode: the same facts-then-interpretation method, shaped for who is asking.

  outlook  (default)                look ahead: risks, how to prepare, what is missing (market and system engineers)
  impact   Market Product Manager   "I am considering <a product / market-design change>: what would it do to prices?"
  meeting  Stakeholder / Key Account Manager
                                    "<event> on Monday, I meet <company>: how should I prepare?"

The brief comes from the question first (a meeting with a company, a change being considered) and otherwise from the
user's persona (common/personas.json, key "ask": {"brief", "role"}). Each brief adds its own code-written facts on top
of the Outlook ones, its own headings, and one extra section:
  ask        questions to raise (impact: for stakeholders; meeting: for the client)
  reference  lines from common/asset_owners.json (who operates a unit): a REFERENCE LIST with its link, written by code,
             never presented as a measured fact and never sent to the model as one
What stays the same: facts are written by code from tool rows with their citations; the model only picks facts and
writes hedged interpretation; a line stating a number its facts do not hold is removed; the verifier judges all.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import unicodedata
from functools import lru_cache

from . import tools

BRIEFS = ("outlook", "impact", "meeting")
HEADINGS = {
    "outlook": {"answer": "Short answer", "fact": "What the data shows", "risk": "What could happen",
                "prepare": "How to prepare", "ask": "Questions to raise", "reference": "Reference list",
                "gap": "What this data does not cover", "risk_col": "Could happen"},
    "impact": {"answer": "Short answer", "fact": "What the data shows today", "risk": "Possible effects",
               "prepare": "What to analyse before deciding", "ask": "Questions for stakeholders (BSPs, CREG, neighbouring TSOs)",
               "reference": "Reference list", "gap": "What this data does not cover", "risk_col": "Possible effect"},
    "meeting": {"answer": "What happened and what it may mean for {company}", "fact": "What the data shows",
                "risk": "What could come up in the meeting", "prepare": "Talking points",
                "ask": "Questions to ask {company}", "reference": "{company}'s units in the data (reference list)",
                "gap": "What this data does not cover", "risk_col": "Could come up"},
}
MEETING = re.compile(r"\b(meeting|meet(?:s|ing)?|call with|visit(?:ing)?|appointment|account manager|"
                     r"key account|client|customer)\b", re.I)
CHANGE = re.compile(r"\b(consider(?:ing)?|what if|what would happen|if we|would (?:it|this|that)|impact\w* (?:of|on)|effects? (?:of|on)|"
                    r"combin\w+|merg\w+|introduc\w+|replac\w+|redesign\w*|reform\w*|chang\w+ the|abolish\w*|"
                    r"switch\w* to)\b", re.I)
PRODUCT = re.compile(r"\b(aFRR|mFRR|FCR|RR|reserves?|balancing|capacity auction|auctions?|products?|market design|"
                     r"tariffs?|imbalance pric\w*|procurement)\b", re.I)
HYPOTHETICAL = re.compile(r"\b(if|would|should we|could we|shall we)\b", re.I)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}


# ------------------------------------------------------------------ choosing the brief
@lru_cache(maxsize=1)
def _personas() -> dict:
    with open(os.path.join(os.path.dirname(__file__), "..", "common", "personas.json"), encoding="utf-8") as f:
        return {p["key"]: p for p in json.load(f)["personas"]}


def persona_ask(persona: str | None) -> dict:
    try:
        return (_personas().get(persona or "") or {}).get("ask") or {}
    except OSError:
        return {}


def by_question(question: str, conn=None) -> str | None:
    """A brief the wording itself asks for (also sends the question to Outlook mode), else None."""
    if MEETING.search(question) and company_in(question, conn):
        return "meeting"
    if CHANGE.search(question) and PRODUCT.search(question):
        return "impact"
    return None


def choose(question: str, persona: str | None, conn=None) -> str:
    """The question decides when it is clear; otherwise (a look-ahead question) the persona's default brief."""
    if by_question(question, conn):
        return by_question(question, conn)
    # the persona only tips a hypothetical product question ("if we ...", "would ...") into an impact assessment;
    # a plain look-ahead ("risks in the next 2 weeks") stays an outlook, framed for the persona's role
    if persona_ask(persona).get("brief") == "impact" and PRODUCT.search(question) and HYPOTHETICAL.search(question):
        return "impact"
    return "outlook"


def headings(brief: str, company: str | None) -> dict:
    return {k: v.replace("{company}", company or "the client") for k, v in HEADINGS[brief].items()}


# ------------------------------------------------------------------ companies and plants (reference list)
@lru_cache(maxsize=1)
def owners() -> dict:
    with open(os.path.join(os.path.dirname(__file__), "..", "common", "asset_owners.json"), encoding="utf-8") as f:
        return json.load(f)


def _named(name: str, question: str) -> bool:
    return len(name) >= 3 and bool(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", question, re.I))


def company_in(question: str, conn=None) -> str | None:
    """The company a question names. First the reference list's groups ('ENGIE', 'Electrabel' -> ENGIE), whose units
    the brief can link; then, with a connection, any tracked company by its name or an alias (scripts/
    add_market_parties.sql: Fluvius, Flexcity, Elia's other market parties)."""
    for group, g in owners()["groups"].items():
        if any(_named(n, question) for n in sorted(g["names"], key=len, reverse=True)):
            return group
    if conn is None:
        return None
    rows = conn.execute("""SELECT c.name, a.alias FROM companies c LEFT JOIN entity_aliases a ON a.entity_id = c.id
                           WHERE c.org_type = 'company'""").fetchall()
    for name, alias in sorted(rows, key=lambda r: -len(r[1] or r[0])):
        if _named(name, question) or (alias and _named(alias, question)):
            return name
    return None


def _norm_asset(s: str) -> str:
    """'Flémalle  NEW' -> 'FLEMALLE NEW', 'DOEL4' -> 'DOEL 4': no accents, upper case, dashes unified, a space
    between letters and digits, one space."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).upper()
    s = re.sub(r"[‐-―_]", "-", s)
    s = re.sub(r"(?<=[A-Z])(?=\d)|(?<=\d)(?=[A-Z])", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def unit_of(asset_name: str) -> dict | None:
    """The reference-list row for an outage's asset name: its 'match' (or an 'also_match') starts the name, compared
    without case, accents or extra spaces, and is not followed by a letter ('COO' matches 'COO 1-6', not 'COOLING';
    'HAM 3' style prefixes may run into digits). The longest match wins, so 'DOEL 4' beats 'DOEL'."""
    name = _norm_asset(asset_name)
    best, best_len = None, 0
    for u in owners()["units"]:
        for m in [u["match"], *u.get("also_match", [])]:
            p = _norm_asset(m)
            if p and name.startswith(p) and not name[len(p):len(p) + 1].isalpha() and len(p) > best_len:
                best, best_len = u, len(p)
    return best


def unit_groups(u: dict) -> list[str]:
    """Every company a unit belongs to: a joint venture counts for each partner ('groups'), else its one 'group'."""
    return u.get("groups") or [u["group"]]


def ownership_of(u: dict, company: str) -> dict | None:
    """A tracked company's stake in a unit, from the reference list's 'ownership' (DIRECT holders only):
    direct_pct  - held by the company itself (or its wholly-owned operating company, e.g. Electrabel for ENGIE);
    indirect_pct - through a joint venture / project company it partly owns (Doel 4: 50% of BE-NUC's 89.807% = 44.9035);
    economic_pct - the sum, or None when a needed share is not stated; via - the holders it goes through.
    None when the list states no ownership for the unit or the company holds no part of it. Operating a unit is not
    owning it: see 'operator'."""
    direct = indirect = 0.0
    via, known, unknown = [], False, False
    for o in u.get("ownership") or []:
        sh = o.get("share_pct")
        if o.get("group") == company:
            if sh is None:
                unknown = True
            else:
                direct, known = direct + sh, True
        for p in o.get("holder_owned_by") or []:
            if p.get("group") == company:
                via.append(o["holder"])
                if sh is None or p.get("share_pct") is None:
                    unknown = True
                else:
                    indirect, known = indirect + sh * p["share_pct"] / 100, True
    if not (known or unknown):
        return None
    return {"direct_pct": round(direct, 4), "indirect_pct": round(indirect, 4),
            "economic_pct": None if unknown else round(direct + indirect, 4), "via": via}


def _pct(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".") + "%"


def unit_reference(name: str, u: dict, company: str, fuel: str | None, planned: bool, day) -> str:
    """The brief's reference line for an outage at a company's unit: who OPERATES it, who OWNS it directly, and the
    company's own direct / indirect (economic) share, so a joint unit is never presented as wholly the company's."""
    own = u.get("ownership") or []
    owners = ", ".join(f"{o['holder']} {_pct(o['share_pct'])}" if o.get("share_pct") is not None else o["holder"] for o in own) \
        or u.get("owner")
    st = ownership_of(u, company)
    if st is None:
        stake = f"{company}'s ownership share is not stated in the reference list"
    else:
        parts = [f"{_pct(st['direct_pct'])} direct" if st["direct_pct"] else "no direct stake"]
        if st["via"]:
            parts.append(f"{_pct(st['indirect_pct'])} indirect through {', '.join(st['via'])}" if st["economic_pct"] is not None
                         else f"an unstated indirect share through {', '.join(st['via'])}")
        eco = f" (economic share {_pct(st['economic_pct'])})" if st["economic_pct"] is not None and st["via"] else ""
        dated = sorted({p["as_of"] for o in own for p in o.get("holder_owned_by") or [] if p.get("group") == company and p.get("as_of")})
        eco += f" [as of {'; '.join(dated)}]" if dated else ""
        stake = f"{company} holds " + ", ".join(parts) + eco
    owned = f"; owned by {owners}" if owners and owners != u["operator"] else ""
    return (f"{name} ({fuel or 'unit'}; {'planned' if planned else 'forced'} outage active on {day}): operated by "
            f"{u['operator']}{owned}; {stake}, per the reference list ({u['url']}).")


# ------------------------------------------------------------------ the day a question is about
def resolve_day(question: str, today: dt.date) -> tuple[dt.date | None, str]:
    """'on Monday' -> the most recent Monday (today counts); 'yesterday'; '7 December' / 'Dec 7' / 2026-12-07."""
    q = question.lower()
    m = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", q)
    if m:
        d = dt.date(int(m[1]), int(m[2]), int(m[3]))
        return d, d.isoformat()
    m = (re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*", q)
         or re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s+(\d{1,2})(?:st|nd|rd|th)?\b", q))
    if m:
        day, mon = (int(m[1]), MONTHS[m[2]]) if m[1].isdigit() else (int(m[2]), MONTHS[m[1]])
        d = dt.date(today.year, mon, day)
        d = d if d <= today else dt.date(today.year - 1, mon, day)
        return d, m[0]
    if "yesterday" in q:
        return today - dt.timedelta(days=1), "yesterday"
    for i, w in enumerate(WEEKDAYS):
        if re.search(rf"\b{w}\b", q):
            return today - dt.timedelta(days=(today.weekday() - i) % 7), w.capitalize()
    return None, ""


# ------------------------------------------------------------------ evidence per brief
def _n(v) -> str:
    t = repr(round(float(v), 2))
    return t[:-2] if t.endswith(".0") else t


def evidence_calls(brief: str, today: dt.date, day: dt.date | None) -> list[tuple[str, dict]]:
    d = lambda n, base=today: (base + dt.timedelta(days=n)).isoformat()
    if brief == "impact":
        two = {"start_date": d(-14), "end_date": d(0)}
        return [
            ("market_stats", {"series": "entsoe_be_afrr_price_up", **two}),
            ("market_stats", {"series": "entsoe_be_mfrr_price", **two}),
            ("market_stats", {"series": "imbalance_price", **two}),
            ("market_stats", {"series": "gi_be_price_da", **two}),
            ("market_stats", {"series": "gi_be_afrr_offered_up", **two}),
            ("market_stats", {"series": "gi_be_mfrr_offered_up", **two}),
            ("market_stats", {"series": "entsoe_nl_afrr_price_up", **two}),
            ("topic_timeline", {"topic": "all", "from_date": d(0), "to_date": d(60)}),
        ]
    if brief == "meeting" and day:
        one = {"start_date": d(0, day), "end_date": d(0, day)}
        return [
            ("market_stats", {"series": "imbalance_price", **one}),
            ("market_stats", {"series": "system_imbalance", **one}),
            ("market_stats", {"series": "gi_be_price_da", **one}),
            ("market_stats", {"series": "gi_be_wind_measured", **one}),
            ("market_stats", {"series": "elia_be_afrr_cap_up_price_max", **one}),
            ("market_stats", {"series": "imbalance_price", "start_date": d(-7, day), "end_date": d(0)}),
            ("outages_active", {"zone": "BE", "date": d(0, day)}),
            ("gridintel_analyses", {"from_date": d(-1, day), "to_date": d(1, day), "limit": 6}),
            ("outages_upcoming", {"zone": "BE", "days": 14}),
            ("topic_timeline", {"topic": "all", "from_date": d(0), "to_date": d(30)}),
        ]
    return []


CAP = {"afrr_up": "aFRR upward", "mfrr_up": "mFRR upward", "afrr_down": "aFRR downward"}


def capacity_facts(conn, today: dt.date, seen: tools.Seen) -> tuple[list[tuple[str, str]], str | None]:
    """Elia's capacity auctions over the last 30 days (sums by code, cited to the data rows), and the what-if."""
    rows = conn.execute("""
        SELECT predicate, min(happened_at)::date AS d1, max(happened_at)::date AS d2, count(*) AS n,
               sum(value_num) AS total, array_agg(DISTINCT source_id) AS sids
        FROM approved_claims
        WHERE predicate LIKE 'elia\\_be\\_%%cap\\_%%' AND happened_at >= %s::date - 30 AND happened_at < %s::date + 2
        GROUP BY predicate""", (today, today)).fetchall()
    conn.rollback()
    by = {r[0]: r for r in rows}
    if not by:
        return [], ("The data here does not include Elia's aFRR / mFRR capacity auction results yet (the Elia Open Data "
                    "capacity-bids source is proposed and waits for approval), so capacity costs are not covered.")
    out = []

    def cite(sids):
        ids = sorted(sids)[:3]
        seen.sources |= set(sids)
        return " ".join(f"[source:{i}]" for i in ids)

    def note(sids, meaning):
        for i in sorted(sids)[:3]:
            seen.context.setdefault(f"source:{i}", []).append(meaning)

    for k, label in CAP.items():
        prod, d = k.split("_")
        cost, aw = by.get(f"elia_be_{prod}_cap_{d}_cost"), by.get(f"elia_be_{prod}_cap_{d}_awarded")
        if not cost or not aw or not aw[4]:
            continue
        avg = float(cost[4]) / (float(aw[4]) * 4)          # EUR per MW per hour over all awarded MW-hours
        mean_mw = float(aw[4]) / aw[3]
        seen.values |= {round(float(cost[4]), 2), round(avg, 2), round(mean_mw, 2)}
        text = (f"{label} capacity (Elia auctions, {cost[1]} to {cost[2]}): awarded bids cost {_n(cost[4])} EUR in "
                f"total at their bid prices, an average of {_n(avg)} EUR/MW/h for {_n(mean_mw)} MW awarded per "
                f"4-hour block {cite(cost[5])}.")
        note(cost[5], f"SUM over {cost[3]} 4-hour blocks of {cost[0]} ({cost[1]}..{cost[2]}) = {_n(cost[4])} EUR; "
                      f"average price = total cost / awarded MW-hours = {_n(avg)} EUR/MW/h; mean awarded "
                      f"{_n(mean_mw)} MW per block (computed by code from Elia's published capacity bids)")
        out.append(("capacity", text))
    hi = conn.execute("""
        SELECT DISTINCT ON (predicate) id, predicate, value_num, happened_at, source_id FROM approved_claims
        WHERE predicate IN ('elia_be_afrr_cap_up_price_max', 'elia_be_mfrr_cap_up_price_max')
          AND happened_at >= %s::date - 30 ORDER BY predicate, value_num DESC""", (today,)).fetchall()
    conn.rollback()
    for cid, pred, v, t, sid in hi:
        seen.claims.add(cid)
        seen.sources.add(sid)
        seen.values.add(round(float(v), 2))
        seen.context.setdefault(f"claim:{cid}", []).append(f"HIGHEST awarded {pred} in the last 30 days: {_n(v)} "
                                                           f"EUR/MW/h, block starting {t:%Y-%m-%d %H:%M} UTC")
        out.append(("capacity", f"{'aFRR' if 'afrr' in pred else 'mFRR'} upward capacity: the highest awarded bid "
                                f"price in the last 30 days was {_n(v)} EUR/MW/h, in the 4-hour block starting "
                                f"{t:%Y-%m-%d %H:%M} UTC [claim:{cid}]."))
    sep, joint, save = (by.get(f"elia_be_frr_cap_up_{k}") for k in ("cost_separate_est", "cost_joint_est",
                                                                     "saving_joint_est"))
    if sep and joint and save and float(sep[4]):
        pct = 100 * float(save[4]) / float(sep[4])
        seen.values |= {round(float(sep[4]), 2), round(float(joint[4]), 2), round(float(save[4]), 2), round(pct, 2)}
        sids = set(sep[5]) | set(joint[5]) | set(save[5])
        out.append(("estimate", f"ESTIMATE (what-if, upper bound): from {sep[1]} to {sep[2]}, covering the same upward "
                                f"aFRR and mFRR needs from one merit order in which aFRR bids may also cover mFRR "
                                f"would have cost {_n(joint[4])} EUR instead of {_n(sep[4])} EUR with two separate "
                                f"merit orders, a saving of {_n(save[4])} EUR ({_n(pct)}%) {cite(sids)}."))
        note(sids, f"ESTIMATES computed by code from Elia's capacity bids ({sep[1]}..{sep[2]}): separate "
                   f"{_n(sep[4])} EUR, joint {_n(joint[4])} EUR, saving {_n(save[4])} EUR = {_n(pct)}% of separate. "
                   "Assumptions: same awarded MW, bids divisible, pay-as-bid, bids independent; an upper bound")
    return out, None


def document_facts(conn, queries: list[str], seen: tools.Seen, n: int = 4) -> list[tuple[str, str]]:
    """Short exact quotes from the best-matching documents (EU network codes, Elia's dataset descriptions...)."""
    out, used = [], set()
    for q in queries:
        result, shown = tools.run(conn, "search_documents", json.dumps({"query": q, "limit": 4}))
        seen |= shown
        for r in json.loads(result).get("rows") or []:
            if r["source_id"] in used or len(out) >= n:
                continue
            sent = next((s.strip() for s in re.split(r"(?<=[.;:])\s+", re.sub(r"\s+", " ", r.get("text") or ""))
                         if 60 <= len(s.strip()) <= 320 and re.search(r"capacit|procure|balanc|reserve|aFRR|mFRR|FRR",
                                                                       s, re.I)), None)
            if not sent:
                continue
            used.add(r["source_id"])
            title = r.get("title") or ""
            title = title if len(title) <= 90 else title[:90].rsplit(" ", 1)[0] + "…"
            out.append(("document", f"{r['publisher']}, {title}: \"{sent.rstrip('.;:')}\" "
                                    f"[doc:{r['chunk_id']}]."))
    return out


def meeting_extras(conn, day: dt.date, company: str | None, seen: tools.Seen):
    """Alerts on the day (code facts) and the client's units among that day's outages (reference lines)."""
    facts, refs = [], []
    rows = conn.execute("""
        SELECT id, rule, severity, happened_from, summary, source_ids FROM approved_changes
        WHERE happened_from >= %s::date AND happened_from < %s::date + 1 AND severity IN ('major', 'notable')
          AND rule NOT IN ('revision', 'validation')             -- data corrections are not grid events
          AND coalesce(predicate, '') !~ '^(gi_(de|fr|nl)|entsoe_(de|fr|nl|at)|jao_.*_(de|fr|nl))'  -- Belgium first
        ORDER BY severity = 'major' DESC, happened_from LIMIT 5""", (day, day)).fetchall()
    conn.rollback()
    for cid, rule, sev, t, summary, sids in rows:
        if not sids or not summary:
            continue
        seen.sources |= set(sids[:2])
        for tok in re.findall(r"-?\d+(?:[.,]\d+)?", summary):
            try:
                seen.values.add(float(tok.replace(",", "")))
            except ValueError:
                pass
        for i in sids[:2]:
            seen.context.setdefault(f"source:{i}", []).append(f"alert ({sev}, {rule}) on {t:%Y-%m-%d %H:%M} UTC: {summary}")
        facts.append(("alert", f"Alert ({sev}) on {t:%Y-%m-%d %H:%M} UTC: {summary.rstrip('.')} "
                               f"{' '.join(f'[source:{i}]' for i in sids[:2])}."))
    if company:
        out = conn.execute("""
            SELECT DISTINCT ON (asset_name) asset_name, fuel, unavailable_mw, planned, starts_at, ends_at
            FROM current_outages WHERE state <> 'cancelled' AND bidding_zone = 'BE' AND starts_at < %s::date + 1
              AND (ends_at IS NULL OR ends_at > %s::date) ORDER BY asset_name, unavailable_mw DESC NULLS LAST""",
                           (day, day)).fetchall()
        conn.rollback()
        for name, fuel, mw, planned, s, e in out:
            u = unit_of(name)
            if u and company in unit_groups(u):
                refs.append(unit_reference(name, u, company, fuel, planned, day))
    return facts, refs
