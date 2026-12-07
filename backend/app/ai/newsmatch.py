"""News scout: finds news published around an event and ranks it, without an LLM.

Score = labels from the classifier (importance, products that match the event, Belgian market)
plus multilingual keywords as a fallback for unlabelled items, minus distance in time. The same
story from several outlets is counted once ("also reported by").
"""
from __future__ import annotations

import re
from datetime import timedelta

from psycopg.rows import dict_row

from .. import db

LABEL_PRIORITY = "CASE l.labeler WHEN 'human' THEN 0 WHEN 'claude' THEN 1 ELSE 2 END"

# Lower-case stems in EN / NL / FR / DE.
KEYWORDS = {
    "imbalance": ["imbalance", "onbalans", "déséquilibre", "desequilibre", "ausgleichsenergie", "regelenergie", "balancing",
                  "afrr", "mfrr", "reserve", "frequenc"],
    "prices": ["price spike", "negative price", "negatieve prijs", "prix négatif", "negative strompreis", "day-ahead", "day ahead",
               "power price", "electricity price", "stroomprijs", "elektriciteitsprijs", "prix de l'électricité", "strompreis",
               "epex", "market coupling", "price cap"],
    "supply": ["outage", "nuclear", "doel", "tihange", "gas plant", "interconnector", "nemo link", "alegro", "storm", "heatwave",
               "cold spell", "dunkelflaute", "kernenergie", "nucléaire", "panne", "storing"],
    "renewables": ["wind", "solar", "zon", "solaire", "photovolta", "offshore", "curtailment"],
    "fcr": ["fcr", "frequency containment", "regelleistung", "primary reserve"],
    "belgium": ["belgi", "elia", "creg", "doel", "tihange"],
}
# Keywords match at the start of a word ("frequenc" matches "frequency", "elia" does not match "reliance").
_KW = {t: re.compile(r"\b(?:" + "|".join(re.escape(k) for k in ks) + r")", re.I) for t, ks in KEYWORDS.items()}
RULE_TOPICS = {
    "imbalance_price_extreme": ["imbalance", "supply", "belgium"],
    "system_imbalance_large": ["imbalance", "supply", "renewables", "belgium"],
    "da_price_negative": ["prices", "renewables", "belgium"],
    "da_price_high": ["prices", "supply", "belgium"],
    "da_price_jump": ["prices", "supply", "belgium"],
    "wind_forecast_miss": ["renewables", "imbalance", "belgium"],
    "solar_forecast_miss": ["renewables", "imbalance", "belgium"],
    "load_forecast_miss": ["supply", "imbalance", "belgium"],
    "fcr_price_jump": ["fcr", "imbalance"],
    "forced_outage": ["supply", "prices", "belgium"],
}
IMPORTANCE_SCORE = {"high": 3.0, "medium": 2.0, "low": 0.5, "none": -4.0}


def _tokens(title: str) -> set[str]:
    return {t for t in re.findall(r"[a-zà-ÿ0-9]{3,}", title.lower())}


def _same_story(a: str, b: str) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / len(ta | tb) >= 0.5


def candidates(start, end, limit: int = 200) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(f"""SELECT n.id, n.source, n.url, n.title, n.summary, n.language, n.scope, n.published_at,
                                   lab.labeler, lab.importance, lab.products, lab.markets, lab.item_type, lab.companies
                            FROM news_items n
                            LEFT JOIN LATERAL (SELECT * FROM news_labels l WHERE l.news_id = n.id
                                               ORDER BY {LABEL_PRIORITY} LIMIT 1) lab ON true
                            WHERE n.published_at >= %s AND n.published_at < %s AND n.scope <> 'general'
                            ORDER BY n.published_at DESC LIMIT %s""", (start, end, limit))
            return cur.fetchall()


def votes(event_id: int) -> dict[int, int]:
    """Net thumbs per news item for this event (colleagues' feedback)."""
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT target_id, sum(rating) FROM feedback WHERE kind = 'event_news' AND context_id = %s
                               GROUP BY target_id""", (event_id,)).fetchall()
    return {r[0]: int(r[1]) for r in rows}


def rank(ev: dict, products: list[str], top: int = 8, topics: list[str] | None = None) -> dict:
    """Ranked, de-duplicated news for an event (or any time window with topics), with the reasons for each score."""
    start, end = ev["ts_start"] - timedelta(hours=24), ev["ts_end"] + timedelta(hours=12)
    items = candidates(start, end)
    topics = topics or RULE_TOPICS.get(ev.get("rule") or "", ["belgium"])
    fb = votes(ev["id"]) if ev.get("id") else {}
    scored = []
    for n in items:
        text = f"{n['title']} {n['summary'] or ''}".lower()
        score, why = 0.0, []
        if n["importance"]:
            score += IMPORTANCE_SCORE[n["importance"]]
            why.append(f"importance {n['importance']} ({n['labeler']} label)")
            overlap = [p for p in (n["products"] or []) if p in products]
            if overlap:
                score += 2.0 * len(overlap)
                why.append("products " + ", ".join(overlap))
            if "BE" in (n["markets"] or []):
                score += 1.0
                why.append("Belgian market")
        hits = [t for t in topics if t != "belgium" and _KW[t].search(text)]
        if hits and "belgium" in topics and _KW["belgium"].search(text):
            hits.append("belgium")  # Belgium on its own says nothing about the event; it only strengthens a topical hit
        if not n["importance"] and len(hits) < 2:
            continue  # unlabelled items need two keyword groups to count; the classifier's labels do better
        if hits:
            score += (0.5 if n["importance"] else 1.0) * len(hits)
            why.append("keywords: " + ", ".join(hits))
        hours = abs((n["published_at"] - ev["ts_start"]).total_seconds()) / 3600
        score -= hours / 24
        if fb.get(n["id"]):
            score += 3.0 * fb[n["id"]]
            why.append(f"colleague feedback {fb[n['id']]:+d}")
        scored.append({**n, "score": round(score, 2), "why": why})
    scored.sort(key=lambda n: -n["score"])
    kept: list[dict] = []
    for n in scored:
        dup = next((k for k in kept if _same_story(k["title"], n["title"])), None)
        if dup:
            dup.setdefault("also", []).append({"source": n["source"], "url": n["url"]})
            continue
        n["also"] = []
        kept.append(n)
    relevant = [n for n in kept if n["score"] > 0][:top]
    for i, n in enumerate(relevant, 1):
        n["ref"] = f"N{i}"
    return {"window": {"start": start, "end": end}, "n_candidates": len(items), "items": relevant,
            "labelled": sum(1 for n in items if n["importance"])}
