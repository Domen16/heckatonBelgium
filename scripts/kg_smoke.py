"""Regression test for the knowledge graph API (/kg/*, the review queue advice). Read-only, $0. Standard library only.

  python scripts/kg_smoke.py            (API running: docker compose up -d api; data from `python -m agent graph
                                         classify` and `graph check` already in the database)

Checks the contract other screens and agents rely on: the ontology is complete, places are typed and found in other
languages, junk is gone, every edge carries evidence and a status, filters filter, hops grow the graph without
passing the limit, wiki pages have every section (an unknown value is {"available": false}), the 15 publisher kind
fixes are advised 'accept' and nothing is decided by the API on its own.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://localhost:8000"
results: list[bool] = []


def call(path: str, token: str | None = None, method: str = "GET", body: dict | None = None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {str(got)[:300]}"))


def q(d: dict) -> str:
    return urllib.parse.urlencode(d)


def main() -> int:
    s, d = call("/login", method="POST", body={"username": "chloe"})       # a viewer: read only
    tok = d["token"]

    # ontology
    s, t = call("/kg/types", tok)
    check("types: 200", s == 200, s)
    rels = {r["key"] for r in t["relation_types"]}
    want = {"SUPPLIES", "PRODUCES", "DEPENDS_ON", "LOCATED_IN", "OPERATES_IN", "CONNECTED_TO", "INVESTS_IN", "REGULATED_BY",
            "AFFECTS", "OWNS", "PARTICIPATES_IN", "USES_TECHNOLOGY", "PUBLISHED_BY", "SUPPORTED_BY"}
    check("types: the 14 relation types exist", want <= rels, want - rels)
    tkeys = {x["key"] for x in t["types"]}
    check("types: actors, places, commodities, technologies, projects, rules, signals",
          {"company", "tso", "regulator", "country", "region", "commodity", "technology", "infrastructure_project",
           "regulation", "market", "document", "topic", "event", "risk", "opportunity"} <= tkeys)
    counts = {x["key"]: x["count"] for x in t["types"]}
    check("types: countries are kept (not removed)", counts.get("country", 0) >= 5, counts.get("country"))

    # search, multilingual
    s, r = call("/kg/entities?" + q({"q": "Belgique"}), tok)
    check("search 'Belgique' finds country:BE", r and r[0]["canonical_key"] == "country:BE", r[:1])
    s, r = call("/kg/entities?" + q({"q": "Vlaanderen"}), tok)
    check("search 'Vlaanderen' finds Flanders", any(x["canonical_key"] == "region:BE-VLG" for x in r), r[:2])
    s, r = call("/kg/entities?" + q({"q": "@"}), tok)
    check("no e-mail address is an entity", not any("@" in x["name"] for x in r), [x["name"] for x in r])
    s, r = call("/kg/entities?" + q({"q": "cookie"}), tok)
    check("no cookie page is an entity", not any(x["name"].lower().startswith("cookie") for x in r), r)
    s, r = call("/kg/entities?" + q({"types": "country", "limit": 100}), tok)
    check("type filter: only countries", r and all(x["type"] == "country" for x in r), {x["type"] for x in r})
    s, r = call("/kg/entities?" + q({"q": "Elia", "limit": 5}), tok)
    elia = next(x for x in r if x["name"] == "Elia")
    check("Elia is a tso with id org:elia", elia["type"] == "tso" and elia["canonical_key"] == "org:elia", elia)

    # subgraph: hops, limits, evidence, filters
    sizes = []
    for h in (1, 2, 3):
        s, g = call("/kg/subgraph?" + q({"entity": elia["id"], "hops": h, "limit": 120}), tok)
        sizes.append(len(g["nodes"]))
        check(f"subgraph {h} hop(s): at most the limit", len(g["nodes"]) <= 120, len(g["nodes"]))
        check(f"subgraph {h} hop(s): every edge has a quote and a source",
              all(e["quote"] and (e["citation"]["url"] or e["change_id"]) for e in g["edges"]),
              [e["id"] for e in g["edges"] if not e["quote"]])
        check(f"subgraph {h} hop(s): only confirmed / verified by default",
              all(e["status"] in ("confirmed", "verified") for e in g["edges"]) and not g["inferred"])
        check(f"subgraph {h} hop(s): documents folded", all(n["type"] != "document" for n in g["nodes"]))
        check(f"subgraph {h} hop(s): every node within {h} hop(s)",
              all(n["hop"] is not None and n["hop"] <= h for n in g["nodes"]), [(n["name"], n["hop"]) for n in g["nodes"]][:5])
    check("subgraph grows with hops", sizes[0] <= sizes[1] <= sizes[2], sizes)
    s, g = call("/kg/subgraph?" + q({"entity": elia["id"], "hops": 2, "status": "confirmed,verified,inferred"}), tok)
    check("inferred edges only when asked, and below 'unverified'",
          all(x["status"] == "inferred" and x["confidence"] < 0.5 and len(x["documents"]) >= 2 for x in g["inferred"]))
    s, g = call("/kg/subgraph?" + q({"entity": elia["id"], "hops": 2, "types": "regulator,eu_institution"}), tok)
    check("type filter: only regulators (and the centre)",
          all(n["type"] in ("regulator", "eu_institution") or n["id"] == elia["id"] for n in g["nodes"]),
          {n["type"] for n in g["nodes"]})
    s, g = call("/kg/subgraph?" + q({"entity": elia["id"], "hops": 2, "relations": "REGULATED_BY", "include_documents": "true"}), tok)
    check("relation filter: only REGULATED_BY", all(e["relation_type"] == "REGULATED_BY" for e in g["edges"]),
          {e["relation_type"] for e in g["edges"]})
    s, g = call("/kg/subgraph?" + q({"entity": elia["id"], "hops": 2, "since": "2026-11-01", "include_documents": "true"}), tok)
    check("time filter: nothing older than since",
          all((e["happened_at"] or e["published_at"] or e["learned_at"]) >= "2026-11-01" for e in g["edges"]))
    s, g = call("/kg/subgraph?" + q({"entity": elia["id"], "hops": 2, "countries": "BE"}), tok)
    check("country filter: only BE entities (and the centre)",
          all(n["country"] == "BE" or n["id"] == elia["id"] for n in g["nodes"]), {n["country"] for n in g["nodes"]})

    # relations for other agents
    s, r = call("/kg/relations?limit=300", tok)
    check("relations: statuses confirmed / verified only", r and all(x["status"] in ("confirmed", "verified") for x in r))
    check("relations: no MENTIONS by default", all(x["relation_type"] != "MENTIONS" for x in r))
    check("relations: every one has a source or an alert", all(x["source_id"] or x["change_id"] for x in r))
    check("relations: PUBLISHED_BY reads document -> publisher",
          all(x["object_type"] not in ("document",) for x in r if x["relation_type"] == "PUBLISHED_BY"))

    # wiki pages
    sections = {"lead", "classification", "aliases", "description", "metrics", "recent_events", "timeline", "connected",
                "projects", "risks", "opportunities", "evidence", "relevance_to_elia", "history"}
    s, p = call(f"/kg/entity/{elia['id']}", tok)
    check("wiki Elia: every section", sections <= set(p), sections - set(p))
    check("wiki Elia: relevance 'self'", p["relevance_to_elia"]["level"] == "self", p["relevance_to_elia"])
    check("wiki Elia: evidence has publishers", p["evidence"] and all(x["publisher"] for x in p["evidence"]))
    s, r = call("/kg/entities?" + q({"q": "CREG", "limit": 1}), tok)
    s, p = call(f"/kg/entity/{r[0]['id']}", tok)
    rel = p["relevance_to_elia"]
    check("wiki CREG: relevance from a real path", rel["level"] in ("direct", "close", "indirect") and rel["path"], rel)
    check("wiki CREG: path ends at Elia Group", rel["path"][-1]["name"] in ("Elia", "50Hertz"), rel["path"])
    unav = [k for k, v in p["metrics"].items() if isinstance(v, dict) and v.get("available") is False]
    check("wiki: missing values say why", all(p["metrics"][k]["reason"] for k in unav))
    s, r = call("/kg/entities?" + q({"q": "Belgique"}), tok)
    s, p = call(f"/kg/entity/{r[0]['id']}", tok)
    check("wiki Belgium: classified country BE", p["classification"]["type"] == "country"
          and p["classification"]["country"] == "BE")
    check("wiki Belgium: names in other languages", {"Belgique", "België"} <= {a["alias"] for a in p["aliases"]})
    check("wiki Belgium: market data section", "market_data" in p["metrics"])

    # review queue: advice, never a decision
    s, r = call("/graph/resolver/queue", tok)
    check("queue: every pair has advice", all(x["advice"] in ("accept", "reject", "unsure") for x in r))
    kind = [x for x in r if x["method"] == "kind" and x["merge_this"]["kind"] == "regulator"]
    check("queue: publisher kind fixes advised accept", kind and all(x["advice"] == "accept" for x in kind),
          [(x["merge_this"]["name"], x["advice"]) for x in kind if x["advice"] != "accept"])
    check("queue: a viewer may not decide",
          call(f"/graph/resolver/queue/{r[0]['id']}/accept", tok, "POST", {"reason": "test"})[0] == 403)

    # quality
    s, qd = call("/kg/quality", tok)
    keys = {c["key"] for c in qd["latest"]["checks"]}
    check("quality: every check", {"duplicate_entities", "invalid_classifications", "unsupported_relationships",
                                   "missing_sources", "isolated_entities", "stale_information", "conflicting_facts",
                                   "unverified_relationships", "encoding_errors", "pending_review"} <= keys, keys)
    check("quality: a baseline to compare with", qd["baseline"] and len(qd["history"]) >= 2)
    m = qd["latest"]["metrics"]
    check("quality: no fact without a source", m.get("missing_sources") == 0, m.get("missing_sources"))
    check("quality: no encoding error", m.get("encoding_errors") == 0, m.get("encoding_errors"))

    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
