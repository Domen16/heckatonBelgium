"""Names, shared by every agent: the resolver's alias list made usable everywhere.

  norm("Commission de Régulation de l'Électricité")  -> "commission de regulation de l electricite"
  other_names(conn, ["CREG"])  -> {"CREG", "Commission for Electricity and Gas Regulation",
                                   "Commission de Régulation de l'Électricité et du Gaz", ...}

Watches use other_names() so a watch on "CREG" also catches the French and Dutch names, and a topic
"BSP" also catches "balancing service provider". Document search uses names_in() to add a thing's
other names to the keyword search. Both follow the resolver's merges (canonical_entity).
"""
from __future__ import annotations

import re
import unicodedata


def norm(name: str) -> str:
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return re.sub(r"^the ", "", t)


def other_names(conn, names: list[str] | None) -> set[str]:
    """The given names plus every alias of the bubble each one belongs to (after merges)."""
    out = set(names or [])
    if not names:
        return out
    try:
        rows = conn.execute("""
            SELECT a2.alias FROM entity_aliases a1
            JOIN entity_aliases a2 ON canonical_entity(a2.entity_id) = canonical_entity(a1.entity_id)
            WHERE a1.alias_norm = ANY(%s)""", ([norm(n) for n in names],)).fetchall()
    except Exception:          # no graph tables yet (older database): fall back to the names as given
        getattr(conn, "connection", conn).rollback()
        return out
    return out | {r[0] for r in rows}


def names_in(conn, text: str, limit: int = 8) -> list[tuple[str, list[str]]]:
    """Known names that appear in `text`, each with its other names: [("BSP", ["balancing service provider"])]."""
    t = f" {norm(text)} "
    try:
        rows = conn.execute("""
            SELECT a1.alias, array_agg(DISTINCT a2.alias)
            FROM entity_aliases a1
            JOIN entity_aliases a2 ON canonical_entity(a2.entity_id) = canonical_entity(a1.entity_id)
                                  AND a2.alias_norm <> a1.alias_norm
            WHERE length(a1.alias_norm) >= 3 AND position(' ' || a1.alias_norm || ' ' IN %s) > 0
            GROUP BY a1.alias LIMIT %s""", (t, limit)).fetchall()
    except Exception:
        getattr(conn, "connection", conn).rollback()
        return []
    return [(a, list(o)) for a, o in rows]
