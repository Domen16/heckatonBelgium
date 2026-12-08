"""The knowledge graph: who did what to which market, with a source and a verdict on every line.

  python -m agent graph build [--limit N] [--code-only]   build lines (code first, then the extractor)
  python -m agent graph summary                           counts, top bubbles, example lines
  python -m agent graph show NAME                         one bubble and all its lines
  python -m agent graph clean [--dry-run]                 hide people, roles, e-mail addresses, web pages and
                                                          descriptions already in the graph (flags, liftable);
                                                          queue kind fixes (publishers that are not regulators)
  python -m agent graph classify|check|wiki               ontology types, quality checks, wiki versions (kg.py)

Pipeline per document chunk:
  1. code lines ($0): publisher -publishes-> document; document -about_product-> aFRR/mFRR/... when the text
     names the product (quote = that sentence); data alerts become events -about_product-> imbalance.
  2. extractor (LLM_MODEL, gpt-5-nano): reads the chunk, proposes entities and relations with an exact quote.
  3. resolver: names -> bubbles through entity_aliases ("Commission de Régulation ..." = CREG), simple rules
     (acronym in brackets, near-identical spelling); otherwise a new bubble. Unknown products are dropped.
  4. code check: the quote must really appear in the chunk ($0; stops made-up quotes).
  5. verifier (VERIFIER_MODEL, gpt-5-mini): one call per chunk judges every line against the chunk text.
  6. every line is stored with its verdict; only supported lines are visible (approved_relations).
"""
from __future__ import annotations

import datetime as dt
import difflib
import json
import os
import re
import sys
import unicodedata
import uuid
from decimal import Decimal

import litellm

from common import ontology

from . import citations, llm, quality, verify

KINDS = ("regulator", "tso", "organisation", "product", "regulation", "place", "commodity", "technology", "project")
# documents the graph is built from: regulators, EU bodies and industry associations (not trade press)
PUBLISHERS = ("CREG", "ACER", "European Commission", "CWaPE", "EU DSO Entity", "Energy Storage Europe", "WindEurope", "smartEn", "Coreso")
PREDICATES = ("decides_on", "approves", "consults_on", "fines", "applies_to", "concerns", "publishes", "mentions",
              *ontology.NEW_PREDICATES)        # supplies, located_in, invests_in, ... (migration 46)
DATA_RULES = ("price_spike", "negative_price", "daily_move", "imbalance_extreme", "revision", "validation")
SAFETY_USD = 0.02          # stop this far below the daily cap, so answers keep working

PROMPT = """You extract a knowledge graph from ONE text about the energy market. Return JSON only:
{"entities":[{"name":"...","kind":"regulator|tso|organisation|product|regulation|place|commodity|technology|project|person"}],
 "relations":[{"subject":"name","predicate":"...","object":"name","detail":"max 12 words or empty",
               "quote":"exact words","happened_on":"YYYY-MM-DD or null"}]}

Kinds: regulator = energy regulators and law makers (CREG, ACER, E-Control, European Commission);
tso = grid operators (Elia, TenneT); organisation = a company, association or public body WITH A NAME
(Fluxys Belgium, WindEurope, TED); product = balancing or market products (aFRR, mFRR, FCR, imbalance,
day-ahead, intraday); regulation = a law, network code, guideline, methodology or decision WITH A TITLE OR
NUMBER (Directive (EU) 2024/1711, Decision (B)658E/99, CACM, Cyber Resilience Act); place = a country, region or
sea (Belgium, Flanders, North Sea); commodity = natural gas, LNG, hydrogen, copper, lithium ...; technology = HVDC,
battery storage, heat pumps, offshore wind ...; project = a NAMED infrastructure project (Princess Elisabeth Island,
Ventilus, Nautilus interconnector); person = a named person or a job title (ministers, commissioners, directors):
list them as person, they are never kept.
News sites and magazines that publish the text are organisations, never regulators.

Predicates (subject -> object):
  decides_on   a regulator/organisation takes a decision about a regulation, product or organisation
  approves     approves a proposal, methodology or regulation
  consults_on  runs a public consultation on something
  fines        fines an organisation (detail: amount and legal basis)
  applies_to   a regulation applies to an organisation or product
  concerns     a decision, report or regulation is about a product or organisation
  publishes    publishes a report, guidance or regulation
  supplies / produces           a company supplies or produces a commodity, product or equipment
  depends_on                    something depends on a commodity, technology, supplier or approval
  located_in / operates_in      an organisation or project is in / active in a place or market
  connected_to                  two grids, projects or countries are physically connected
  invests_in / owns             an organisation invests in or owns a project or company (detail: amount)
  regulated_by / affects        something is regulated by a regulator; a rule or event affects something
  participates_in               an organisation takes part in a market, project or body
  uses_technology               a project or organisation uses a technology
  supported_by                  a project or rule is supported (funded, backed) by an organisation
  mentions     only if nothing more specific fits

Rules:
- Only what the TEXT states. No outside knowledge, no guesses.
- Subjects and objects must be NAMED things listed in "entities": an organisation, regulator, grid operator,
  product or regulation with a name. Never a description, activity, group or role ("reporting energy data",
  "market abuse", "market participants", "generators", "a balancing service provider", "consultation"),
  never a person. Places are fine as places ("France" in located_in / operates_in / connected_to).
- Do NOT return "<publisher> publishes <this document>": that line is added automatically.
- The quote comes from the TEXT, never from the PUBLISHER/TITLE lines.
- quote: 6 to 30 words copied EXACTLY from the text (same words, same order) that prove the relation.
- Names as written in the text. Use the publisher's name when the text says "we" or "the Agency".
- At most 6 relations, the most important first. Return empty lists if the text has none."""


from common.names import norm  # noqa: E402  (one definition, shared with watches and search)


# ---------------------------------------------------------------- resolver

def resolve(conn, name: str, kind: str, create: bool = True) -> tuple[int | None, str]:
    """Returns (entity id, how it was found). Products are never created: only the known list."""
    name = re.sub(r"\s+", " ", name).strip(" .,;:'\"")
    if not name or len(name) > 160:
        return None, "empty or too long name"
    n = norm(name)
    row = conn.execute("""SELECT a.entity_id FROM entity_aliases a JOIN entities e ON e.id = a.entity_id
                          WHERE a.alias_norm = %s ORDER BY (e.kind = %s) DESC LIMIT 1""", (n, kind)).fetchone()
    if row:          # follow merges: a name of a merged bubble resolves to the bubble it went into
        return conn.execute("SELECT canonical_entity(%s)", (row[0],)).fetchone()[0], "alias"
    # Rule 1: "Agency for the Cooperation of Energy Regulators (ACER)" -> try the bracket and the rest.
    m = re.match(r"(.+?)\s*\(([^)]+)\)\s*$", name)
    if m:
        for part in (m.group(2), m.group(1)):
            eid, how = resolve(conn, part, kind, create=False)
            if eid:
                _alias(conn, name, eid, "rule")
                return eid, "rule: bracket"
    # Rule 2: near-identical spelling of a known name of the same kind ("E Control" ~ "E-Control").
    names = conn.execute("""SELECT a.alias_norm, a.entity_id FROM entity_aliases a JOIN entities e ON e.id = a.entity_id
                            WHERE e.kind = %s""", (kind,)).fetchall()
    close = difflib.get_close_matches(n, [a for a, _ in names], n=1, cutoff=0.92)
    if close:
        eid = dict(names)[close[0]]
        _alias(conn, name, eid, "rule")
        return eid, "rule: spelling"
    if not create or kind == "product":
        return None, f"unknown {kind}"
    eid = _upsert(conn, ["kind", "name", "created_by"], [kind, name, "resolver"])
    _alias(conn, name, eid, "extractor")
    return eid, "new"


def _alias(conn, alias: str, eid: int, origin: str):
    conn.execute("""INSERT INTO entity_aliases (alias_norm, alias, entity_id, origin) VALUES (%s,%s,%s,%s)
                    ON CONFLICT DO NOTHING""", (norm(alias), alias, eid, origin))


def _entity(conn, kind: str, name: str, **extra) -> int:
    return _upsert(conn, ["kind", "name", "created_by"] + list(extra), [kind, name[:300], "code"] + list(extra.values()))


def _upsert(conn, cols: list, vals: list) -> int:
    """Insert a bubble or return the existing one (the agent's login may insert, never update)."""
    row = conn.execute(f"""INSERT INTO entities ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})
                           ON CONFLICT (kind, name) DO NOTHING RETURNING id""", vals).fetchone()
    if row:
        return row[0]
    return conn.execute("SELECT id FROM entities WHERE kind = %s AND name = %s", (vals[0], vals[1])).fetchone()[0]


def _line(conn, **r) -> bool:
    """Insert one relation; returns False when it already exists (dedup_key)."""
    cols = list(r)
    row = conn.execute(f"""INSERT INTO relations ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})
                           ON CONFLICT (dedup_key) DO NOTHING RETURNING id""", list(r.values())).fetchone()
    return row is not None


# ---------------------------------------------------------------- code lines ($0)

def _products(conn) -> list[tuple[int, str, re.Pattern]]:
    rows = conn.execute("""SELECT e.id, e.name, a.alias FROM entities e JOIN entity_aliases a ON a.entity_id = e.id
                           WHERE e.kind = 'product'""").fetchall()
    out = []
    for eid, name, alias in rows:
        if alias.lower() in ("imbalance", "intraday"):         # too common alone: need the longer phrases
            continue
        out.append((eid, name, re.compile(r"(?<![\w-])" + re.escape(alias) + r"(?![\w-])", re.I)))
    return out


def code_lines(conn) -> dict:
    stats = {"documents": 0, "about_product": 0, "events": 0}
    products = _products(conn)
    docs = conn.execute("""SELECT s.id, s.publisher, s.title, s.published_at, s.url FROM approved_sources s
                           WHERE s.id IN (SELECT DISTINCT source_id FROM approved_chunks)""").fetchall()
    for sid, publisher, title, published, url in docs:
        title = (title or url)[:300]
        did = _entity(conn, "document", title, source_id=sid)
        pub, _ = resolve(conn, publisher, quality.publisher_kind(publisher))
        stats["documents"] += _line(conn, subject_id=pub, predicate="publishes", object_id=did, origin="code",
                                    source_id=sid, quote=title, published_at=published, verdict="by_code",
                                    dedup_key=f"pub:{sid}")
        for cid, text in conn.execute("SELECT id, text FROM approved_chunks WHERE source_id = %s", (sid,)):
            for pid, pname, rx in products:
                m = rx.search(text)
                if not m:
                    continue
                start = max(text.rfind(".", 0, m.start()) + 1, m.start() - 200)
                end = text.find(".", m.end())
                quote = re.sub(r"\s+", " ", text[start:end if end != -1 else m.end() + 200]).strip()[:300]
                stats["about_product"] += _line(
                    conn, subject_id=did, predicate="about_product", object_id=pid, origin="code", chunk_id=cid,
                    source_id=sid, quote=quote, published_at=published, verdict="by_code",
                    verdict_reason=f"the text names {pname}", dedup_key=f"kw:{sid}:{pid}")
    elia, _ = resolve(conn, "Elia", "tso")
    for chid, rule, title, summary, hfrom, products_, source_ids in conn.execute(
            """SELECT id, rule, title, summary, happened_from, products, source_ids FROM approved_changes
               WHERE rule = ANY(%s) ORDER BY id""", (list(DATA_RULES),)).fetchall():
        name = (title or summary)[:120]
        eid = _entity(conn, "event", name, change_id=chid, source_id=source_ids[-1] if source_ids else None)
        stats["events"] += _line(conn, subject_id=elia, predicate="publishes", object_id=eid, origin="code",
                                 change_id=chid, source_id=source_ids[-1] if source_ids else None, quote=summary,
                                 happened_at=hfrom, verdict="by_code", dedup_key=f"evt:{chid}")
        for p in products_ or []:
            pid, _ = resolve(conn, p, "product", create=False)
            if pid:
                _line(conn, subject_id=eid, predicate="about_product", object_id=pid, origin="code", change_id=chid,
                      source_id=source_ids[-1] if source_ids else None, quote=summary, happened_at=hfrom,
                      verdict="by_code", dedup_key=f"evtp:{chid}:{pid}")
    return stats


# ---------------------------------------------------------------- extractor + verifier

def _extract(chunk_text: str, header: str) -> tuple[dict, llm.Usage]:
    resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=1500, reasoning_effort="minimal",
                              response_format={"type": "json_object"},
                              messages=[{"role": "system", "content": PROMPT},
                                        {"role": "user", "content": f"{header}\nTEXT:\n{chunk_text}"}])
    u = resp.usage
    try:
        data = json.loads(resp.choices[0].message.content or "{}")
    except json.JSONDecodeError:
        data = {}
    return data, llm.Usage(int(u.prompt_tokens or 0), int(u.completion_tokens or 0))


def _date(s) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(s)[:10]).replace(tzinfo=dt.timezone.utc) if s else None
    except ValueError:
        return None


def extract_chunk(conn, chunk: tuple, run_id) -> dict:
    """Extract, resolve, check and verify the lines of one chunk. Returns counts and costs."""
    from .__main__ import log
    cid, sid, publisher, title, published, text = chunk
    header = f"PUBLISHER: {publisher}\nTITLE: {title}\nPUBLISHED: {published:%Y-%m-%d}" if published else \
        f"PUBLISHER: {publisher}\nTITLE: {title}"
    data, usage = _extract(text[:3000], header)
    log(conn, run_id, 1, f"graph extract chunk {cid}", usage)
    out = {"proposed": 0, "quote_not_found": 0, "unresolved": 0, "supported": 0, "rejected": 0, "duplicate": 0,
           "cost": float(usage.cost), "verifier_cost": 0.0}
    haystack = citations._norm(f"{title} {text}")
    did = conn.execute("SELECT id FROM entities WHERE kind = 'document' AND name = %s",
                       ((title or "")[:300],)).fetchone()
    kinds = {norm(e.get("name", "")): e.get("kind") for e in data.get("entities", []) if isinstance(e, dict)}
    pubs = quality.publishers(conn)

    candidates, sentences = [], []
    for r in (data.get("relations") or [])[:6]:
        if not isinstance(r, dict) or r.get("predicate") not in PREDICATES:
            continue
        out["proposed"] += 1
        s_name, o_name, quote = str(r.get("subject", "")), str(r.get("object", "")), str(r.get("quote", "")).strip()
        s_kind, o_kind = kinds.get(norm(s_name)), kinds.get(norm(o_name))
        from .resolver import is_value          # "€150,000" is a detail, never a bubble
        if s_kind not in KINDS or o_kind not in KINDS or max(len(s_name.split()), len(o_name.split())) > 10 \
                or is_value(s_name) or is_value(o_name):
            out["unresolved"] += 1          # not a listed, named thing: a description, not a bubble
            continue
        if quality.problem(s_name, s_kind, pubs) or quality.problem(o_name, o_kind, pubs):
            out["unresolved"] += 1          # a person, a place, a role or an unnamed rule: never a bubble
            continue
        s_id, s_how = resolve(conn, s_name, s_kind)
        o_id, o_how = resolve(conn, o_name, o_kind)
        base = dict(predicate=r["predicate"], origin="extracted", chunk_id=cid, source_id=sid,
                    quote=quote[:500] or "(no quote)", happened_at=_date(r.get("happened_on")),
                    published_at=published, extractor_model=llm.MODEL, run_id=run_id,
                    detail=(str(r.get("detail") or "")[:200] or None))
        if not s_id or not o_id or s_id == o_id:
            out["unresolved"] += 1
            continue
        key = f"x:{cid}:{s_id}:{r['predicate']}:{o_id}"
        if len(quote.split()) < 4 or citations._norm(quote) not in haystack:
            out["quote_not_found"] += 1
            out["duplicate"] += not _line(conn, subject_id=s_id, object_id=o_id, verdict="quote_not_found",
                                          verdict_reason="the quote is not in the document text", dedup_key=key,
                                          **base)
            continue
        line = f"{s_name} {r['predicate'].replace('_', ' ')} {o_name}" + (f" ({base['detail']})" if base["detail"] else "")
        candidates.append((s_id, o_id, key, base))
        sentences.append(f'{line}. Quote: "{quote}"')

    if candidates:
        v = verify.judge(conn, sentences, None, kind="graph", ref=f"chunk {cid}",
                         shared_evidence=f"{header}\nTEXT:\n{text[:3000]}")
        out["verifier_cost"] = v["cost_usd"]
        for (s_id, o_id, key, base), vd in zip(candidates, v["verdicts"]):
            verdict = vd["verdict"]
            ok = verdict == "supported"
            new = _line(conn, subject_id=s_id, object_id=o_id, verdict=verdict, verdict_reason=vd["reason"],
                        verifier_model=v["model"], dedup_key=key, **base)
            out["duplicate"] += not new
            out["supported" if ok else "rejected"] += new
            if ok and new and did:          # the document mentions both sides of a verified line
                for eid in (s_id, o_id):
                    _line(conn, subject_id=did[0], predicate="mentions", object_id=eid, origin="code", chunk_id=cid,
                          source_id=sid, quote=base["quote"], published_at=published, verdict="by_code",
                          verdict_reason=f"from verified line {key}", dedup_key=f"m:{sid}:{eid}")
    return out


def build(conn, limit: int | None = None, code_only: bool = False) -> int:
    from .__main__ import spent_today
    print("code lines:", code_lines(conn))
    if code_only:
        return 0
    # Done = has lines, OR was already read once (the cost log names every chunk read; a chunk with no
    # facts in it must not be paid for again every day).
    done = {r[0] for r in conn.execute("""
        SELECT chunk_id FROM relations WHERE origin = 'extracted' AND chunk_id IS NOT NULL
        UNION
        SELECT substring(question FROM 'graph extract chunk ([0-9]+)')::bigint FROM llm_usage
        WHERE question LIKE 'graph extract chunk %'""")}
    chunks = [c for c in conn.execute(
        """SELECT c.id, s.id, s.publisher, s.title, s.published_at, c.text
           FROM approved_chunks c JOIN approved_sources s ON s.id = c.source_id
           WHERE s.publisher = ANY(%s) ORDER BY s.published_at DESC NULLS LAST, c.chunk_index""", (list(PUBLISHERS),))
              if c[0] not in done][: limit or None]
    run_id = uuid.uuid4()
    total: dict = {}
    stopped = False
    print(f"new document parts to read: {len(chunks)} ({len(done)} already read)")
    for n, ch in enumerate(chunks, 1):
        if spent_today(conn) >= llm.DAILY_BUDGET - Decimal(str(SAFETY_USD)):
            print(f"STOPPED before chunk {ch[0]}: daily budget nearly used (${spent_today(conn):.4f} of "
                  f"${llm.DAILY_BUDGET}). Run again tomorrow or raise LLM_DAILY_BUDGET_USD; done chunks are skipped.")
            stopped = True
            break
        r = extract_chunk(conn, ch, run_id)
        for k, v in r.items():
            total[k] = total.get(k, 0) + v
        print(f"  [{n}/{len(chunks)}] chunk {ch[0]} ({ch[2]}): proposed {r['proposed']}, supported {r['supported']}, "
              f"rejected {r['rejected']}, quote not found {r['quote_not_found']}, unresolved {r['unresolved']}")
    if total:
        print(f"\nTOTAL: {json.dumps({k: round(v, 6) if isinstance(v, float) else v for k, v in total.items()})}")
    return 3 if stopped else 0          # 3 = stopped at the daily cap (the pipeline then skips paid steps)


# ---------------------------------------------------------------- reading

def summary(conn) -> int:
    print("BUBBLES (visible = has at least one verified line)")
    for kind, n in conn.execute("""SELECT e.kind, count(DISTINCT e.id) FROM entities e JOIN graph_lines r
                                   ON e.id IN (r.subject_cid, r.object_cid) GROUP BY 1 ORDER BY 2 DESC"""):
        print(f"  {kind:12} {n}")
    print("\nLINES by origin and verdict (all, including rejected)")
    for origin, verdict, n in conn.execute("SELECT origin, verdict, count(*) FROM relations GROUP BY 1, 2 ORDER BY 1, 3 DESC"):
        print(f"  {origin:9} {verdict:16} {n}")
    print("\nVISIBLE LINES by type")
    for p, n in conn.execute("SELECT predicate, count(*) FROM approved_relations GROUP BY 1 ORDER BY 2 DESC"):
        print(f"  {p:14} {n}")
    print("\nTOP BUBBLES (most verified lines, documents and events left out)")
    for name, kind, n in conn.execute("""
            SELECT e.name, e.kind, count(*) FROM graph_lines r JOIN entities e ON e.id IN (r.subject_cid, r.object_cid)
            WHERE e.kind NOT IN ('document', 'event') GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 12"""):
        print(f"  {name:45.45} {kind:12} {n}")
    print("\nEXAMPLE VERIFIED LINES FROM THE EXTRACTOR")
    for row in conn.execute("""
            SELECT s.name, r.predicate, o.name, r.detail, r.quote, src.publisher, src.published_at, src.url, r.verdict_reason
            FROM graph_lines r JOIN entities s ON s.id = r.subject_cid JOIN entities o ON o.id = r.object_cid
            JOIN approved_sources src ON src.id = r.source_id
            WHERE r.origin = 'extracted' ORDER BY (r.predicate = 'mentions'), r.predicate, r.id LIMIT 10"""):
        _print_line(*row)
    return 0


def _print_line(s, p, o, detail, quote, publisher, published, url, reason=None):
    pd = f"{published:%d %b %Y}" if published else "?"
    print(f"  {s} --{p}--> {o}" + (f"  ({detail})" if detail else ""))
    print(f"      \"{quote[:160]}\"  [{publisher}, published {pd}] {url}")


def show(conn, name: str) -> int:
    eid, how = resolve(conn, name, "organisation", create=False)
    if not eid:
        row = conn.execute("SELECT id FROM entities WHERE name ILIKE %s ORDER BY length(name) LIMIT 1",
                           (f"%{name}%",)).fetchone()
        eid = row[0] if row else None
    if not eid:
        print(f"No bubble called {name}.")
        return 1
    kind, ename, desc = conn.execute("SELECT kind, name, description FROM entities WHERE id = %s", (eid,)).fetchone()
    aliases = [a for (a,) in conn.execute("SELECT alias FROM entity_aliases WHERE entity_id = %s", (eid,))]
    print(f"{ename} ({kind}){': ' + desc if desc else ''}\n  also called: {', '.join(aliases) or '-'}\n")
    for row in conn.execute("""
            SELECT s.name, r.predicate, o.name, r.detail, r.quote, coalesce(src.publisher, 'Elia'), r.published_at,
                   coalesce(src.url, '')
            FROM graph_lines r JOIN entities s ON s.id = r.subject_cid JOIN entities o ON o.id = r.object_cid
            LEFT JOIN approved_sources src ON src.id = r.source_id
            WHERE %s IN (r.subject_cid, r.object_cid) ORDER BY r.origin DESC, r.predicate LIMIT 40""", (eid,)):
        _print_line(*row)
    return 0


CLEAN_ACTOR = "graph-quality"


def clean(conn, dry_run: bool = False) -> int:
    """Bubbles already in the graph that break the rules of quality.py: flag them (their lines leave every view;
    a flag can be lifted), and queue a kind fix for publishers stored as regulators (a merge needs an approver,
    so it goes to the review queue). Code only, $0."""
    pubs = quality.publishers(conn)
    # a flag someone lifted stays lifted: the cleanup never flags that entity again by itself
    rows = conn.execute("""SELECT e.id, e.name, e.kind,
                                  EXISTS (SELECT 1 FROM entity_flags x WHERE x.entity_id = e.id AND x.lifted) AS lifted
                           FROM entities e
                           WHERE e.kind NOT IN ('document', 'event') AND canonical_entity(e.id) = e.id
                             AND NOT EXISTS (SELECT 1 FROM flagged_entities f WHERE f.entity_id = e.id)
                           ORDER BY e.id""").fetchall()
    # what the companies agent already decided about a name counts too (people and places)
    typed = dict(conn.execute("""SELECT entity_id, org_type FROM current_org_types
                                 WHERE org_type IN ('person_or_role', 'place')""").fetchall())
    flags, kind_fixes = [], []
    for eid, name, kind, lifted in rows:
        hit = None if lifted else quality.problem(name, kind, pubs)
        if not hit and not lifted and typed.get(eid) == "person_or_role":
            hit = ("person_or_role", f"'{name}' is a person or a role (company typing), not an organisation")
        if not hit and not lifted and typed.get(eid) == "place" and not ontology.place_of(name):
            # a known country or region is kept; a 'place' that is not one (a stadium) is not an energy entity
            hit = ("not_an_entity", f"'{name}' is a site (company typing), not a country, region or organisation")
        if hit:
            flags.append((eid, name, kind, *hit))
        elif kind == "regulator" and "_" not in name:
            # ("REGULATOR_CREG" is CREG with its kind in the name: the resolver merges it, see resolver.key)
            c = ontology.classify(name, kind, typed.get(eid))
            if c.type not in ("regulator", "eu_institution", "government_body"):
                kind_fixes.append((eid, name, "place" if c.family == "place" else
                                   "tso" if c.type == "tso" else "organisation"))

    by: dict = {}
    for eid, name, kind, flag, reason in flags:
        by.setdefault(flag, []).append(f"{name} ({kind})")
    print(f"FLAGGED, they leave the graph: {len(flags)}")
    for flag, names in by.items():
        print(f"  {flag:15} {len(names):3}  {'; '.join(names)}")
    print(f"\nKIND FIXES, queued for an approver: {len(kind_fixes)}")
    for eid, name, to in kind_fixes:
        print(f"  {name}: regulator -> {to}")
    if dry_run:
        print("\n(dry run: nothing saved)")
        return 0

    with conn.transaction():
        for eid, name, kind, flag, reason in flags:
            conn.execute("INSERT INTO entity_flags (entity_id, flag, actor, reason) VALUES (%s, %s, %s, %s)",
                         (eid, flag, CLEAN_ACTOR, reason))
        for eid, name, to in kind_fixes:
            new = _upsert(conn, ["kind", "name", "created_by"], [to, name, "resolver"])
            a, b = sorted((eid, new))
            conn.execute("""INSERT INTO resolver_proposals (entity_a, entity_b, score, method, evidence, pair_key)
                            VALUES (%s, %s, 1, 'kind', %s, %s) ON CONFLICT (pair_key) DO NOTHING""",
                         (eid, new, f"'{name}' publishes documents but is not a regulator: accept to make it "
                                    f"a{'n' if to[0] in 'aeiou' else ''} {to}", f"{a}:{b}"))
    print(f"\nsaved: {len(flags)} flag(s) by {CLEAN_ACTOR}, {len(kind_fixes)} kind fix(es) in the review queue")
    return 0


def main(argv: list[str]) -> int:
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if argv[:1] == ["build"]:
            limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
            return build(conn, limit, "--code-only" in argv)
        if argv[:1] == ["summary"]:
            return summary(conn)
        if argv[:1] == ["clean"]:
            return clean(conn, "--dry-run" in argv)
        if argv[:1] == ["show"] and len(argv) > 1:
            return show(conn, " ".join(argv[1:]))
        from . import kg
        if argv[:1] == ["classify"]:
            return kg.classify(conn, "--dry-run" in argv)
        if argv[:1] == ["check"]:
            label = argv[argv.index("--label") + 1] if "--label" in argv else None
            return kg.check(conn, label, "--no-save" not in argv)
        if argv[:1] == ["wiki"]:
            return kg.wiki_refresh(conn, "--dry-run" in argv)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
