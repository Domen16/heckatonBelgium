"""Everything a colleague can follow: graphs, news topics (products, item types, markets), companies and
anomaly rules. Each option has a short text that describes it for the embeddings and the LLM."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from psycopg.rows import dict_row

from .. import anomalies, db
from .taxonomy import ITEM_TYPES, MARKETS, PRODUCTS

KINDS = ["series", "rule", "product", "item_type", "market", "company"]
KIND_LABELS = {"series": "Graphs", "rule": "Anomaly alerts", "product": "News topics", "item_type": "Kinds of news",
               "market": "Markets", "company": "Companies"}

PRODUCT_TEXT = {
    "FCR": "FCR, Frequency Containment Reserve: primary reserve capacity procured in daily cross-border auctions "
           "(4-hour blocks), FCR prices and demand, battery participation.",
    "aFRR": "aFRR, automatic Frequency Restoration Reserve: secondary reserve, aFRR capacity and energy bids, "
            "PICASSO platform, activation volumes and prices.",
    "mFRR": "mFRR, manual Frequency Restoration Reserve: tertiary reserve, mFRR energy and capacity, MARI platform.",
    "imbalance": "Imbalance settlement: system imbalance, imbalance price, balance responsible parties (BRPs), "
                 "alpha component, incentives, imbalance netting (IGCC).",
    "congestion management": "Grid congestion management: redispatch, grid capacity, connection queues, "
                             "cross-border capacity calculation, network codes on congestion.",
    "CRM": "Capacity Remuneration Mechanism (CRM): capacity auctions, adequacy, security of supply, capacity contracts.",
    "flexibility": "Flexibility: demand response, flexibility services, aggregators, consumer flexibility, "
                   "flexibility markets and the transfer of energy.",
    "market coupling": "Market coupling: day-ahead and intraday coupling (SDAC, SIDC), flow-based capacity, bidding zones, "
                       "power exchanges, 15-minute products.",
    "storage": "Energy storage: batteries, pumped hydro, storage projects and business cases, grid fees for storage.",
}
ITEM_TYPE_TEXT = {
    "news": "General news reports on energy markets.",
    "legislation": "Legislation and regulation: new laws, EU regulations and directives, network codes.",
    "consultation": "Public consultations by regulators, TSOs or the European Commission, and responses to them.",
    "decision": "Decisions by regulators (CREG, ACER) or authorities: approvals, tariffs, methodologies.",
    "company announcement": "Company announcements: market parties' projects, results, investments, press releases.",
    "report": "Reports and studies: market monitoring reports, adequacy studies, analyses.",
    "other": "Other publications.",
}
MARKET_TEXT = {
    "BE": "Belgium: Belgian electricity market, Elia, CREG.", "NL": "Netherlands: Dutch electricity market, TenneT, ACM.",
    "FR": "France: French electricity market, RTE, CRE.", "DE": "Germany: German electricity market, German TSOs, BNetzA.",
    "LU": "Luxembourg electricity market.", "GB": "Great Britain: British electricity market, National Grid, Ofgem.",
    "EU": "European Union level: European Commission, ACER, ENTSO-E, EU energy policy.", "other": "Other countries.",
}
# Extra words per graph category, so a description in plain words finds the right graphs.
CATEGORY_TEXT = {
    "Imbalance": "balancing, imbalance settlement, BRP portfolio, real-time system state",
    "Balancing (1 min)": "real-time balancing, activated reserves, minute data",
    "Prices": "wholesale electricity prices, day-ahead auction, trading, market coupling",
    "Load": "electricity demand, consumption, load forecasting",
    "Wind": "wind power, renewables, forecast accuracy",
    "Solar": "solar power, photovoltaics, renewables, forecast accuracy",
    "Generation by fuel": "generation mix, power plants, production",
    "Cross-border flows": "interconnectors, cross-border exchanges, import and export",
    "FCR capacity": "frequency containment reserve, ancillary services, reserve capacity auctions",
}


def _series() -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT s.id, s.name, s.unit, s.category, s.description,
                                  (SELECT max(o.ts) FROM observations o WHERE o.series_id = s.id) AS last_ts,
                                  (SELECT min(o.ts) FROM observations o WHERE o.series_id = s.id) AS first_ts
                           FROM series s ORDER BY s.category, s.id""")
            return cur.fetchall()


def _companies(min_count: int = 2) -> list[str]:
    with db.pool.connection() as conn:
        rows = conn.execute("""SELECT c, count(DISTINCT news_id) FROM news_labels, unnest(companies) AS c
                               GROUP BY c HAVING count(DISTINCT news_id) >= %s ORDER BY 2 DESC LIMIT 60""",
                            (min_count,)).fetchall()
    return [r[0] for r in rows]


def all_options() -> list[dict]:
    """[{kind, key, label, group, text}] for every option."""
    out, now = [], datetime.now(timezone.utc)
    for s in _series():
        text = (f"Graph: {s['name']} ({s['unit']}). {s['category']}: {CATEGORY_TEXT.get(s['category'], '')}. "
                f"{s['description'] or ''}").strip()
        recent = bool(s["last_ts"] and s["last_ts"] > now - timedelta(days=30))
        history_days = (s["last_ts"] - s["first_ts"]).days if s["last_ts"] and s["first_ts"] else 0
        out.append({"kind": "series", "key": s["id"], "label": s["name"], "group": s["category"], "unit": s["unit"],
                    "text": text, "recent": recent, "history_days": history_days})
    for r in anomalies.rules():
        out.append({"kind": "rule", "key": r.id, "label": r.label, "group": "Anomaly rules", "series": r.series_id,
                    "text": f"Anomaly alert: {r.label} on {r.series_id} (threshold {r.threshold:g} {r.unit})."})
    out += [{"kind": "product", "key": p, "label": p, "group": "Products", "text": PRODUCT_TEXT.get(p, p)} for p in PRODUCTS]
    out += [{"kind": "item_type", "key": t, "label": t, "group": "Kinds of news", "text": ITEM_TYPE_TEXT.get(t, t)} for t in ITEM_TYPES]
    out += [{"kind": "market", "key": m, "label": m, "group": "Markets", "text": MARKET_TEXT.get(m, m)} for m in MARKETS]
    out += [{"kind": "company", "key": c, "label": c, "group": "Companies", "text": f"Company or organisation: {c}."}
            for c in _companies()]
    return out


def option_key(o: dict) -> str:
    return f"{o['kind']}:{o['key']}"
