"""Personalised relevance: match intelligence events (intel cards) against ONE user's profile. Plain code, no model, $0.

The events are the intel cards every agent already produces (agent/agent/cards.py: market flags, outages, grid mix,
consultations, company positions, technology and geopolitical signals, news). This module only RANKS them for a
person and says why; it never changes, creates or hides a card for anyone else.

Inputs
  persona   one entry of common/personas.json (responsibilities -> intel category weights, recency half-life)
  profile   the user's own choices (user_profiles, migration 53): markets, countries, products, companies,
            technologies, topics
  labels    display names: {"companies": {id: name}, "topics": {key: label}}

Factors (each one that applies becomes a reason the user can read)
  responsibility  how much the persona's job weighs the card's category (persona.intel_categories, 0..1)
  products        the card's products (tags, or read off its topics: afrr -> aFRR) meet the user's products / markets
  geography       the card's countries meet the user's countries (no overlap: weighted down, not hidden)
  companies       the card names a company the user follows
  technologies    the card is about a technology the user follows
  topics          the card is about a regulatory / market topic the user follows
  significance    the card's severity (major, notable, info)
  data quality    verified > estimate > unconfirmed
  recency         halves every persona.recency_half_life_hours; upcoming dates fade half as fast (floor 0.3)

score = relevance x significance x quality x recency, where relevance = 0.15 + 0.5 x responsibility + matches.
A card with no responsibility weight and no personal match is left out.
"""
from __future__ import annotations

import datetime as dt
import re

SIGNIFICANCE = {"major": 1.0, "notable": 0.75, "info": 0.45}
QUALITY = {"verified": 1.0, "estimate": 0.6, "unconfirmed": 0.4}
QUALITY_TEXT = {"verified": "verified against an approved source",
                "estimate": "an estimate, not a fact",
                "unconfirmed": "not confirmed yet"}
MATCH_WEIGHT = {"companies": 0.45, "products": 0.35, "technologies": 0.3, "topics": 0.3, "geography": 0.15}
OFF_REGION = 0.6                       # the card is clearly about other countries only
CATEGORY_WORDS = {"market": "market prices and anomalies", "outages": "outages", "gridmix": "generation and demand",
                  "regulatory": "regulation and consultations", "companies": "company positions",
                  "technology": "technology developments", "geopolitics": "geopolitical risks",
                  "news": "news", "financial": "company financials", "infrastructure": "grid procurement"}
# who publishes for which country (regulatory and news cards carry a publisher, not a country)
PUBLISHER_REGION = {"creg": "BE", "elia": "BE", "vreg": "BE", "cwape": "BE", "brugel": "BE", "fluvius": "BE",
                    "acer": "EU", "european commission": "EU", "entso-e": "EU", "eu": "EU", "rte": "FR",
                    "cre": "FR", "acm": "NL", "tennet": "NL", "bundesnetzagentur": "DE", "50hertz": "DE",
                    "e-control": "AT", "ofgem": "GB"}
COUNTRY_CODE = re.compile(r"(?:^|_)(be|nl|fr|de|at|gb|lu)(?:_|$)")
BELGIUM = re.compile(r"\b(belgi(?:um|an|que|ë)|elia)\b", re.I)


def _set(xs) -> set:
    return {x for x in (xs or []) if x is not None}


def card_regions(card: dict) -> set[str]:
    """Countries a card is about, read from its own fields (zone, regions, series key, publisher, title)."""
    ref = card.get("ref") or {}
    out: set[str] = set()
    if ref.get("zone"):
        out.add(str(ref["zone"]).upper()[:2])
    for r in ref.get("regions") or []:
        out.add(str(r).upper())
    series = ref.get("series")
    if isinstance(series, str):
        m = COUNTRY_CODE.search(series)
        out.add(m.group(1).upper() if m else "BE")        # series without a country code are Elia's (Belgium)
    if card.get("category") == "gridmix":
        out.add("BE")
    for s in card.get("sources") or []:
        reg = PUBLISHER_REGION.get(str(s.get("publisher") or "").strip().lower())
        if reg:
            out.add(reg)
    if BELGIUM.search(card.get("title") or ""):
        out.add("BE")
    return out


def card_products(card: dict, topic_products: dict) -> set[str]:
    tags = card.get("tags") or {}
    return _set(tags.get("products")) | {topic_products[t] for t in tags.get("topics") or [] if t in topic_products}


def expand_profile(profile: dict, registry: dict) -> dict:
    """The profile with its markets turned into the products and topics they cover (from the registry)."""
    markets = {m["key"]: m for m in registry["options"]["markets"]}
    products, topics = _set(profile.get("products")), _set(profile.get("topics"))
    for mk in profile.get("markets") or []:
        m = markets.get(mk) or {}
        products |= _set(m.get("products"))
        topics |= _set(m.get("topics"))
    return {"products": products, "topics": topics, "technologies": _set(profile.get("technologies")),
            "companies": {int(c) for c in profile.get("companies") or []}, "countries": _set(profile.get("countries"))}


def _age_hours(card: dict, now: dt.datetime) -> float | None:
    when = card.get("happened_at")
    if when is None:
        return None
    if isinstance(when, str):
        when = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return (now - when).total_seconds() / 3600


def _when_text(age_h: float) -> str:
    if age_h < 0:
        d = -age_h / 24
        return f"due in {d:.0f} day{'s' if round(d) != 1 else ''}" if d >= 1 else f"due in {-age_h:.0f} h"
    if age_h < 1:
        return "less than an hour ago"
    if age_h < 48:
        return f"{age_h:.0f} h ago"
    return f"{age_h / 24:.0f} days ago"


def _names(ids, labels: dict) -> str:
    names = [str(labels.get(i, labels.get(str(i), i))) for i in sorted(ids, key=str)]
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def score(card: dict, persona: dict, profile: dict, registry: dict, now: dt.datetime | None = None,
          labels: dict | None = None) -> dict | None:
    """One card scored for one user: {score, level, why, reasons[], factors{}} or None when it does not concern them."""
    now = now or dt.datetime.now(dt.timezone.utc)
    labels = labels or {}
    prof = expand_profile(profile, registry)
    cat = card.get("category") or ""
    tags = card.get("tags") or {}
    reasons: list[dict] = []
    factors: dict[str, float] = {}

    role = float(persona["intel_categories"].get(cat, 0.0))
    factors["responsibility"] = role
    if role >= 0.5:
        reasons.append({"factor": "responsibility", "effect": "+",
                        "text": f"Your role ({persona['name']}) follows {CATEGORY_WORDS.get(cat, cat)}"})

    matched = 0.0
    hits = {
        "companies": _set(int(c) for c in tags.get("companies") or [] if str(c).isdigit()) & prof["companies"],
        "products": card_products(card, registry["options"].get("topic_products", {})) & prof["products"],
        "technologies": _set(tags.get("topics")) & prof["technologies"],
        "topics": (_set(tags.get("topics")) & prof["topics"]) - prof["technologies"],
    }
    text = {
        "companies": lambda s: f"Mentions {_names(s, labels.get('companies', {}))}, which you follow",
        "products": lambda s: f"About {_names(s, {})}, {'one of your products' if len(s) == 1 else 'your products'}",
        "technologies": lambda s: f"On {_names(s, labels.get('topics', {}))}, a technology you follow",
        "topics": lambda s: f"On {_names(s, labels.get('topics', {}))}, a topic you follow",
    }
    for f, s in hits.items():
        factors[f] = MATCH_WEIGHT[f] if s else 0.0
        if s:
            matched += MATCH_WEIGHT[f]
            reasons.append({"factor": f, "effect": "+", "text": text[f](s)})

    regions = card_regions(card)
    geo = 1.0
    factors["geography"] = 0.0
    if regions and prof["countries"]:
        common = regions & prof["countries"]
        if common:
            matched += MATCH_WEIGHT["geography"]
            factors["geography"] = MATCH_WEIGHT["geography"]
            reasons.append({"factor": "geography", "effect": "+", "text": f"Concerns {', '.join(sorted(common))}"})
        else:
            geo = OFF_REGION
            factors["geography"] = -(1 - OFF_REGION)
            reasons.append({"factor": "geography", "effect": "-",
                            "text": f"About {', '.join(sorted(regions)[:3])}, outside your countries"})

    if role < 0.05 and matched == 0:
        return None
    relevance = 0.15 + 0.5 * role + matched

    sev = card.get("severity") or "info"
    sig = SIGNIFICANCE.get(sev, 0.45)
    factors["significance"] = sig
    if sev != "info":
        reasons.append({"factor": "significance", "effect": "+", "text": f"{sev.capitalize()} event"})

    status = card.get("status") or "unconfirmed"
    q = QUALITY.get(status, 0.4)
    factors["data_quality"] = q
    reasons.append({"factor": "data_quality", "effect": "+" if q == 1.0 else "-",
                    "text": f"Data quality: {QUALITY_TEXT.get(status, status)}"})

    age = _age_hours(card, now)
    half = float(persona["recency_half_life_hours"])
    if age is None:
        rec = 0.5
    elif age < 0:                                         # an upcoming date (a deadline, a planned outage)
        rec = max(0.3, 0.5 ** (-age / (2 * half)))        # nearer is more pressing; fades half as fast as the past
    else:
        rec = max(0.1, 0.5 ** (age / half))   # old but still relevant items never vanish entirely
    factors["recency"] = round(rec, 3)
    if age is not None:
        reasons.append({"factor": "recency", "effect": "+" if rec >= 0.5 else "-", "text": _when_text(age)})

    s = relevance * geo * sig * q * rec
    level = "high" if s >= 0.45 else "medium" if s >= 0.2 else "low"
    personal = [r["text"] for r in reasons if r["effect"] == "+" and r["factor"] in
                ("companies", "products", "technologies", "topics", "geography", "responsibility")]
    why = "; ".join(personal[:3]) or "Close to your role"
    return {"score": round(s, 4), "level": level, "why": why + ".", "reasons": reasons,
            "factors": {k: round(v, 3) for k, v in factors.items()}}


def rank(cards: list[dict], persona: dict, profile: dict, registry: dict, now: dt.datetime | None = None,
         labels: dict | None = None, limit: int = 20, min_level: str = "low",
         categories: list[str] | None = None) -> list[dict]:
    """The cards that concern this user, best first, each with its relevance. At most 4 per category in the top
    `limit`, so one busy agent (e.g. 300 market flags) cannot fill the whole feed."""
    order = {"high": 0, "medium": 1, "low": 2}
    scored, seen = [], set()
    for c in cards:
        if c.get("category") == "summary" or (categories and c.get("category") not in categories):
            continue
        dup = (c.get("category"), c.get("title"), str(c.get("happened_at")))
        if dup in seen:                                   # the same event from two messages or versions: show once
            continue
        seen.add(dup)
        r = score(c, persona, profile, registry, now, labels)
        if r and order[r["level"]] <= order[min_level]:
            scored.append({**c, "relevance": r})
    scored.sort(key=lambda c: -c["relevance"]["score"])
    picked, per, rest = [], {}, []
    for c in scored:
        if per.get(c["category"], 0) < 4:
            picked.append(c)
            per[c["category"]] = per.get(c["category"], 0) + 1
        else:
            rest.append(c)
    return (picked + rest)[:limit]
