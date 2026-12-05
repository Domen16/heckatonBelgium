"""The label set shared by the teacher (Claude), the local classifier and human reviewers.

One prompt, one schema, one normaliser: the training data, the classifier at run time and the
review page all use exactly these definitions, so labels from the three sources compare 1:1.
"""
from __future__ import annotations

import json
import re

IMPORTANCE = ["high", "medium", "low", "none"]
PRODUCTS = ["FCR", "aFRR", "mFRR", "imbalance", "congestion management", "CRM", "flexibility",
            "market coupling", "storage"]
ITEM_TYPES = ["news", "legislation", "consultation", "decision", "company announcement", "report", "other"]
MARKETS = ["BE", "NL", "FR", "DE", "LU", "GB", "EU", "other"]
STANCES = ["supports", "opposes", "mixed", "no position"]

# Role profiles: what each kind of colleague follows. To confirm with Elia's experts on day 1.
ROLES = {
    "balancing": {"label": "Balancing products (FCR, aFRR, mFRR, imbalance)", "products": ["FCR", "aFRR", "mFRR", "imbalance"]},
    "flexibility": {"label": "Congestion, flexibility and storage", "products": ["congestion management", "flexibility", "storage"]},
    "market-design": {"label": "Market design (CRM, market coupling)", "products": ["CRM", "market coupling"]},
    "key-accounts": {"label": "Key accounts (BSPs, all products)", "products": PRODUCTS},
}

SYSTEM_PROMPT = f"""You label news items for the market teams of Elia, the Belgian electricity transmission system operator.
The teams run Elia's market solutions: balancing products (FCR, aFRR, mFRR) and the imbalance settlement, congestion
management, the capacity remuneration mechanism (CRM), flexibility services and storage integration, and market coupling.
They meet balancing service providers (BSPs) and other market parties.

Return one JSON object with these fields:
- importance: "high" if it changes rules, prices, products or a market party's position relevant to these teams
  (new regulation or decision, consultation, product change, large new asset or market entry, extreme market event);
  "medium" if it is useful context for these teams (market trends, a neighbouring TSO's change, an EU process step);
  "low" if it touches the power sector but hardly these teams; "none" if it is unrelated to the electricity market.
- products: which of {json.dumps(PRODUCTS)} the item concerns; [] if none.
- item_type: one of {json.dumps(ITEM_TYPES)}.
- markets: countries or zones concerned, from {json.dumps(MARKETS)}; [] if none.
- companies: names of companies or organisations the item is about (not people, never personal names); [] if none.
- stance: for a position statement or consultation response, the organisation's stance on the proposal it discusses,
  one of {json.dumps(STANCES)}; "no position" for plain news.
Judge only from the text given. Items can be in English, Dutch, French or German."""

LABEL_FIELDS = ["importance", "products", "item_type", "markets", "companies", "stance"]

# JSON schema for structured outputs (Claude, Ollama, Gemini all accept this subset).
SCHEMA = {
    "type": "object",
    "properties": {
        "importance": {"type": "string", "enum": IMPORTANCE},
        "products": {"type": "array", "items": {"type": "string", "enum": PRODUCTS}},
        "item_type": {"type": "string", "enum": ITEM_TYPES},
        "markets": {"type": "array", "items": {"type": "string", "enum": MARKETS}},
        "companies": {"type": "array", "items": {"type": "string"}},
        "stance": {"type": "string", "enum": STANCES},
    },
    "required": LABEL_FIELDS,
    "additionalProperties": False,
}

# Teacher schema: same fields plus a short reason, shown to reviewers (never used as a training target).
TEACHER_SCHEMA = {
    **SCHEMA,
    "properties": {**SCHEMA["properties"], "reason": {"type": "string"}},
    "required": LABEL_FIELDS + ["reason"],
}


def item_text(item: dict, max_chars: int = 1500) -> str:
    """The user message for one news item. Identical for teacher, student and training data."""
    summary = re.sub(r"\s+", " ", item.get("summary") or "").strip()
    if len(summary) > max_chars:
        summary = summary[:max_chars].rsplit(" ", 1)[0] + " …"
    published = item.get("published_at")
    date = published.date().isoformat() if hasattr(published, "date") else (str(published)[:10] if published else "unknown")
    return (f"Source: {item.get('source')}\nLanguage: {item.get('language') or 'unknown'}\nPublished: {date}\n"
            f"Title: {item.get('title')}\nText: {summary or '(no text)'}")


def _pick(value, allowed: list[str]) -> str | None:
    if not isinstance(value, str):
        return None
    v = value.strip().lower()
    for a in allowed:
        if a.lower() == v:
            return a
    return None


def _pick_list(values, allowed: list[str]) -> list[str]:
    if isinstance(values, str):
        values = [values]
    out: list[str] = []
    for v in values or []:
        p = _pick(v, allowed)
        if p and p not in out:
            out.append(p)
    return out


def normalise(raw: dict) -> dict:
    """Coerce a model's output into the label set. Raises ValueError if importance is missing."""
    importance = _pick(raw.get("importance"), IMPORTANCE)
    if importance is None:
        raise ValueError(f"no valid importance in {raw!r:.200}")
    companies = []
    for c in raw.get("companies") or []:
        if isinstance(c, str) and c.strip() and c.strip() not in companies:
            companies.append(c.strip()[:80])
    return {
        "importance": importance,
        "products": _pick_list(raw.get("products"), PRODUCTS),
        "item_type": _pick(raw.get("item_type"), ITEM_TYPES) or "other",
        "markets": _pick_list(raw.get("markets"), MARKETS),
        "companies": companies[:10],
        "stance": _pick(raw.get("stance"), STANCES) or "no position",
    }


def parse_json(text: str) -> dict:
    """First JSON object in a model's reply (tolerates code fences and stray text)."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"no JSON object in reply: {text[:200]!r}")
    return json.loads(m.group(0))


def target_json(label: dict) -> str:
    """The exact assistant output the student is trained to produce (compact, fixed key order)."""
    return json.dumps({k: label[k] for k in LABEL_FIELDS}, ensure_ascii=False, separators=(", ", ": "))
