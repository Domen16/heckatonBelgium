"""/kg/*: the knowledge graph through the ontology (migration 46). Read-only, no model call, $0.

  GET /kg/types              the taxonomy and relation types, with counts
  GET /kg/entities           search entities by name, other name or canonical id; filter by type, family, country
  GET /kg/entity/{eid}       the entity's wiki page: overview, names, metrics, events, timeline, connections,
                             projects, risks and opportunities, evidence, relevance to Elia, page history
  GET /kg/subgraph           a bounded subgraph around one entity (1-3 hops) with type / relation / country / time /
                             status filters; each edge carries its evidence
  GET /kg/relations          verified relations as a flat list (for other agents: Strategic Impact)
  GET /kg/quality            the latest quality run, the one before it, and the history of every run

Statuses: confirmed (written by code from the source's own metadata), verified (model-extracted, quote found by code,
judged supported by a second model), inferred (no line says it: named together in several documents; computed here,
never stored, never shown unless asked for). Nothing is invented: a value the data does not hold is returned as
{"available": false, "reason": ...}.
"""
from __future__ import annotations

import collections
import re
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Query

from common import ontology

from .main import EDGE_SQL, _edge, _event_alerts, app, db, require

ELIA_NAMES = ("Elia", "Elia Group", "Elia Transmission Belgium", "50Hertz")
MAX_NODES = 400
TECH_TOPIC = {  # technology entity name (normalised words) -> technology agent's topic key
    "offshore wind": "offshore_hvdc", "hvdc": "offshore_hvdc", "battery": "storage", "storage": "storage",
    "bess": "storage", "pumped": "storage", "heat pump": "electrification", "ev charging": "electrification",
    "electric vehicles": "electrification", "vehicle to grid": "electrification", "v2g": "electrification",
    "hydrogen": "hydrogen", "electroly": "hydrogen", "solar": "solar", "photovoltaic": "solar",
    "nuclear": "nuclear", "smr": "nuclear", "dynamic line rating": "grid_tech", "grid forming": "grid_tech",
    "phase shifting": "grid_tech", "statcom": "grid_tech", "synchronous condenser": "grid_tech",
    "superconducting": "grid_tech", "smart meter": "grid_tech", "demand response": "grid_tech"}
UNAVAILABLE = lambda reason: {"available": False, "reason": reason}


def _ents(conn, ids) -> dict[int, dict]:
    ids = list(ids)
    if not ids:
        return {}
    return {r["id"]: r for r in conn.execute(
        """SELECT e.id, e.kind, e.name, coalesce(c.type_key, CASE e.kind WHEN 'document' THEN 'document'
                  WHEN 'event' THEN 'event' ELSE 'organisation' END) AS type, c.canonical_key,
                  coalesce(c.country, e.country) AS country
           FROM entities e LEFT JOIN current_entity_classes c ON c.entity_id = e.id WHERE e.id = ANY(%s)""",
        (ids,)).fetchall()}


def _rel(conn) -> dict[str, tuple[str, bool]]:
    return {r["predicate"]: (r["relation_type"], r["inverted"])
            for r in conn.execute("SELECT predicate, relation_type, inverted FROM predicate_relation_types")}


def _annotate(e: dict, rel: dict) -> dict:
    rt, inv = rel.get(e["predicate"], ("MENTIONS", False))
    e["relation_type"] = rt
    e["reads"] = {"subject": e["target"] if inv else e["source"], "object": e["source"] if inv else e["target"]}
    e["status"] = ontology.relation_status(e["verdict"], e.get("origin"))
    e["confidence"] = ontology.STATUS_CONFIDENCE[e["status"]]
    return e


def _elia_ids(conn) -> set[int]:
    rows = conn.execute("""SELECT DISTINCT canonical_entity(a.entity_id) AS id FROM entity_aliases a
                           WHERE a.alias_norm = ANY(%s)""", ([ontology.norm(n) for n in ELIA_NAMES],)).fetchall()
    return {r["id"] for r in rows}


# ------------------------------------------------------------------ taxonomy and search
@app.get("/kg/types", tags=["knowledge graph"], summary="The ontology: entity types and relation types, with counts")
def kg_types(user=Depends(require("read")), conn=Depends(db)):
    counts = {r["type_key"]: r["n"] for r in conn.execute(
        "SELECT type_key, count(*) AS n FROM kg_entities GROUP BY 1")}
    rel = {r["relation_type"]: r["n"] for r in conn.execute(
        "SELECT relation_type, count(*) AS n FROM kg_relations GROUP BY 1")}
    types = [dict(r, count=counts.get(r["key"], 0)) for r in conn.execute(
        "SELECT key, label, family, description FROM entity_types ORDER BY family, label")]
    rels = [dict(r, count=rel.get(r["key"], 0)) for r in conn.execute(
        "SELECT key, label, description FROM relation_types ORDER BY key")]
    countries = conn.execute("""SELECT country, count(*) AS n FROM kg_entities WHERE country IS NOT NULL
                                GROUP BY 1 ORDER BY 2 DESC""").fetchall()
    return {"families": list(ontology.FAMILIES), "types": types, "relation_types": rels, "countries": countries,
            "statuses": [{"key": k, "confidence": v} for k, v in ontology.STATUS_CONFIDENCE.items()]}


@app.get("/kg/entities", tags=["knowledge graph"],
         summary="Find entities by name, other name (any language) or canonical id; filter by type, family, country")
def kg_entities(q: str | None = None, types: str | None = Query(None, description="comma list of type keys"),
                family: str | None = None, country: str | None = None, min_lines: int = 0,
                include_documents: bool = False, limit: int = 50,
                user=Depends(require("read")), conn=Depends(db)):
    tl = [t.strip() for t in types.split(",") if t.strip()] if types else None
    rows = conn.execute("""
        WITH hit AS (SELECT DISTINCT canonical_entity(a.entity_id) AS id FROM entity_aliases a
                     WHERE %(q)s::text IS NOT NULL AND (a.alias ILIKE '%%' || %(q)s || '%%' OR a.alias_norm = %(qn)s))
        SELECT k.id, k.kind, k.name, k.type_key AS type, k.type_label, k.family, k.canonical_key, k.country,
               k.type_confidence, k.lines
        FROM kg_entities k
        WHERE (%(q)s::text IS NULL OR k.name ILIKE '%%' || %(q)s || '%%' OR k.canonical_key ILIKE '%%' || %(q)s || '%%'
               OR k.id IN (SELECT id FROM hit))
          AND (%(t)s::text[] IS NULL OR k.type_key = ANY(%(t)s))
          AND (%(f)s::text IS NULL OR k.family = %(f)s)
          AND (%(c)s::text IS NULL OR k.country = %(c)s)
          AND (%(docs)s OR k.type_key NOT IN ('document', 'event'))
          AND k.lines >= %(ml)s
        ORDER BY (lower(k.name) = lower(coalesce(%(q)s, ''))) DESC, k.lines DESC, k.name
        LIMIT %(lim)s""", {"q": q, "qn": ontology.norm(q or ""), "t": tl, "f": family, "c": country,
                           "docs": include_documents, "ml": min_lines, "lim": min(limit, 500)}).fetchall()
    names = _aliases(conn, [r["id"] for r in rows])
    for r in rows:
        r["aliases"] = sorted(a for a in names.get(r["id"], ()) if a != r["name"])[:8]
    return rows


def _aliases(conn, ids: list[int]) -> dict[int, set[str]]:
    """Other names of these (current) entities, including the names of entities merged into them."""
    if not ids:
        return {}
    out: dict[int, set[str]] = collections.defaultdict(set)
    for r in conn.execute("""WITH members AS (SELECT unnest(%(ids)s::bigint[]) AS id
                                              UNION SELECT from_id FROM active_merges WHERE into_id = ANY(%(ids)s))
                             SELECT canonical_entity(a.entity_id) AS c, a.alias FROM entity_aliases a
                             WHERE a.entity_id IN (SELECT id FROM members)""", {"ids": ids}):
        out[r["c"]].add(r["alias"])
    return out


# ------------------------------------------------------------------ subgraph exploration
@app.get("/kg/subgraph", tags=["knowledge graph"],
         summary="A bounded subgraph around one entity: 1-3 hops, filtered by type, relation, country, time and status")
def kg_subgraph(entity: int, hops: int = 1,
                types: str | None = Query(None, description="comma list of entity type keys to keep (the centre always stays)"),
                relations: str | None = Query(None, description="comma list of relation types (PUBLISHED_BY, AFFECTS, ...)"),
                countries: str | None = Query(None, description="comma list of ISO codes: keep entities in these countries"),
                since: str | None = None, until: str | None = None,
                status: str = Query("confirmed,verified", description="confirmed, verified, inferred"),
                min_confidence: float = 0.0, include_documents: bool = False, limit: int = 150,
                user=Depends(require("read")), conn=Depends(db)):
    """Documents are folded by default: a line through a document becomes the document's evidence, and two entities
    named together in at least two documents get an 'inferred' edge (only if status includes inferred).
    Frontier growth stops at `limit` nodes, highest-degree neighbours first."""
    centre = conn.execute("SELECT canonical_entity(%s) AS c", (entity,)).fetchone()["c"]
    if not conn.execute("SELECT 1 FROM entities WHERE id = %s", (centre,)).fetchone():
        raise HTTPException(404, "No such entity")
    rel = _rel(conn)
    want_rel = {r.strip().upper() for r in relations.split(",") if r.strip()} if relations else None
    want_status = {s.strip() for s in status.split(",") if s.strip()}
    want_types = {t.strip() for t in types.split(",") if t.strip()} if types else None
    want_cc = {c.strip().upper() for c in countries.split(",") if c.strip()} if countries else None
    t0 = datetime.fromisoformat(since).replace(tzinfo=timezone.utc) if since else None
    t1 = datetime.fromisoformat(until).replace(tzinfo=timezone.utc) if until else None

    edges = []
    for r in conn.execute(EDGE_SQL).fetchall():
        e = _annotate(_edge(r), rel)
        when = e["happened_at"] or e["published_at"] or e["learned_at"]
        if (t0 and when < t0) or (t1 and when > t1):
            continue
        if want_rel and e["relation_type"] not in want_rel:
            continue
        if e["status"] not in want_status or e["confidence"] < min_confidence:
            continue
        edges.append(e)
    ents = _ents(conn, {x for e in edges for x in (e["source"], e["target"])} | {centre})

    def keep(i: int) -> bool:
        if i == centre:
            return True
        x = ents.get(i)
        if not x:
            return False
        if x["type"] == "document" and not include_documents:
            return False
        if want_types and x["type"] not in want_types and not (x["type"] == "document" and include_documents):
            return False
        if want_cc and x["country"] not in want_cc:
            return False
        return True

    adj: dict[int, list[dict]] = collections.defaultdict(list)
    doc_members: dict[int, set[int]] = collections.defaultdict(set)
    for e in edges:
        adj[e["source"]].append(e)
        adj[e["target"]].append(e)
        s, t = ents.get(e["source"], {}), ents.get(e["target"], {})
        if s.get("type") == "document" and t.get("type") != "document":
            doc_members[e["source"]].add(e["target"])
        elif t.get("type") == "document" and s.get("type") != "document":
            doc_members[e["target"]].add(e["source"])
    # without documents on screen, an entity reaches another through a shared document (one hop, as evidence)
    via_docs: dict[int, dict[int, list[int]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    if not include_documents:
        for d, ms in doc_members.items():
            if len(ms) > 40:
                continue
            for a in ms:
                for b in ms:
                    if a != b:
                        via_docs[a][b].append(d)
    degree = {i: len(v) for i, v in adj.items()}

    nodes, frontier, chosen, hop = {centre}, {centre}, {}, {centre: 0}
    reached_via: dict[int, tuple[int, list[int]]] = {}       # node -> (from, documents) when a document linked them
    for step in range(1, max(1, min(hops, 3)) + 1):
        nxt = set()
        cand: dict[int, tuple[int, list[int]] | None] = {}
        for x in frontier:
            for e in adj.get(x, ()):
                y = e["target"] if e["source"] == x else e["source"]
                if keep(y) and keep(x):
                    chosen[e["id"]] = e
                    if y not in nodes:
                        cand[y] = None
            for y, docs in via_docs.get(x, {}).items():
                if keep(y) and y not in nodes and cand.get(y) is None and y not in cand:
                    cand[y] = (x, docs)
        for y in sorted(cand, key=lambda y: -degree.get(y, 0)):
            if len(nodes) >= min(limit, MAX_NODES):
                break
            nodes.add(y)
            nxt.add(y)
            hop[y] = step
            if cand[y]:
                reached_via[y] = cand[y]
        frontier = nxt
    out_edges = [e for e in chosen.values() if e["source"] in nodes and e["target"] in nodes]

    # co-mentions: inferred edges between shown entities (only if asked for)
    inferred = []
    if "inferred" in want_status and not include_documents:
        direct = {(min(e["source"], e["target"]), max(e["source"], e["target"])) for e in out_edges}
        seen = set()
        for a in nodes:
            for b, docs in via_docs.get(a, {}).items():
                k = (min(a, b), max(a, b))
                if b in nodes and k not in direct and k not in seen and len(set(docs)) >= 2:
                    seen.add(k)
                    conf = ontology.inferred_confidence(len(set(docs)))
                    if conf >= min_confidence:
                        inferred.append({"id": f"inf:{k[0]}:{k[1]}", "source": k[0], "target": k[1],
                                         "relation_type": "CO_MENTIONED", "status": "inferred", "confidence": conf,
                                         "documents": sorted(set(docs))[:10],
                                         "note": f"named together in {len(set(docs))} documents; no line states a link"})
    # evidence for folded documents: which documents link each entity reached through them
    doc_evidence = [{"from": f, "entity": b, "documents": sorted(set(docs))[:10]}
                    for b, (f, docs) in reached_via.items() if b in nodes]
    doc_ids = {d for x in doc_evidence for d in x["documents"]} | {d for x in inferred for d in x["documents"]}
    info = _ents(conn, nodes | doc_ids)
    lines = {r["e"]: r["n"] for r in conn.execute(
        """SELECT e, count(*) AS n FROM graph_lines g, unnest(ARRAY[g.subject_cid, g.object_cid]) e
           WHERE e = ANY(%s) GROUP BY e""", (list(nodes),))}
    node_list = []
    for i in nodes:
        x = info[i]
        node_list.append({**x, "lines": lines.get(i, 0), "hop": 0 if i == centre else None,
                          "type_label": ontology.TYPES.get(x["type"], (x["type"],))[0],
                          "family": ontology.TYPES.get(x["type"], ("", "actor"))[1]})
    for n in node_list:
        n["hop"] = hop.get(n["id"])
    alerts = _event_alerts(conn, [n["id"] for n in node_list if n["type"] == "event"])
    for n in node_list:
        n["alert"] = alerts.get(n["id"])
    return {"centre": centre, "hops": hops, "nodes": sorted(node_list, key=lambda n: (n["hop"] is None, n["hop"] or 0, -n["lines"])),
            "edges": out_edges, "inferred": inferred, "document_evidence": doc_evidence,
            "documents": [{"id": d, "name": info[d]["name"]} for d in sorted(doc_ids) if d in info],
            "truncated": len(nodes) >= min(limit, MAX_NODES),
            "filters": {"types": sorted(want_types or []), "relations": sorted(want_rel or []),
                        "countries": sorted(want_cc or []), "since": since, "until": until,
                        "status": sorted(want_status), "min_confidence": min_confidence}}


# ------------------------------------------------------------------ relations for other agents
@app.get("/kg/relations", tags=["knowledge graph"],
         summary="Verified relations as a flat list, with ontology type, status, names, types and source (for agents)")
def kg_relations(entity: int | None = None, relation_types: str | None = None, since: str | None = None,
                 status: str = "confirmed,verified", exclude_mentions: bool = True, limit: int = 500,
                 user=Depends(require("read")), conn=Depends(db)):
    """One row per line, read the ontology way round (ontology_subject RELATION ontology_object). `since` filters on
    learned_at, so an agent can ask for what is new since its last run."""
    rts = [r.strip().upper() for r in relation_types.split(",")] if relation_types else None
    st = [s.strip() for s in status.split(",") if s.strip()]
    rows = conn.execute("""
        SELECT k.id, k.relation_type, k.predicate, k.status, k.confidence,
               k.ontology_subject_id AS subject_id, s.name AS subject, sc.type_key AS subject_type,
               k.ontology_object_id AS object_id, o.name AS object, oc.type_key AS object_type,
               k.detail, k.quote, k.happened_at, k.published_at, k.learned_at, k.source_id, k.change_id,
               src.publisher, src.title AS source_title, src.url AS source_url
        FROM kg_relations k
        JOIN entities s ON s.id = k.ontology_subject_id JOIN entities o ON o.id = k.ontology_object_id
        LEFT JOIN current_entity_classes sc ON sc.entity_id = s.id
        LEFT JOIN current_entity_classes oc ON oc.entity_id = o.id
        LEFT JOIN approved_sources src ON src.id = k.source_id
        WHERE (%(e)s::bigint IS NULL OR %(e)s IN (k.subject_id, k.object_id))
          AND (%(r)s::text[] IS NULL OR k.relation_type = ANY(%(r)s))
          AND (%(since)s::timestamptz IS NULL OR k.learned_at > %(since)s)
          AND k.status = ANY(%(st)s)
          AND (NOT %(xm)s OR k.relation_type <> 'MENTIONS')
        ORDER BY k.learned_at DESC, k.id DESC LIMIT %(lim)s""",
        {"e": entity, "r": rts, "since": since, "st": st, "xm": exclude_mentions, "lim": min(limit, 5000)}).fetchall()
    return rows


# ------------------------------------------------------------------ quality
@app.get("/kg/quality", tags=["knowledge graph"],
         summary="Graph quality: the latest run of every check, the run before (before / after) and the history")
def kg_quality(run: int | None = None, user=Depends(require("read")), conn=Depends(db)):
    hist = conn.execute("SELECT id, at, label, metrics, totals FROM graph_quality_runs ORDER BY id").fetchall()
    if not hist:
        return {"latest": None, "previous": None, "history": [],
                "note": "No quality run yet: python -m agent graph check"}
    pick = next((h for h in hist if h["id"] == run), hist[-1]) if run else hist[-1]
    latest = conn.execute("SELECT * FROM graph_quality_runs WHERE id = %s", (pick["id"],)).fetchone()
    prev = next((h for h in reversed(hist) if h["id"] < pick["id"]), None)
    # the baseline: the last run labelled 'baseline...' before this one (a run can be re-baselined by its label),
    # else the first run
    marked = [h for h in hist if h["id"] < pick["id"] and (h["label"] or "").lower().startswith("baseline")]
    base = marked[-1] if marked else hist[0]
    for c in latest["checks"]:
        c["previous"] = prev["metrics"].get(c["key"]) if prev else None
        c["baseline"] = base["metrics"].get(c["key"]) if base["id"] != pick["id"] else None
    return {"latest": latest, "previous": prev, "baseline": base, "history": hist}


# ------------------------------------------------------------------ wiki pages
def _path_to(conn, start: int, goals: set[int], max_hops: int = 4) -> list[int] | None:
    """Shortest chain of verified lines from start to any goal (documents allowed as steps)."""
    if start in goals:
        return [start]
    adj = collections.defaultdict(set)
    for r in conn.execute("SELECT subject_cid AS s, object_cid AS o FROM graph_lines WHERE subject_cid <> object_cid"):
        adj[r["s"]].add(r["o"])
        adj[r["o"]].add(r["s"])
    prev, frontier = {start: None}, [start]
    for _ in range(max_hops):
        nxt = []
        for x in frontier:
            for y in adj[x]:
                if y not in prev:
                    prev[y] = x
                    if y in goals:
                        path = [y]
                        while prev[path[-1]] is not None:
                            path.append(prev[path[-1]])
                        return list(reversed(path))
                    nxt.append(y)
        frontier = nxt
    return None


def _series_stats(conn, keys: list[str]) -> list[dict]:
    if not keys:
        return []
    return conn.execute("""
        WITH s AS (SELECT series, day, mean, min, max, unit,
                          row_number() OVER (PARTITION BY series ORDER BY day DESC) AS rn
                   FROM market_daily_stats WHERE series = ANY(%s) AND mean IS NOT NULL)
        SELECT m.key, m.name, m.unit, m.provider,
               max(s.day) AS last_day, max(s.mean) FILTER (WHERE s.rn = 1) AS last_mean,
               avg(s.mean) FILTER (WHERE s.rn <= 30) AS mean_30,
               min(s.min) FILTER (WHERE s.rn <= 30) AS min_30, max(s.max) FILTER (WHERE s.rn <= 30) AS max_30,
               max(s.mean) FILTER (WHERE s.rn = 30) AS mean_30_days_ago, count(*) FILTER (WHERE s.rn <= 30) AS days
        FROM market_series m JOIN s ON s.series = m.key
        GROUP BY m.key, m.name, m.unit, m.provider ORDER BY m.key LIMIT 12""", (keys,)).fetchall()


def _metrics(conn, e: dict) -> dict:
    """Type-specific numbers, each from a stored, sourced row. Missing = unavailable, never estimated."""
    t, name, eid = e["type"], e["name"], e["id"]
    names = [name] + e["aliases"]
    out: dict = {}
    if ontology.TYPES[t][1] == "actor":
        fin = conn.execute("""SELECT f.metric, f.value, f.unit, f.value_text, f.period, f.quote, f.source_id,
                                     s.title, s.url, s.publisher
                              FROM approved_fin_facts f JOIN approved_sources s ON s.id = f.source_id
                              WHERE canonical_entity(f.company_id) = %s
                              ORDER BY f.period DESC NULLS LAST LIMIT 20""", (eid,)).fetchall()
        out["financials"] = fin or UNAVAILABLE("no verified financial figure in the collected reports")
        pos = conn.execute("""SELECT topic_name, stance, count(*) AS n, max(published_at) AS latest
                              FROM approved_company_positions WHERE company_id = %s GROUP BY 1, 2 ORDER BY 3 DESC""",
                           (eid,)).fetchall()
        out["positions"] = pos or UNAVAILABLE("no verified position statement")
        if t in ("tso", "company", "dso"):
            outs = conn.execute("""SELECT count(*) AS messages, count(*) FILTER (WHERE ends_at > now()) AS active,
                                          sum(unavailable_mw) FILTER (WHERE ends_at > now()) AS active_mw_unavailable,
                                          max(published_at) AS latest
                                   FROM approved_outage_events WHERE publisher ILIKE ANY(%s) OR company_name ILIKE ANY(%s)""",
                                (names, names)).fetchone()
            out["outages"] = outs if outs and outs["messages"] else UNAVAILABLE("no outage message names this operator")
    if t in ("market", "market_product"):
        keys = [r["key"] for r in conn.execute(
            "SELECT key FROM market_series WHERE %s = ANY(products) OR lower(key) LIKE %s",
            (name, f"%{ontology.norm(name).replace(' ', '_')}%"))]
        out["market_data"] = _series_stats(conn, keys) or UNAVAILABLE("no market series is linked to this product")
    if t == "country" and e["country"]:
        cc = e["country"].lower()
        keys = [r["key"] for r in conn.execute("SELECT key FROM market_series WHERE key LIKE %s ORDER BY key LIMIT 12",
                                               (f"gi\\_{cc}\\_%",))]
        out["market_data"] = _series_stats(conn, keys) or UNAVAILABLE("no market series for this country")
    if t == "commodity":
        words = [w for w in ontology.norm(name).split() if len(w) > 2]
        keys = [r["key"] for r in conn.execute(
            "SELECT key FROM market_series WHERE " + " AND ".join(["(lower(name) LIKE %s OR lower(key) LIKE %s)"] * len(words)),
            [x for w in words for x in (f"%{w}%", f"%{w}%")])] if words else []
        out["price_trend"] = _series_stats(conn, keys) or UNAVAILABLE("no price series for this commodity")
    if t == "technology":
        n = ontology.norm(name)
        tk = next((v for k, v in TECH_TOPIC.items() if k in n), None)
        if tk:
            out["technology_signals"] = conn.execute(
                """SELECT t.kind, t.stage, t.project, t.title, t.value, t.unit, t.event_date, t.quote, t.source_id,
                          s.publisher, s.url FROM approved_tech_signals t JOIN approved_sources s ON s.id = t.source_id
                   WHERE t.tech_key = %s
                   ORDER BY t.event_date DESC NULLS LAST LIMIT 10""", (tk,)).fetchall() \
                or UNAVAILABLE("no verified technology signal")
        else:
            out["technology_signals"] = UNAVAILABLE("this technology has no topic in the technology agent's list")
    if t in ("regulation", "regulatory_document"):
        refs = list(ontology.references(name))
        cons = conn.execute("""SELECT publisher, code, title, url, status, opened_at, deadline, published_at
                               FROM approved_consultations
                               WHERE title ILIKE ANY(%s) OR (%s::text[] <> '{}' AND code ILIKE ANY(%s))
                               ORDER BY coalesce(deadline, published_at) DESC NULLS LAST LIMIT 10""",
                            ([f"%{n}%" for n in names], refs, [f"%{r}%" for r in refs])).fetchall()
        out["legal_status"] = cons or UNAVAILABLE("no consultation or legal status record names this rule")
    return out


def _word_rx(names: list[str]) -> str | None:
    """A Postgres regex matching any of the names as whole words ('TED' must not match 'listed')."""
    alts = sorted({re.sub(r"([^\w\s])", lambda m: "\\" + m.group(1), n.strip()) for n in names if len(n.strip()) >= 3},
                  key=len, reverse=True)
    return r"\m(" + "|".join(alts) + r")\M" if alts else None


def _signals(conn, e: dict) -> tuple[list | dict, list | dict]:
    """Risks (geopolitics agent) and opportunities (technology agent): verified signals that NAME this entity,
    or for a country, signals tagged with its code. Classified by those agents, quoted from the source."""
    rx = _word_rx([e["name"]] + e["aliases"])
    cc = e["country"] if e["type"] == "country" else None
    if not rx and not cc:
        return UNAVAILABLE("name too short to search"), UNAVAILABLE("name too short to search")
    risks = conn.execute("""SELECT g.theme_key, g.kind, g.title, g.value, g.unit, g.event_date, g.quote, g.source_id,
                                   s.publisher, s.url
                            FROM approved_geo_signals g JOIN approved_sources s ON s.id = g.source_id
                            WHERE (g.quote ~* %s OR g.title ~* %s OR %s = ANY(g.regions))
                            ORDER BY g.event_date DESC NULLS LAST LIMIT 10""", (rx, rx, cc)).fetchall()
    opps = conn.execute("""SELECT t.tech_key, t.kind, t.stage, t.project, t.title, t.value, t.unit, t.event_date, t.quote,
                                  t.source_id, s.publisher, s.url
                           FROM approved_tech_signals t JOIN approved_sources s ON s.id = t.source_id
                           WHERE t.kind IN ('capacity', 'milestone', 'innovation', 'policy')
                             AND (t.quote ~* %s OR t.project ~* %s OR %s = ANY(t.regions))
                           ORDER BY t.event_date DESC NULLS LAST LIMIT 10""", (rx, rx, cc)).fetchall()
    return (risks or UNAVAILABLE("no verified geopolitical or supply signal names it"),
            opps or UNAVAILABLE("no verified technology or market signal names it"))


@app.get("/kg/entity/{eid}", tags=["knowledge graph"],
         summary="The entity's wiki page, built from verified data: sections depend on its type")
def kg_entity_page(eid: int, user=Depends(require("read")), conn=Depends(db)):
    asked = eid
    eid = conn.execute("SELECT canonical_entity(%s) AS c", (eid,)).fetchone()["c"]
    base = conn.execute("""SELECT e.id, e.kind, e.name, e.description, e.created_at, e.created_by, e.country AS stored_country,
                                  c.type_key, c.canonical_key, c.country, c.confidence, c.method, c.reason, c.actor, c.at AS typed_at
                           FROM entities e LEFT JOIN current_entity_classes c ON c.entity_id = e.id WHERE e.id = %s""",
                        (eid,)).fetchone()
    if not base:
        raise HTTPException(404, "No such entity")
    flag = conn.execute("SELECT flag, actor, reason, at FROM flagged_entities WHERE entity_id = %s", (eid,)).fetchone()
    t = base["type_key"] or ontology.classify(base["name"], base["kind"]).type
    aliases = conn.execute("""SELECT DISTINCT a.alias, a.lang, a.origin FROM entity_aliases a
                              WHERE canonical_entity(a.entity_id) = %s AND a.alias <> %s ORDER BY a.alias""",
                           (eid, base["name"])).fetchall()
    e = {"id": eid, "name": base["name"], "type": t, "aliases": [a["alias"] for a in aliases],
         "country": base["country"] or base["stored_country"]}

    rel = _rel(conn)
    lines = [_annotate(_edge(r), rel) for r in conn.execute(
        EDGE_SQL + " WHERE %(eid)s IN (r.subject_cid, r.object_cid) ORDER BY coalesce(r.happened_at, r.published_at, r.learned_at) DESC",
        {"eid": eid}).fetchall()]
    other_ids = {x for l in lines for x in (l["source"], l["target"])} - {eid}
    others = _ents(conn, other_ids)
    for l in lines:
        o = others.get(l["target"] if l["source"] == eid else l["source"], {})
        l["other"] = {"id": o.get("id"), "name": o.get("name"), "type": o.get("type")}

    # connected entities: one row per other entity (documents are evidence, listed below)
    conn_map: dict[int, dict] = {}
    for l in lines:
        o = l["other"]
        if not o["id"] or o["type"] == "document":
            continue
        c = conn_map.setdefault(o["id"], {**o, "relation_types": [], "facts": 0, "latest": None,
                                          "status": "confirmed"})
        if l["relation_type"] not in c["relation_types"]:
            c["relation_types"].append(l["relation_type"])
        c["facts"] += 1
        when = l["happened_at"] or l["published_at"]
        if when and (c["latest"] is None or when > c["latest"]):
            c["latest"] = when
        if l["status"] == "verified":
            c["status"] = "verified"
    connected = sorted(conn_map.values(), key=lambda c: (-c["facts"], c["name"]))

    # evidence: every source once, with its quotes
    refs: dict = {}
    for l in lines:
        cit = l["citation"]
        k = cit.get("url") or cit["label"]
        r = refs.setdefault(k, {"publisher": cit["publisher"], "title": cit["title"], "url": cit["url"],
                                "published_at": l["published_at"], "facts": 0, "quotes": [], "statuses": set()})
        r["facts"] += 1
        r["statuses"].add(l["status"])
        if l["quote"] and l["quote"] not in r["quotes"] and len(r["quotes"]) < 3 and l["predicate"] != "publishes":
            r["quotes"].append(l["quote"])
    evidence = sorted(({**r, "statuses": sorted(r["statuses"])} for r in refs.values()),
                      key=lambda r: (-r["facts"], str(r["published_at"])))

    dated = [l for l in lines if l["happened_at"] or l["published_at"]]
    now = datetime.now(timezone.utc)
    recent = [l for l in dated if (l["happened_at"] or l["published_at"]) >= now - timedelta(days=90)][:12]
    timeline = sorted(dated, key=lambda l: l["happened_at"] or l["published_at"])

    fam = ontology.TYPES[t][1]
    projects = [c for c in connected if c["type"] == "infrastructure_project"
                or set(c["relation_types"]) & {"INVESTS_IN", "OWNS", "SUPPORTED_BY"}]
    tenders = []
    if fam == "actor":
        rx = _word_rx([e["name"]] + e["aliases"])
        tenders = conn.execute("""SELECT notice_id, notice_type, buyer, title, value_eur, deadline, award_date, winner,
                                         url, published_at
                                  FROM approved_procurement_notices WHERE buyer ~* %s OR winner ~* %s
                                  ORDER BY published_at DESC NULLS LAST LIMIT 10""", (rx, rx)).fetchall() if rx else []
    risks, opps = _signals(conn, e)

    # strategic relevance to Elia: only what the verified graph shows
    elia = _elia_ids(conn)
    path = _path_to(conn, eid, elia)
    direct = sum(1 for l in lines if l["other"]["id"] in elia)
    if eid in elia:
        relevance = {"level": "self", "statement": f"{e['name']} is Elia Group.", "path": [], "direct_facts": 0}
    elif path:
        names = _ents(conn, path)
        hops = len(path) - 1
        level = "direct" if hops == 1 else "close" if hops == 2 else "indirect"
        relevance = {"level": level, "direct_facts": direct,
                     "path": [{"id": i, "name": names[i]["name"], "type": names[i]["type"]} for i in path],
                     "statement": (f"{direct} verified fact{'s' * (direct != 1)} link {e['name']} directly to Elia Group."
                                   if hops == 1 else
                                   f"{e['name']} is {hops} steps from Elia Group in the verified graph, via "
                                   f"{', '.join(names[i]['name'] for i in path[1:-1])}.")}
    else:
        relevance = {"level": "none", "path": [], "direct_facts": 0,
                     "statement": "No chain of verified facts (up to 4 steps) links this entity to Elia Group yet."}
    topics = conn.execute("""SELECT t.key, t.name, count(DISTINCT dt.source_id) AS documents
                             FROM graph_lines g JOIN approved_document_topics dt ON dt.source_id = g.source_id
                             JOIN topics t ON t.key = dt.topic_key
                             WHERE %s IN (g.subject_cid, g.object_cid) AND t.key <> 'other'
                             GROUP BY t.key, t.name ORDER BY 3 DESC LIMIT 8""", (eid,)).fetchall()
    relevance["topics"] = topics
    history = conn.execute("""SELECT version, at, summary, cardinality(new_fact_ids) AS new_facts, type_key
                              FROM entity_wiki_versions WHERE entity_id = %s ORDER BY version DESC LIMIT 20""",
                           (eid,)).fetchall()
    rt_counts = collections.Counter(l["relation_type"] for l in lines)
    status_counts = collections.Counter(l["status"] for l in lines)
    if not lines:
        lead = f"{e['name']} is classified as {ontology.TYPES[t][0].lower()}. No verified fact names it yet."
    else:
        lead = (f"{e['name']} is classified as {ontology.TYPES[t][0].lower()}"
                + (f" ({e['country']})" if e["country"] and t not in ("country",) else "")
                + f". The graph holds {len(lines)} verified fact{'s' * (len(lines) != 1)} about it from "
                  f"{len(evidence)} source{'s' * (len(evidence) != 1)}, linking it to {len(connected)} other "
                  f"entit{'ies' if len(connected) != 1 else 'y'}.")
    return {
        "id": eid, "merged_from": asked if asked != eid else None, "name": e["name"], "lead": lead,
        "flagged": flag,
        "classification": {"type": t, "type_label": ontology.TYPES[t][0], "family": fam,
                           "canonical_key": base["canonical_key"], "country": e["country"], "stored_kind": base["kind"],
                           "confidence": base["confidence"], "method": base["method"], "reason": base["reason"],
                           "by": base["actor"], "at": base["typed_at"]},
        "aliases": aliases,
        "description": {"text": base["description"], "note": "seed description" if base["created_by"] == "seed"
                        else "extractor note, not verified"} if base["description"] else UNAVAILABLE("no description"),
        "counts": {"facts": len(lines), "sources": len(evidence), "connected": len(connected),
                   "by_relation_type": dict(rt_counts), "by_status": dict(status_counts)},
        "metrics": _metrics(conn, e),
        "recent_events": recent or UNAVAILABLE("no dated verified fact in the last 90 days"),
        "timeline": timeline,
        "connected": connected,
        "projects": {"linked": projects or UNAVAILABLE("no linked project or investment in the verified graph"),
                     "tenders": tenders or UNAVAILABLE("no TED notice names it as buyer or winner")} if fam == "actor"
        else {"linked": projects or UNAVAILABLE("no linked project in the verified graph")},
        "risks": risks, "opportunities": opps,
        "evidence": evidence,
        "relevance_to_elia": relevance,
        "history": history or UNAVAILABLE("no page version yet (python -m agent graph wiki)"),
        "generated_at": now,
    }
