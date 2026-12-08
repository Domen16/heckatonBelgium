"""Knowledge graph upkeep: ontology types, quality checks, wiki page versions. Code only, $0, no model call.

  python -m agent graph classify [--dry-run]     type every entity (common/ontology.py), add other names in other
                                                 languages, lift the earlier cleanup's flags on places
  python -m agent graph check [--label TEXT] [--no-save]
                                                 run every quality check; saved as a row of graph_quality_runs, so two
                                                 runs give the before / after of a cleanup
  python -m agent graph wiki [--dry-run]         a new page version for every entity whose verified facts changed

Every write is a new row (append-only tables): a classification row by 'ontology-agent', a lifted flag row by
'graph-quality', a page version. Undo = a newer row. Merges and kind changes are never done here: they need an
approver (review queue, GET /graph/resolver/queue).
"""
from __future__ import annotations

import collections
import datetime as dt
import hashlib
import json
import re

from common import ontology
from common.names import norm

from . import quality

ACTOR = "ontology-agent"
FLAG_ACTOR = "graph-quality"         # the cleanup's own flags; flags by other agents are never lifted here
RULES_VERSION = 1
STALE_DAYS = 365
SAMPLE = 25


# ---------------------------------------------------------------- classify

def _org_types(conn) -> dict[int, str]:
    return dict(conn.execute("SELECT entity_id, org_type FROM current_org_types").fetchall())


def classify(conn, dry_run: bool = False) -> int:
    org = _org_types(conn)
    current = {r[0]: r[1:] for r in conn.execute(
        "SELECT entity_id, type_key, canonical_key, country, method FROM current_entity_classes").fetchall()}
    rows = conn.execute("""SELECT id, kind, name FROM entities WHERE canonical_entity(id) = id ORDER BY id""").fetchall()
    new, by_type = [], collections.Counter()
    for eid, kind, name in rows:
        c = ontology.classify(name, kind, org.get(eid))
        ck = ontology.canonical_key(name, c.type, c.country)
        by_type[c.type] += 1
        cur = current.get(eid)
        if cur and cur[3] == "review":
            continue                                   # a person decided: rules never overrule
        if cur and cur[:3] == (c.type, ck, c.country):
            continue                                   # nothing changed since the last run
        new.append((eid, name, kind, c, ck, cur))

    # places: the earlier cleanup flagged them ("is a place, not an organisation"); they are kept now
    lift = conn.execute("""SELECT f.entity_id, e.name FROM flagged_entities f JOIN entities e ON e.id = f.entity_id
                           WHERE f.actor = %s AND f.reason LIKE '%%is a place%%'""", (FLAG_ACTOR,)).fetchall()
    lift = [(i, n) for i, n in lift if ontology.place_of(n)]

    # other names: every known name of a place in English, French, Dutch and German, on the bubble with most lines
    places = collections.defaultdict(list)
    for eid, kind, name in rows:
        p = ontology.place_of(name)
        if p:
            places[p].append(eid)
    aliases = []
    if places:
        lines = dict(conn.execute("""SELECT e, count(*) FROM graph_lines g, unnest(ARRAY[g.subject_cid, g.object_cid]) e
                                     WHERE e = ANY(%s) GROUP BY e""",
                                  ([i for ids in places.values() for i in ids],)).fetchall())
        for (t, code), ids in places.items():
            best = max(ids, key=lambda i: (lines.get(i, 0), -i))
            names = ontology.COUNTRIES[code] if t == "country" else ontology.REGIONS[code][0]
            aliases += [(best, n) for n in names]

    print(f"entities typed: {len(rows)}")
    for t, n in by_type.most_common():
        print(f"  {t:24} {n}")
    print(f"\nNEW OR CHANGED classifications: {len(new)}")
    for eid, name, kind, c, ck, cur in new[:40]:
        was = f" (was {cur[0]})" if cur else ""
        print(f"  {name[:60]:60} {kind:12} -> {c.type}{was}   {ck}")
    if len(new) > 40:
        print(f"  ... and {len(new) - 40} more")
    print(f"\nPLACE FLAGS LIFTED (kept and typed as country / region): {len(lift)}")
    for _, n in lift:
        print(f"  {n}")
    if dry_run:
        print("\n(dry run: nothing saved)")
        return 0
    with conn.transaction():
        for eid, name, kind, c, ck, cur in new:
            conn.execute("""INSERT INTO entity_classifications (entity_id, type_key, canonical_key, country, method,
                                                                confidence, actor, reason, rules_version)
                            VALUES (%s, %s, %s, %s, 'rule', %s, %s, %s, %s)""",
                         (eid, c.type, ck, c.country, c.confidence, ACTOR, c.reason, RULES_VERSION))
        for eid, n in lift:
            conn.execute("""INSERT INTO entity_flags (entity_id, flag, lifted, actor, reason)
                            VALUES (%s, 'not_an_entity', true, %s, %s)""",
                         (eid, FLAG_ACTOR, f"'{n}' is a place: kept and typed as a country or region (ontology "
                                           f"v{RULES_VERSION}); flag it again to hide it"))
        added = 0
        for eid, n in aliases:
            added += conn.execute("""INSERT INTO entity_aliases (alias_norm, alias, entity_id, origin)
                                     VALUES (%s, %s, %s, 'seed') ON CONFLICT DO NOTHING""",
                                  (norm(n), n, eid)).rowcount
    print(f"\nsaved: {len(new)} classification(s) by {ACTOR}, {len(lift)} flag(s) lifted by {FLAG_ACTOR}, "
          f"{added} other name(s) in other languages")
    propose_duplicates(conn)
    return 0


def propose_duplicates(conn) -> int:
    """Current entities that share a canonical id go to the review queue (method 'canonical'). Never merged here:
    only an approver merges. A pair already proposed, or an entity already in an open proposal with one of its
    group: only the pair with the entity that stays is checked, so A-B queued does not hide A-C and B-C."""
    rows = conn.execute("""SELECT k.id, k.kind, k.name, k.type_key, k.canonical_key, k.lines, e.created_by
                           FROM kg_entities k JOIN entities e ON e.id = k.id
                           WHERE k.type_key NOT IN ('document', 'event') AND k.canonical_key IS NOT NULL""").fetchall()
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r[4]].append(r)
    open_pairs = conn.execute("SELECT entity_a, entity_b FROM resolver_queue").fetchall()
    added = 0
    for ck, g in groups.items():
        if len(g) < 2:
            continue
        # stays: the stored kind that fits its type best (CWaPE stays the regulator, a publisher stored as regulator
        # goes), then one set up by a seed or a person, then more verified lines, then the older
        stays = max(g, key=lambda r: (ontology.kind_fit(r[1], r[3]), r[6] in ("seed", "domen", "admin"), r[5], -r[0]))
        for r in g:
            if r[0] == stays[0] or any({r[0], stays[0]} == set(p) for p in open_pairs):
                continue
            a, b = sorted((r[0], stays[0]))
            added += conn.execute("""INSERT INTO resolver_proposals (entity_a, entity_b, score, method, evidence, pair_key)
                                     VALUES (%s, %s, 0.9, 'canonical', %s, %s) ON CONFLICT (pair_key) DO NOTHING""",
                                  (r[0], stays[0], f"same canonical id {ck}: '{r[2]}' ({r[1]}) and '{stays[2]}' "
                                                   f"({stays[1]})", f"{a}:{b}")).rowcount
    print(f"duplicates by canonical id queued for an approver: {added} new proposal(s)")
    return added


# ---------------------------------------------------------------- quality checks

ENCODING = {
    "mojibake": re.compile("Ã[\x80-\xbf©¨ª«®´¹¢§ ]|â€|Â[ \xa0°]"),
    "escaped_unicode": re.compile(r"\\u[0-9a-fA-F]{4}"),
    "replacement_char": re.compile("�"),
    "html_entity": re.compile(r"&(?:amp|quot|lt|gt|nbsp|eacute|egrave|agrave|ccedil|rsquo|lsquo|#\d{2,5});"),
    "c1_control": re.compile("[\x80-\x9f]"),
}


def encoding_problem(text: str | None) -> str | None:
    for k, rx in ENCODING.items():
        if text and rx.search(text):
            return k
    return None


def _check(key, title, severity, items, explain, count=None):
    return {"key": key, "title": title, "severity": severity, "count": len(items) if count is None else count,
            "items": items[:SAMPLE], "explain": explain}


def run_checks(conn) -> tuple[list[dict], dict]:
    """Every check is a query plus code rules. Nothing is changed. Returns (checks, totals)."""
    org = _org_types(conn)
    ents = conn.execute("""SELECT id, kind, name, type_key, canonical_key, country, type_confidence, lines
                           FROM kg_entities""").fetchall()
    E = [dict(zip(("id", "kind", "name", "type", "key", "country", "conf", "lines"), r)) for r in ents]
    for e in E:
        e["stored"] = e["key"] is not None
        if not e["stored"]:              # not classified yet: judge it by the rules anyway, and say so below
            c = ontology.classify(e["name"], e["kind"], org.get(e["id"]))
            e.update(type=c.type, key=ontology.canonical_key(e["name"], c.type, c.country), conf=c.confidence)
    actors = [e for e in E if e["type"] not in ("document", "event")]
    checks = []

    # 1. duplicates: two current bubbles with one canonical id, plus open resolver proposals
    groups = collections.defaultdict(list)
    for e in actors:
        if e["key"]:
            groups[e["key"]].append(e)
    dups = [{"canonical_key": k, "entities": [{"id": x["id"], "name": x["name"], "kind": x["kind"]} for x in g]}
            for k, g in sorted(groups.items()) if len(g) > 1]
    checks.append(_check("duplicate_entities", "Duplicate entities", "high", dups,
                         "Current entities that share one canonical id. Merging needs an approver (review queue)."))

    # 2. invalid classifications
    pubs = quality.publishers(conn)
    bad = []
    for e in actors:
        hit = quality.problem(e["name"], e["kind"], pubs)
        if hit:
            bad.append({"id": e["id"], "name": e["name"], "issue": hit[1]})
        elif e["kind"] == "regulator" and e["type"] not in ("regulator", "eu_institution", "government_body"):
            bad.append({"id": e["id"], "name": e["name"], "issue": f"stored as a regulator, typed {e['type']}: "
                                                                    f"the kind fix waits for an approver"})
    checks.append(_check("invalid_classifications", "Invalid classifications", "high", bad,
                         "Entities that break the entity rules (quality.py) or whose stored kind contradicts their type."))
    unc = [{"id": e["id"], "name": e["name"], "would_be": e["type"]} for e in actors if not e["stored"]] + \
          [{"id": e["id"], "name": e["name"], "would_be": e["type"], "issue": "only the stored kind says what it is"}
           for e in actors if e["stored"] and e["type"] == "organisation"]
    checks.append(_check("unclassified_entities", "Unclassified entities", "medium", unc,
                         "No ontology type stored yet (run graph classify), or typed only as 'organisation'."))

    # 3. unsupported relationships (refused by the quote check or the verifier: hidden, counted)
    rej = conn.execute("""SELECT r.id, s.name, r.predicate, o.name, r.verdict, r.verdict_reason
                          FROM relations r JOIN entities s ON s.id = r.subject_id JOIN entities o ON o.id = r.object_id
                          WHERE r.verdict IN ('not_supported', 'quote_not_found')
                            AND (r.source_id IS NULL OR r.source_id IN (SELECT id FROM approved_sources))
                          ORDER BY r.id DESC""").fetchall()
    checks.append(_check("unsupported_relationships", "Unsupported relationships (hidden)", "info",
                         [{"id": i, "line": f"{s} {p} {o}", "verdict": v, "reason": w} for i, s, p, o, v, w in rej],
                         "Lines the code quote check or the verifier refused. They never show; listed for the audit."))

    # 4. unverified relationships (the verifier said 'partly')
    part = conn.execute("""SELECT r.id, s.name, r.predicate, o.name, r.verdict_reason
                           FROM relations r JOIN entities s ON s.id = r.subject_id JOIN entities o ON o.id = r.object_id
                           WHERE r.verdict IN ('partly', 'not_verified')
                             AND (r.source_id IS NULL OR r.source_id IN (SELECT id FROM approved_sources))
                           ORDER BY r.id DESC""").fetchall()
    checks.append(_check("unverified_relationships", "Unverified relationships", "medium",
                         [{"id": i, "line": f"{s} {p} {o}", "reason": w} for i, s, p, o, w in part],
                         "The verifier judged these only partly supported: hidden until re-checked."))

    # 5. missing sources: a visible line with no source and no alert, or an empty quote
    miss = conn.execute("""SELECT g.id, s.name, g.predicate, o.name FROM graph_lines g
                           JOIN entities s ON s.id = g.subject_cid JOIN entities o ON o.id = g.object_cid
                           WHERE (g.source_id IS NULL AND g.change_id IS NULL) OR coalesce(trim(g.quote), '') = ''
                           ORDER BY g.id""").fetchall()
    checks.append(_check("missing_sources", "Facts without a source", "high",
                         [{"id": i, "line": f"{s} {p} {o}"} for i, s, p, o in miss],
                         "Every visible fact must carry a source document or data alert and an exact quote."))

    # 6. isolated entities: no verified line at all
    iso = [{"id": e["id"], "name": e["name"], "type": e["type"]} for e in actors if not e["lines"]]
    checks.append(_check("isolated_entities", "Isolated entities", "low", iso,
                         "Entities with no verified line: names from refused lines, or seeds nothing has mentioned yet."))

    # 7. stale information: newest evidence older than STALE_DAYS
    latest = dict(conn.execute("""
        SELECT e, max(coalesce(g.happened_at, g.published_at, g.learned_at))
        FROM graph_lines g, unnest(ARRAY[g.subject_cid, g.object_cid]) e GROUP BY e""").fetchall())
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=STALE_DAYS)
    stale = [{"id": e["id"], "name": e["name"], "latest": latest[e["id"]].date().isoformat()}
             for e in actors if e["id"] in latest and latest[e["id"]] < cutoff]
    checks.append(_check("stale_information", f"Stale entities (no evidence in {STALE_DAYS} days)", "low", stale,
                         "The newest verified fact about these is more than a year old."))

    # 8. conflicting facts: (a) opposite stances of one organisation on one topic within 90 days;
    #    (b) the companies agent and the ontology rules disagree on what an organisation is
    pos = conn.execute("""SELECT company_id, company, topic_key, stance, published_at, id FROM approved_company_positions
                          WHERE stance IN ('supports', 'opposes') AND topic_key IS NOT NULL
                          ORDER BY company_id, topic_key, published_at""").fetchall()
    conf = []
    by = collections.defaultdict(list)
    for cid, name, topic, stance, when, pid in pos:
        by[(cid, name, topic)].append((stance, when, pid))
    for (cid, name, topic), xs in by.items():
        for i, (s1, w1, p1) in enumerate(xs):
            for s2, w2, p2 in xs[i + 1:]:
                if s1 != s2 and w1 and w2 and abs((w2 - w1).days) <= 90:
                    conf.append({"id": cid, "name": name, "issue": f"{s1} and {s2} on {topic} within 90 days",
                                 "positions": [p1, p2]})
    # a TSO, an exchange or a newspaper is also a company; ENTSO-E and the EU DSO Entity are bodies set up by EU law
    expect = {"company": {"company", "tso", "dso", "market_operator", "media"},
              "public_body": {"government_body", "regulator", "eu_institution", "research_body", "association"},
              "publication": {"media", "regulatory_document"}, "asset": {"infrastructure_project"}}
    for e in actors:
        ot = org.get(e["id"])
        if ot in expect and e["type"] not in expect[ot] and e["conf"] and float(e["conf"]) >= 1.0:
            conf.append({"id": e["id"], "name": e["name"],
                         "issue": f"companies agent says {ot}, the curated list says {e['type']}"})
    checks.append(_check("conflicting_facts", "Conflicting facts", "medium", conf,
                         "Opposite verified stances close together, or two agents disagreeing on what an entity is."))

    # 9. encoding errors in what was collected and what the graph shows
    enc = []
    for sid, publisher, title in conn.execute("SELECT id, publisher, title FROM approved_sources WHERE title IS NOT NULL"):
        k = encoding_problem(title)
        if k:
            enc.append({"where": "document title", "source_id": sid, "publisher": publisher, "problem": k,
                        "text": title[:120]})
    for cid, sid, publisher, text in conn.execute("""SELECT c.id, c.source_id, s.publisher, c.text FROM approved_chunks c
                                                     JOIN approved_sources s ON s.id = c.source_id"""):
        k = encoding_problem(text)
        if k:
            m = ENCODING[k].search(text)
            enc.append({"where": "document text", "source_id": sid, "chunk_id": cid, "publisher": publisher,
                        "problem": k, "text": text[max(0, m.start() - 40):m.end() + 40]})
    for e in E:
        k = encoding_problem(e["name"])
        if k:
            enc.append({"where": "entity name", "id": e["id"], "problem": k, "text": e["name"][:120]})
    for rid, q in conn.execute("SELECT id, quote FROM graph_lines"):
        k = encoding_problem(q)
        if k:
            enc.append({"where": "quote", "relation_id": rid, "problem": k, "text": q[:120]})
    checks.append(_check("encoding_errors", "Text encoding errors", "high", enc,
                         "Broken characters from collection (é read as Ã©, \\u00e9, &eacute;, �). Fix in the collector."))

    # 10. pending review: what waits for a person
    queue = conn.execute("""SELECT q.id, q.method, a.name, b.name FROM resolver_queue q
                            JOIN entities a ON a.id = q.entity_a JOIN entities b ON b.id = q.entity_b
                            ORDER BY q.id""").fetchall()
    low = [e for e in actors if e["conf"] is not None and float(e["conf"]) < 0.5]
    pend = [{"proposal": i, "method": m, "pair": f"{a} -> {b}"} for i, m, a, b in queue] + \
           [{"id": e["id"], "name": e["name"], "issue": "type uncertain: needs a person"} for e in low]
    checks.append(_check("pending_review", "Pending review items", "medium", pend,
                         "Merges, kind fixes and uncertain types that only an approver may decide."))

    totals = {
        "entities": len(actors), "documents": sum(1 for e in E if e["type"] == "document"),
        "events": sum(1 for e in E if e["type"] == "event"),
        "visible_lines": conn.execute("SELECT count(*) FROM graph_lines").fetchone()[0],
        "flagged": conn.execute("SELECT count(*) FROM flagged_entities").fetchone()[0],
        "classified": sum(1 for e in E if e["stored"]),
        "by_type": dict(collections.Counter(e["type"] for e in actors).most_common()),
        "open_review_queue": len(queue),
    }
    return checks, totals


def check(conn, label: str | None = None, save: bool = True) -> int:
    checks, totals = run_checks(conn)
    prev = conn.execute("SELECT id, at, label, metrics FROM graph_quality_runs ORDER BY id DESC LIMIT 1").fetchone()
    metrics = {c["key"]: c["count"] for c in checks}
    print(f"entities {totals['entities']} · visible lines {totals['visible_lines']} · flagged {totals['flagged']}")
    if prev:
        print(f"compared with run {prev[0]} ({prev[2] or 'no label'}, {prev[1]:%Y-%m-%d %H:%M})")
    for c in checks:
        was = prev[3].get(c["key"]) if prev else None
        delta = "" if was is None else f"  (was {was}, {c['count'] - was:+d})"
        print(f"  {c['severity']:6} {c['title']:48} {c['count']:5}{delta}")
    if save:
        rid = conn.execute("""INSERT INTO graph_quality_runs (label, metrics, checks, totals, rules_version)
                              VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                           (label, json.dumps(metrics), json.dumps(checks, default=str), json.dumps(totals),
                            RULES_VERSION)).fetchone()[0]
        print(f"\nsaved as graph_quality_runs {rid}")
    return 0


# ---------------------------------------------------------------- wiki page versions

def wiki_refresh(conn, dry_run: bool = False) -> int:
    """A new version for each entity whose verified facts, type or names changed since its last version."""
    facts = collections.defaultdict(set)
    for rid, s, o in conn.execute("SELECT id, subject_cid, object_cid FROM graph_lines"):
        facts[s].add(rid)
        facts[o].add(rid)
    ents = conn.execute("SELECT id, name, type_key, canonical_key FROM kg_entities WHERE type_key NOT IN ('document', 'event')").fetchall()
    names = collections.defaultdict(list)
    for eid, alias in conn.execute("SELECT canonical_entity(entity_id), alias FROM entity_aliases"):
        names[eid].append(alias)
    last = {r[0]: r[1:] for r in conn.execute("""SELECT DISTINCT ON (entity_id) entity_id, version, fingerprint, fact_ids,
                                                 type_key FROM entity_wiki_versions ORDER BY entity_id, version DESC""")}
    todo = []
    for eid, name, t, ck in ents:
        fs = sorted(facts.get(eid, ()))
        if not fs:
            continue                                     # no page without a verified fact
        fp = hashlib.sha256(json.dumps([fs, t, ck, sorted(names[eid])]).encode()).hexdigest()[:16]
        prev = last.get(eid)
        if prev and prev[1] == fp:
            continue
        new = sorted(set(fs) - set(prev[2] if prev else ()))
        parts = []
        if new:
            parts.append(f"{len(new)} new verified fact{'s' * (len(new) != 1)}")
        if prev and prev[3] != t:
            parts.append(f"type {prev[3]} -> {t}")
        if not prev:
            parts = [f"first version: {len(fs)} verified fact{'s' * (len(fs) != 1)}"]
        todo.append((eid, (prev[0] + 1) if prev else 1, fp, fs, new, t, ck, "; ".join(parts) or "other names changed", name))
    print(f"pages with verified facts: {sum(1 for e in ents if facts.get(e[0]))}; new versions: {len(todo)}")
    for eid, v, fp, fs, new, t, ck, summ, name in todo[:30]:
        print(f"  v{v:<3} {name[:50]:50} {summ}")
    if dry_run:
        print("(dry run: nothing saved)")
        return 0
    with conn.transaction():
        for eid, v, fp, fs, new, t, ck, summ, _ in todo:
            conn.execute("""INSERT INTO entity_wiki_versions (entity_id, version, fingerprint, fact_ids, new_fact_ids,
                                                              type_key, canonical_key, summary)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""", (eid, v, fp, fs, new, t, ck, summ))
    print(f"saved {len(todo)} page version(s)")
    return 0
