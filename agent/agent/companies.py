"""Company tracking: a profile per company or public body, built from the verified graph. Companies only.

  python -m agent companies classify            type the organisation bubbles (code first, small model for the rest)
  python -m agent companies list
  python -m agent companies show "Fluxys Belgium"
  python -m collector watch create --as rita --name "E-Control watch" --company "E-Control"   ("watch this company")

Rules
  - Never people. A person or a role at a company ("managing director of a BSP") is flagged person_or_role
    and leaves the graph; the event stays, about the company. Person names are never stored as bubbles.
  - Code decides what is certain: TSOs are companies, regulators are public bodies, roles are flagged,
    countries are places. The small model only SUGGESTS a type for the rest, with a reason; every type is a
    row in org_types (who/what decided, when), and a person can overrule it later (method 'review').
  - A profile shows only verified graph lines (quote, link, dates), the documents that mention the company,
    and the alerts about it. Nothing is guessed.
"""
from __future__ import annotations

import json
import os
import re
import uuid

AGENT = "company-agent"
ROLE = re.compile(r"\b(director|ceo|cfo|cto|chair(?:man|woman|person)?|president|minister|commissioner|"
                  r"spokes(?:person|man|woman)|manager|head of|officer|secretary|mr|mrs|ms|dr|employee|trader)\b", re.I)
PLACES = {"belgium", "france", "netherlands", "germany", "finland", "latvia", "flanders", "wallonia", "brussels",
          "luxembourg", "austria", "slovakia", "europe", "eu"}
TYPES = ("company", "public_body", "group", "place", "asset", "publication", "other")

PROMPT = """You sort names found in energy-market documents. For each numbered name, give its type:
- "company": a named business (a utility, TSO, trader, producer, operator, e.g. "Fluxys Belgium", "APG")
- "public_body": a named regulator, ministry, agency or association of them (e.g. "ACER", "North Seas energy regulators")
- "group": a category of actors, not one organisation (e.g. "households", "generators", "TSOs", "consumers")
- "place": a country, region or city
- "asset": a plant, unit, site, network or facility (e.g. "Doel 3", "a storage facility", "gas networks")
- "publication": a report, repository, webinar or document series
- "other": anything else (concepts like "renewables", "electricity demand")
Only "company" and "public_body" are for ONE named organisation.
Answer JSON only: {"types":[{"n":1,"type":"...","reason":"max 12 words"}]}"""


def _code_type(name: str, kind: str) -> tuple[str, str] | None:
    if kind == "tso":
        return "company", "transmission system operator (seeded kind tso)"
    if kind == "regulator":
        return "public_body", "regulator (seeded kind regulator)"
    if ROLE.search(name):
        return "person_or_role", "a person or a role at a company, not a company"
    if name.strip().lower() in PLACES:
        return "place", "a country or region"
    return None


def classify(conn, use_llm: bool = True) -> int:
    from . import llm
    from .__main__ import log, spent_today
    rows = conn.execute("""
        SELECT e.id, e.name, e.kind FROM entities e
        WHERE e.kind IN ('organisation', 'tso', 'regulator') AND canonical_entity(e.id) = e.id
          AND NOT EXISTS (SELECT 1 FROM flagged_entities f WHERE f.entity_id = e.id)
          AND NOT EXISTS (SELECT 1 FROM current_org_types t WHERE t.entity_id = e.id)""").fetchall()
    todo, done = [], {}
    for eid, name, kind in rows:
        hit = _code_type(name, kind)
        if hit:
            done[eid] = (name, *hit, "code", None)
        else:
            todo.append((eid, name))
    if todo and use_llm and spent_today(conn) < llm.DAILY_BUDGET:
        import litellm
        lines = "\n".join(f"{n}. {name}" for n, (_, name) in enumerate(todo, 1))
        resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=3000, reasoning_effort="minimal",
                                  response_format={"type": "json_object"},
                                  messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content": lines}])
        u = resp.usage
        log(conn, uuid.uuid4(), 1, f"company types for {len(todo)} names",
            llm.Usage(int(u.prompt_tokens or 0), int(u.completion_tokens or 0)))
        try:
            answers = {int(a["n"]): a for a in json.loads(resp.choices[0].message.content or "{}").get("types", [])}
        except (ValueError, KeyError, TypeError):
            answers = {}
        for n, (eid, name) in enumerate(todo, 1):
            a = answers.get(n) or {}
            if a.get("type") in TYPES:
                done[eid] = (name, a["type"], str(a.get("reason", ""))[:200] or "model suggestion", "llm", llm.MODEL)
    with conn.transaction():
        for eid, (name, typ, reason, method, model) in done.items():
            conn.execute("""INSERT INTO org_types (entity_id, org_type, method, model, actor, reason)
                            VALUES (%s,%s,%s,%s,%s,%s)""", (eid, typ, method, model, AGENT, reason))
            if typ == "person_or_role":       # never people: the bubble leaves the graph (the event stays)
                conn.execute("""INSERT INTO entity_flags (entity_id, flag, actor, reason) VALUES (%s,'person_or_role',%s,%s)""",
                             (eid, AGENT, f"'{name}' is a person or a role, not a company; companies only"))
    by: dict = {}
    for name, typ, reason, method, _ in done.values():
        by.setdefault(typ, []).append(f"{name} ({method})")
    for typ in ("company", "public_body", "person_or_role", "group", "place", "asset", "publication", "other"):
        if by.get(typ):
            print(f"{typ:15} {len(by[typ]):3}  {', '.join(sorted(by[typ]))[:300]}")
    print(f"typed {len(done)} bubble(s); {len(todo) - sum(1 for v in done.values() if v[3] == 'llm')} left untyped")
    return 0


def find(conn, name_or_id: str) -> int | None:
    from common.names import norm
    if str(name_or_id).isdigit():
        row = conn.execute("SELECT canonical_entity(%s)", (int(name_or_id),)).fetchone()
    else:
        row = conn.execute("""SELECT canonical_entity(entity_id) FROM entity_aliases WHERE alias_norm = %s
                              UNION ALL SELECT id FROM entities WHERE lower(name) = lower(%s) LIMIT 1""",
                           (norm(name_or_id), name_or_id)).fetchone()
    return row[0] if row else None


def profile(conn, cid: int) -> dict | None:
    c = conn.execute("""SELECT id, name, kind, country, description, org_type, typed_by, facts FROM companies
                        WHERE id = %s""", (cid,)).fetchone()
    if not c:
        return None
    keys = ("id", "name", "kind", "country", "description", "org_type", "typed_by", "facts")
    out = dict(zip(keys, c))
    out["other_names"] = [a for (a,) in conn.execute(
        "SELECT DISTINCT alias FROM entity_aliases WHERE canonical_entity(entity_id) = %s AND alias <> %s ORDER BY 1",
        (cid, out["name"]))]
    out["lines"] = [dict(zip(("id", "subject", "predicate", "object", "detail", "quote", "publisher", "title", "url",
                             "published", "learned", "verdict", "chunk_id", "about_document"), r)) for r in conn.execute("""
        SELECT g.id, s.name, g.predicate, o.name, g.detail, g.quote, src.publisher, src.title, src.url,
               coalesce(g.published_at, src.published_at)::date, g.learned_at::date, g.verdict, g.chunk_id,
               (s.kind = 'document' OR o.kind = 'document')
        FROM graph_lines g JOIN entities s ON s.id = g.subject_cid JOIN entities o ON o.id = g.object_cid
        LEFT JOIN approved_sources src ON src.id = g.source_id
        WHERE %s IN (g.subject_cid, g.object_cid)
        ORDER BY (g.predicate IN ('mentions', 'about_product')), coalesce(g.published_at, src.published_at) DESC NULLS LAST
        LIMIT 60""", (cid,))]
    rel_ids = [l["id"] for l in out["lines"]]
    srcs = list({r[0] for r in conn.execute("SELECT source_id FROM graph_lines WHERE %s IN (subject_cid, object_cid) "
                                             "AND source_id IS NOT NULL", (cid,))})
    out["alerts"] = [dict(zip(("id", "rule", "severity", "summary", "happened_from"), r)) for r in conn.execute("""
        SELECT id, rule, severity, summary, happened_from FROM approved_changes
        WHERE (rule = 'graph_fact' AND EXISTS (SELECT 1 FROM jsonb_array_elements_text(baseline->'relation_ids') x
                                             WHERE x::bigint = ANY(%s)))
           OR (rule IN ('new_document', 'document_version') AND source_ids && %s::bigint[])
        ORDER BY happened_from DESC LIMIT 20""", (rel_ids, srcs))]
    out["watchers"] = conn.execute("SELECT count(*) FROM watches WHERE active AND %s = ANY(companies)", (cid,)).fetchone()[0]
    return out


def list_companies(conn) -> list[dict]:
    return [dict(zip(("id", "name", "kind", "country", "org_type", "typed_by", "facts"), r)) for r in conn.execute(
        "SELECT id, name, kind, country, org_type, typed_by, facts FROM companies ORDER BY facts DESC, name")]


def main(argv: list[str]) -> int:
    import psycopg

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if argv[:1] == ["classify"]:
            return classify(conn, "--no-llm" not in argv)
        if argv[:1] == ["list"]:
            for c in list_companies(conn):
                print(f"  {c['id']:4} {c['name']:35} {c['org_type']:12} {c['kind']:12} {c['facts']:3} verified line(s)"
                      f"  [typed by {c['typed_by']}]")
            return 0
        if argv[:1] == ["show"] and len(argv) > 1:
            cid = find(conn, " ".join(argv[1:]))
            p = profile(conn, cid) if cid else None
            if not p:
                print("not a tracked company (see: companies list)")
                return 1
            print(f"{p['name']} ({p['org_type']}, {p['kind']}{', ' + p['country'] if p['country'] else ''})"
                  f"  other names: {', '.join(p['other_names']) or '-'}  watched by {p['watchers']}")
            for l in p["lines"]:
                if l["about_document"] and l["predicate"] == "mentions":
                    continue
                print(f"  - {l['subject']} {l['predicate']} {l['object']}: \"{l['quote'][:110]}\" "
                      f"({l['publisher']}, {l['published']}) {l['url'] or ''}")
            docs = [l for l in p["lines"] if l["about_document"]]
            if docs:
                print(f"  documents that mention it: {len(docs)}")
            for a in p["alerts"]:
                print(f"  alert [{a['severity']}] {a['summary'][:140]}")
            return 0
    print(__doc__)
    return 2
