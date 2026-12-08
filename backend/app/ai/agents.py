"""Specialist agents. Each one is the same hosted LLM with the same read-only tools; they differ only in name and
specialty (the role prompt), so the lead agent hears several expert readings of one change. Seven are built in;
colleagues add their own on the admin page and can switch any of them off. Laya (app/ai/laya.py) picks which agents
look at a change and which evidence each one gets; app/ai/investigate.py runs them.
"""
from __future__ import annotations

import re

from psycopg.rows import dict_row

from .. import db

BUILTIN = [
    {"id": "balancing", "name": "Balancing analyst", "focus": ["Imbalance", "Balancing (1 min)"],
     "specialty": "Belgian balancing: system imbalance (SI) and area control error (ACE), the imbalance price and its parts "
                  "(marginal incremental and decremental prices, alpha), aFRR and mFRR activation, IGCC netting, and what "
                  "drives them: forecast errors of wind, solar and load, unplanned outages, and interconnector schedules."},
    {"id": "prices", "name": "Day-ahead price analyst", "focus": ["Prices"],
     "specialty": "Day-ahead prices in Belgium, France, the Netherlands and Germany (SDAC market coupling, flow-based "
                  "capacity calculation), spreads and price convergence, and their fundamentals: residual load, nuclear "
                  "availability in France and Belgium, wind in Germany and the Netherlands, gas and carbon prices (not in "
                  "the data)."},
    {"id": "renewables", "name": "Renewables and forecasting analyst", "focus": ["Wind", "Solar", "Load", "Generation by fuel"],
     "specialty": "Wind and solar output in Belgium and its neighbours, day-ahead forecast errors, load and residual load, "
                  "weather-driven patterns and their daily and seasonal cycles."},
    {"id": "grid", "name": "Grid, flows and outages analyst", "focus": ["Cross-border flows", "Outages", "Neighbour generation"],
     "specialty": "Cross-border physical flows and interconnector use, power plant outages (planned and unplanned, REMIT) "
                  "in Belgium, France, the Netherlands and Germany, and the neighbours' generation mix."},
    {"id": "reserves", "name": "Reserves and ancillary services analyst", "focus": ["FCR capacity", "Balancing (1 min)"],
     "specialty": "FCR capacity auctions (prices and demand), aFRR and mFRR activation and capacity, and what moves "
                  "reserve prices."},
    {"id": "statistician", "name": "Time-series statistician", "focus": [],
     "specialty": "Judges whether the change is real and what kind it is: a level step, a trend, a one-off spike or a "
                  "change in the daily or weekly cycle; reads autocorrelation, distributions and tails, change points and "
                  "how much a regression explains; says when a pattern could be chance, a holiday or a data problem."},
    {"id": "news", "name": "News and regulation analyst", "focus": [],
     "specialty": "Connects a change to news, market notices, regulation and REMIT messages from those days, and says "
                  "clearly when news only coincides with a change and does not explain it."},
]
CATEGORY_AGENT = {c: a["id"] for a in BUILTIN for c in a["focus"]}


def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else []


def seed() -> None:
    """Insert the built-in agents that are missing (an edited built-in agent keeps its edits)."""
    with db.pool.connection() as conn:
        for a in BUILTIN:
            conn.execute("""INSERT INTO agents (id, name, specialty, focus, builtin) VALUES (%s, %s, %s, %s, true)
                            ON CONFLICT (id) DO NOTHING""", (a["id"], a["name"], a["specialty"], a["focus"]))


def all_agents(enabled_only: bool = False) -> list[dict]:
    return _rows("SELECT * FROM agents" + (" WHERE enabled" if enabled_only else "") + " ORDER BY builtin DESC, created_at, id")


def get(agent_id: str) -> dict | None:
    r = _rows("SELECT * FROM agents WHERE id = %s", (agent_id,))
    return r[0] if r else None


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "agent"
    base, k = s, 2
    while get(s):
        s, k = f"{base}-{k}", k + 1
    return s


def save(agent_id: str | None, name: str, specialty: str, focus: list[str], enabled: bool = True) -> dict:
    name, specialty = name.strip()[:80], specialty.strip()[:1200]
    if not name or len(specialty) < 20:
        raise ValueError("an agent needs a name and a specialty of at least a sentence")
    if "@" in name + specialty:
        raise ValueError("agents are roles, not people: no e-mail addresses")
    with db.pool.connection() as conn:
        if agent_id and get(agent_id):
            conn.execute("""UPDATE agents SET name = %s, specialty = %s, focus = %s, enabled = %s, updated_at = now()
                            WHERE id = %s""", (name, specialty, focus, enabled, agent_id))
        else:
            agent_id = slug(name)
            conn.execute("INSERT INTO agents (id, name, specialty, focus, enabled) VALUES (%s, %s, %s, %s, %s)",
                         (agent_id, name, specialty, focus, enabled))
    return get(agent_id)  # type: ignore[return-value]


def delete(agent_id: str) -> bool:
    a = get(agent_id)
    if a is None:
        return False
    if a["builtin"]:
        raise ValueError("built-in agents can be switched off, not deleted")
    with db.pool.connection() as conn:
        conn.execute("DELETE FROM agents WHERE id = %s", (agent_id,))
    return True
