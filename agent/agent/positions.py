"""Company positions and pre-meeting briefings. Companies only: never people.

  python -m agent positions extract "smartEn" [--limit 8] [--mentions]
  python -m agent positions show "smartEn" [--topic flexibility]
  python -m agent positions brief "smartEn" --topic "aFRR" --as ana
  python -m agent positions extract all --mentions       (daily: own pages + CREG/ACER/EC documents naming them)
  python -m agent positions topics "Elia"                 positions grouped by topic, with stance changes
  python -m agent positions timeline "Elia"               everything dated about the company, oldest first
  python -m agent positions consultations [--estimate]    CREG / ACER consultation pages: respondents (code),
                                                          the regulator's proposal (1 call per page), others acting

extract: reads the documents of the company's approved sources (and with --mentions, approved CREG/ACER
documents that name it), and asks the small model for the company's positions: topic, stance, one plain
statement, and an exact quote. Then:
  1. code: the quote must really be in the text (stops made-up quotes)
  2. verifier (gpt-5-mini): does the text support "company <stance> <topic>: statement"?
Only supported positions are visible (approved_positions). Document parts already read are never paid twice.

brief: a pre-meeting page per company + meeting topic, built mostly by code from verified material:
who they are, latest positions on the topic, recent news / fines / consultation answers, how their view changed
over time, and questions worth asking. Only the last two use the model, and they are checked like a digest.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import uuid
from decimal import Decimal

import litellm

from . import citations, evidence, llm, verify

STANCES = ("supports", "opposes", "asks_for", "concerned", "neutral")
SAFETY_USD = Decimal("0.02")
PERSON = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|CEO|CFO|chair(?:man|woman)?|director|head of|secretary[- ]general|"
                    r"president)\b", re.I)

KINDS = ("position", "statement", "consultation_response", "proposal")

PROMPT = """You read ONE text published by or about the organisation "{company}" (energy market).
List what "{company}" ITSELF wants, supports, opposes, proposes or worries about. Return JSON only:
{{"positions":[{{"topic_key":"one key from the TOPICS list below",
"topic":"2-4 words, e.g. aFRR, demand-side flexibility, network tariffs, cybersecurity",
"kind":"position|statement|consultation_response|proposal",
"stance":"supports|opposes|asks_for|concerned|neutral",
"statement":"one plain sentence starting with {company}, e.g. {company} asks for ...",
"quote":"8-30 words copied EXACTLY from the text that shows this is the view of {company}"}}]}}
TOPICS (key: meaning):
{topics}
kind: consultation_response = its answer to a consultation; proposal = something it formally proposed or
submitted (e.g. a TSO proposal to the regulator); statement = a public statement; position = any other view.
Rules: at most 4 items. Only views of {company} itself, not of regulators or others. If {company} is not the
publisher, look for sentences where {company} is the one acting: "{company} proposes / had proposed / submitted /
requests / argues / considers / objects ...". The quote must contain the name {company} and that verb.
A regulator's own finding, study or decision ABOUT {company} is NOT {company}'s view: leave it out.
Never write a quote that says what {company} did NOT say; if there is nothing, return an empty list.
Always name the organisation, never a person: if a person speaks for it, write "{company}".
Job ads, event notices and housekeeping are not positions. Nothing found: {{"positions":[]}}."""
MENTION_PUBLISHERS = ("CREG", "ACER", "European Commission", "CWaPE", "EU DSO Entity", "Energy Storage Europe", "WindEurope", "smartEn", "Coreso",
                      "Energy Monitor", "Clean Energy Wire", "pv magazine", "pv magazine Deutschland",
                      "pv magazine France", "electrive", "JRC")   # trade press reports positions: own_source false

# In someone else's document, a company's own view shows as the company DOING something with words.
ACTS = (r"(?:had |has |have |also |further |then |now )?"            # verbs only: "the Eustream proposal" is not
        r"(?:propos(?:es|ed|e|ing)|submit(?:s|ted|ting)?|request(?:s|ed)|argu(?:es|ed|e)|consider(?:s|ed)|"
        r"object(?:s|ed)|ask(?:s|ed)|suggest(?:s|ed)|recommend(?:s|ed)|call(?:s|ed)|support(?:s|ed)|"
        r"oppos(?:es|ed|e)|insist(?:s|ed)|claim(?:s|ed)|contest(?:s|ed)|disput(?:es|ed)|stress(?:es|ed)|"
        r"plan(?:s|ned)|intend(?:s|ed)|want(?:s|ed)|appeal(?:s|ed)|appli(?:es|ed)|express(?:es|ed)|"
        r"respond(?:s|ed)|comment(?:s|ed)|declar(?:es|ed)|announc(?:es|ed)|warn(?:s|ed))")


def acting_sentences(text: str, pat: re.Pattern | None, max_words: int = 60) -> list[str]:
    """Sentences where the company is the subject of a 'saying / wanting' verb ("Eustream proposes to use ...").
    Exact text from the document, so the quote is real by construction."""
    if not pat:
        return []
    out = []
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z(\"'])", text or ""):
        s = " ".join(s.split())
        for m in pat.finditer(s):
            if re.match(r"\s*(?:\([^)]*\)\s*)?(?:,[^,]{0,60},\s*)?" + ACTS + r"\b", s[m.end():]):
                out.append(" ".join(s.split()[:max_words]))
                break
    return list(dict.fromkeys(out))[:6]


LABEL = """Each numbered sentence below is from a document that names "{company}" (energy market).
For each sentence that shows a view or act of {company} ITSELF (it proposes, requests, argues, objects,
supports ...), return one item; skip the others. JSON only:
{{"positions":[{{"i":1,"topic_key":"one key from TOPICS","topic":"2-4 words",
"kind":"position|statement|consultation_response|proposal",
"stance":"supports|opposes|asks_for|concerned|neutral",
"statement":"one plain sentence starting with {company}, saying only what the sentence says"}}]}}
TOPICS (key: meaning):
{topics}
kind: proposal = something it formally proposed or submitted; consultation_response = its answer to a
consultation; statement = a public statement; position = any other view. Never name a person.
None fits: {{"positions":[]}}."""

MEETING = """You help someone prepare a meeting with {company} about "{topic}".
Below are VERIFIED items about {company}. Write two sections, plain words, short sentences:
CHANGE: 1-2 sentences on how {company}'s view on the topic developed over time (only if the items show dates
that allow it; otherwise say the record is too short to tell). Cite items like [doc:123].
QUESTIONS: 3 questions worth asking {company} in the meeting, each tied to an item and cited [doc:123].
Use ONLY the items. Never name people. Format:
CHANGE:
- ...
QUESTIONS:
- ...
ITEMS:
{items}"""


def _company(conn, name: str):
    return conn.execute("""SELECT id, name, description, country, org_type FROM companies WHERE lower(name) = lower(%s)
                           UNION ALL
                           SELECT c.id, c.name, c.description, c.country, c.org_type FROM entity_aliases a
                           JOIN companies c ON c.id = canonical_entity(a.entity_id)
                           WHERE lower(a.alias) = lower(%s) LIMIT 1""", (name, name)).fetchone()


def names_of(conn, cid: int) -> list[str]:
    """Every name the graph knows for this company (its bubble, merged bubbles, aliases), linked by the resolver."""
    names = {n for (n,) in conn.execute("""
        SELECT name FROM entities WHERE canonical_entity(id) = %s
        UNION SELECT alias FROM entity_aliases WHERE canonical_entity(entity_id) = %s""", (cid, cid))}
    return sorted({n for n in names if n and len(n) >= 3}, key=len, reverse=True)


def name_pattern(names: list[str]) -> re.Pattern | None:
    """One pattern for all names. ALL-CAPS short names (APG, AEGIS) must match in capitals; others any case."""
    parts = []
    for n in names:
        p = re.escape(n)
        parts.append(p if n.isupper() and " " not in n else f"(?i:{p})")
    return re.compile(r"(?<![\w-])(?:" + "|".join(parts) + r")(?![\w-])") if parts else None


def _chunks(conn, cid: int, name: str, mentions: bool):
    rows = conn.execute("""
        SELECT ch.id, s.id, s.publisher, s.title, s.published_at, ch.text
        FROM current_company_sources l JOIN approved_sources s ON s.registry_id = l.registry_id
        JOIN approved_chunks ch ON ch.source_id = s.id
        WHERE l.company_id = %s ORDER BY s.published_at DESC NULLS LAST, ch.chunk_index""", (cid,)).fetchall()
    if mentions:
        pat = name_pattern(names_of(conn, cid))
        own = {r[0] for r in rows}
        rows += [r for r in conn.execute("""
            SELECT ch.id, s.id, s.publisher, s.title, s.published_at, ch.text
            FROM approved_chunks ch JOIN approved_sources s ON s.id = ch.source_id
            WHERE s.publisher = ANY(%s) AND lower(s.publisher) <> lower(%s)
            ORDER BY s.published_at DESC NULLS LAST, ch.chunk_index""", (list(MENTION_PUBLISHERS), name)).fetchall()
                 if r[0] not in own and pat and pat.search(r[5] or "")]
    return rows


def _topics(conn) -> dict[str, str]:
    return dict(conn.execute("SELECT key, name || ': ' || description FROM topics ORDER BY key").fetchall())


def _done(conn) -> set[str]:
    return {r[0] for r in conn.execute(
        "SELECT question FROM llm_usage WHERE question LIKE 'positions %%'")}


def extract(conn, name: str, limit: int = 8, mentions: bool = False, source_ids: set | None = None,
            quiet: bool = False) -> int:
    from .__main__ import log, spent_today
    c = _company(conn, name)
    if not c:
        print(f"no tracked company '{name}' (see: agent companies list)")
        return 1
    cid, cname = c[0], c[1]
    done = _done(conn)
    todo = [ch for ch in _chunks(conn, cid, cname, mentions)
            if f"positions v4 {cid} chunk {ch[0]}" not in done and (source_ids is None or ch[1] in source_ids)][:limit]
    if quiet and not todo:
        return 0
    print(f"{cname}: {len(todo)} new document parts to read")
    run_id = uuid.uuid4()
    topics = _topics(conn)
    tlist = "\n".join(f"{k}: {v}" for k, v in topics.items())
    pat = name_pattern(names_of(conn, cid))
    own_chunks = {r[0] for r in _chunks(conn, cid, cname, False)}       # parts of the company's own pages
    tot = {"no_sentence": 0, "proposed": 0, "quote_not_found": 0, "person": 0, "bad_topic": 0, "not_named": 0, "supported": 0,
           "rejected": 0, "cost": 0.0}
    for ch in todo:
        if spent_today(conn) >= llm.DAILY_BUDGET - SAFETY_USD:
            print(f"STOPPED: daily budget nearly used (${spent_today(conn):.4f} of ${llm.DAILY_BUDGET}). "
                  "Run again tomorrow; done parts are skipped.")
            return 3
        chid, sid, publisher, title, published, text = ch
        header = f"PUBLISHER: {publisher}\nTITLE: {title}" + (f"\nPUBLISHED: {published:%Y-%m-%d}" if published else "")
        own = publisher.lower() == cname.lower() or chid in own_chunks
        if own:     # the company's own page: the model reads it and copies the quote (checked below)
            system, user = PROMPT.format(company=cname, topics=tlist), f"{header}\nTEXT:\n{text[:3000]}"
        else:       # someone else's document: code picks the sentences where the company is the one acting
            picked = acting_sentences(text, pat)
            if not picked:
                tot["no_sentence"] += 1
                continue                        # no model call, $0
            system = LABEL.format(company=cname, topics=tlist)
            user = f"{header}\nSENTENCES:\n" + "\n".join(f"{i}. {s_}" for i, s_ in enumerate(picked, 1))
        resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=1500, reasoning_effort="minimal",
                                  response_format={"type": "json_object"},
                                  messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
        log(conn, run_id, 1, f"positions v4 {cid} chunk {chid}", u)
        tot["cost"] += float(u.cost)
        try:
            found = json.loads(resp.choices[0].message.content or "{}").get("positions") or []
        except (json.JSONDecodeError, AttributeError):
            found = []
        if not own:                             # the quote is the code-picked sentence, never the model's copy
            found = [dict(p, quote=picked[int(p["i"]) - 1]) for p in found if isinstance(p, dict)
                     and str(p.get("i", "")).isdigit() and 1 <= int(p["i"]) <= len(picked)]
        hay = citations._norm(f"{title} {text}")
        cands, sents = [], []
        for p in found[:4]:
            if not isinstance(p, dict) or p.get("stance") not in STANCES:
                continue
            tot["proposed"] += 1
            topic = str(p.get("topic", "")).strip()[:60]
            tkey = str(p.get("topic_key", "")).strip().lower()
            kind = p.get("kind") if p.get("kind") in KINDS else "position"
            stmt, quote = str(p.get("statement", "")).strip()[:300], str(p.get("quote", "")).strip()[:500]
            key = f"p4:{cid}:{chid}:{tkey}:{citations._norm(topic)}:{p['stance']}"
            row = dict(company_id=cid, topic=topic or topics.get(tkey, tkey), stance=p["stance"], statement=stmt,
                       quote=quote, source_id=sid, chunk_id=chid, published_at=published, extractor_model=llm.MODEL,
                       run_id=run_id, dedup_key=key, topic_key=tkey if tkey in topics else None, kind=kind)
            if PERSON.search(stmt):         # companies only: a statement about a person is not kept
                tot["person"] += 1
                continue
            if tkey not in topics:          # the topic must come from the Topics table
                tot["bad_topic"] += 1
                continue
            if len(quote.split()) < 5 or citations._norm(quote) not in hay:
                tot["quote_not_found"] += 1
                _store(conn, row, "quote_not_found", "the quote is not in the document text", None)
                continue
            if not own and not (pat and pat.search(quote)):
                # reported by someone else: the quote itself must name the company, or it may be anyone's view
                tot["not_named"] += 1
                _store(conn, row, "unsupported", f"the quote does not name {cname} (reported by {publisher})", None)
                continue
            cands.append(row)
            who = cname if own else f"{cname} (as reported by {publisher})"
            stance = "" if p["stance"] == "neutral" else f' {p["stance"].replace("_", " ")}'
            sents.append(f'{who}{stance} ({kind.replace("_", " ")} on {topics[tkey].split(":")[0]}): {stmt} '
                         f'Quote: "{quote}"')
        if cands:
            v = verify.judge(conn, sents, None, kind="position", ref=f"positions {cid} chunk {chid}",
                             shared_evidence=f"{header}\nTEXT:\n{text[:3000]}")
            tot["cost"] += v["cost_usd"]
            for row, vd in zip(cands, v["verdicts"]):
                verdict = {"supported": "supported", "partly": "partially_supported"}.get(vd["verdict"], "unsupported")
                new = _store(conn, row, verdict, vd["reason"], v["model"])
                tot["supported" if verdict == "supported" else "rejected"] += new
        print(f"  chunk {chid} ({publisher}, {published:%Y-%m-%d}): {len(found)} found" if published else
              f"  chunk {chid} ({publisher}): {len(found)} found")
    print("TOTAL:", json.dumps({k: round(v, 5) if isinstance(v, float) else v for k, v in tot.items()}))
    return 0


def _store(conn, row: dict, verdict: str, reason: str, vmodel) -> bool:
    with conn.transaction():
        r = conn.execute("""INSERT INTO positions (company_id, topic, stance, statement, quote, source_id, chunk_id,
                                published_at, verdict, verdict_reason, extractor_model, verifier_model, run_id, dedup_key,
                                topic_key, kind)
                            VALUES (%(company_id)s, %(topic)s, %(stance)s, %(statement)s, %(quote)s, %(source_id)s,
                                    %(chunk_id)s, %(published_at)s, %(verdict)s, %(reason)s, %(extractor_model)s,
                                    %(vmodel)s, %(run_id)s, %(dedup_key)s, %(topic_key)s, %(kind)s)
                            ON CONFLICT (dedup_key) DO NOTHING RETURNING id""",
                         {**row, "verdict": verdict, "reason": (reason or "")[:300], "vmodel": vmodel}).fetchone()
    return bool(r)


# ---------------------------------------------------------------- public consultations (CREG, ACER)
# Three passes over the approved consultation pages, cheapest first:
#   1. respondents, by code ($0): the page's own list of who answered ("Commentaires reçus (6) | Elia | Febeg ...").
#      Stored as participation only; the answers are separate files we do not collect, so no stance is inferred.
#   2. the regulator's own proposal: ONE model call per page version (not per chunk; the 'Latest News' sidebar that
#      ACER repeats on every page is cut first), then the usual quote check + verifier. Cached by page version.
#   3. other organisations acting in the text ("Elia proposes ..."): the existing mention path, code picks the
#      sentences, the model only labels them; pages without such a sentence cost nothing.

RESP_HEAD = re.compile(r"(?:See the responses received|Responses received|Commentaires re[çc]us(?:\s*\(\d+\))?|"
                       r"R[ée]ponses re[çc]ues|Ontvangen reacties|Reacties ontvangen)[ \t]*:?[ \t]*", re.I)
RESP_STOP = re.compile(r"^(?:next steps|[ée]tapes suivantes|volgende stappen|rapport de consultation|consultation "
                       r"report|↓|latest news|privacy|see the evaluation|evaluation of|share|d[ée]cision|download|"
                       r"r[ée]ponses|des r[ée]pondants|final version)", re.I)
SIDEBAR = re.compile(r"\n\s*(?:↓\s*)?Latest News\b.*", re.S)
CONSULT_PROMPT_NOTE = ("\nThis is a public consultation page of the regulator {company}: its proposal or draft decision "
                       "is its position (kind: proposal). The page may be in French or Dutch; write the statement in "
                       "English, copy the quote in the page's language.")


def respondents_in(text: str) -> list[tuple[str, str]]:
    """[(name, quote)] from a consultation page's own respondents list. Pure, $0.
    The quote is the list as printed (header + names), so anyone can find it on the page."""
    out: list[tuple[str, str]] = []
    for m in RESP_HEAD.finditer(text or ""):
        rest = text[m.end():]
        first, _, after = rest.partition("\n")
        names: list[str] = []
        if first.strip():                               # inline: "Réponses reçues : FEBELIEC et VREG"
            if RESP_STOP.match(first.strip()) or len(first.split()) > 12:
                continue
            names = [n.strip(" .;") for n in re.split(r",|;|\bet\b|\band\b|\ben\b", first) if n.strip(" .;")]
            lines = [first]
        else:                                           # one name per line until the next section
            lines = []
            for line in after.split("\n"):
                s = line.strip()
                if not s:
                    if names:
                        break
                    continue
                if RESP_STOP.match(s) or len(s) > 60 or len(s.split()) > 6 or s.endswith("."):
                    break
                lines.append(s)
                if not s.startswith("("):               # "(Additional information)" is a link label, not a name
                    names.append(s)
        names = [n for n in names if 2 <= len(n) <= 60 and not re.fullmatch(r"[\d\W]+", n)
                 and (n[0].isupper() or n[0].isdigit())]           # "lors de la consultation ..." is not a name
        if names:
            quote = (m.group(0).strip() + " " + " | ".join(lines)).strip()[:500]
            out += [(n, quote) for n in names]
    return list(dict.fromkeys(out))


def _page_text(raw: str) -> str:
    return SIDEBAR.sub("", raw or "")[:3500]


def _consult_pages(conn):
    return conn.execute("""
        SELECT c.id, c.publisher, c.code, c.title, c.source_id, s.raw_text, coalesce(s.published_at, c.opened_at)
        FROM approved_consultations c JOIN approved_sources s ON s.id = c.source_id
        ORDER BY c.deadline DESC NULLS LAST""").fetchall()


def consultation_estimate(conn) -> dict:
    """What pass 2 would cost before anything runs: pages not yet read, tokens and dollars (upper bound)."""
    done = _done(conn)
    todo = [p for p in _consult_pages(conn) if f"positions consult v1 {p[4]}" not in done]
    sys_tokens = (len(PROMPT) + 1200) // 4                      # prompt + the Topics list
    tin = sum(sys_tokens + len(_page_text(p[5])) // 3 for p in todo)
    tout = 450 * len(todo)
    vin, vout = int(tin * 0.9), 250 * len(todo)                 # the verifier reads the page again, answers short
    usd = (Decimal(tin) * llm.PRICE_IN + Decimal(tout) * llm.PRICE_OUT
           + Decimal(vin) * verify.PRICE_IN + Decimal(vout) * verify.PRICE_OUT) / Decimal(1_000_000)
    pages = _consult_pages(conn)
    return {"pages_total": len(pages), "pages_to_read": len(todo), "already_read": len(pages) - len(todo),
            "tokens_in": tin + vin, "tokens_out": tout + vout, "usd_upper_bound": float(round(usd, 4)),
            "models": [llm.MODEL, verify.MODEL]}


def consultations(conn, limit: int = 200, estimate_only: bool = False) -> int:
    from .__main__ import log, spent_today
    est = consultation_estimate(conn)
    print("ESTIMATE:", json.dumps(est))
    if estimate_only:
        return 0
    # 1. respondents (code)
    comp_names: dict[str, int] = {}
    for cid, in conn.execute("SELECT id FROM companies"):
        for n in names_of(conn, cid):
            comp_names.setdefault(n.lower(), cid)
    new_resp = 0
    for cons_id, publisher, code, title, sid, raw, _ in _consult_pages(conn):
        for name, quote in respondents_in(raw):
            r = conn.execute("""INSERT INTO consultation_respondents (consultation_id, source_id, name, company_id, quote)
                                VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id""",
                             (cons_id, sid, name, comp_names.get(name.lower()), quote)).fetchone()
            new_resp += bool(r)
    print(f"respondents: {new_resp} new rows (code, $0)")
    # 2. the regulator's own proposal, one call per page version
    done = _done(conn)
    topics = _topics(conn)
    tlist = "\n".join(f"{k}: {v}" for k, v in topics.items())
    run_id = uuid.uuid4()
    tot = {"pages": 0, "proposed": 0, "quote_not_found": 0, "bad_topic": 0, "supported": 0, "rejected": 0, "cost": 0.0}
    for cons_id, publisher, code, title, sid, raw, published in _consult_pages(conn):
        q = f"positions consult v1 {sid}"
        if q in done or tot["pages"] >= limit:
            continue
        reg = _company(conn, publisher)
        if not reg:
            continue
        if spent_today(conn) >= llm.DAILY_BUDGET - SAFETY_USD:
            print(f"STOPPED: daily budget nearly used (${spent_today(conn):.4f} of ${llm.DAILY_BUDGET}).")
            break
        cid, cname = reg[0], reg[1]
        text = _page_text(raw)
        header = f"PUBLISHER: {publisher}\nTITLE: {title}" + (f"\nPUBLISHED: {published:%Y-%m-%d}" if published else "")
        resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=1500, reasoning_effort="minimal",
                                  response_format={"type": "json_object"},
                                  messages=[{"role": "system", "content": PROMPT.format(company=cname, topics=tlist)
                                             + CONSULT_PROMPT_NOTE.format(company=cname)},
                                            {"role": "user", "content": f"{header}\nTEXT:\n{text}"}])
        u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
        log(conn, run_id, 1, q, u)
        tot["pages"] += 1
        tot["cost"] += float(u.cost)
        try:
            found = json.loads(resp.choices[0].message.content or "{}").get("positions") or []
        except (json.JSONDecodeError, AttributeError):
            found = []
        chunks = conn.execute("SELECT id, text FROM approved_chunks WHERE source_id = %s ORDER BY chunk_index",
                              (sid,)).fetchall()
        hay = citations._norm(f"{title} {text}")
        cands, sents = [], []
        for p in found[:4]:
            if not isinstance(p, dict) or p.get("stance") not in STANCES:
                continue
            tot["proposed"] += 1
            tkey = str(p.get("topic_key", "")).strip().lower()
            topic = str(p.get("topic", "")).strip()[:60]
            stmt, quote = str(p.get("statement", "")).strip()[:300], str(p.get("quote", "")).strip()[:500]
            nq = citations._norm(quote)
            chid = next((ch[0] for ch in chunks if nq and nq in citations._norm(ch[1])), None)
            row = dict(company_id=cid, topic=topic or topics.get(tkey, tkey), stance=p["stance"], statement=stmt,
                       quote=quote, source_id=sid, chunk_id=chid, published_at=published, extractor_model=llm.MODEL,
                       run_id=run_id, dedup_key=f"p4c:{cid}:{sid}:{tkey}:{citations._norm(topic)}:{p['stance']}",
                       topic_key=tkey if tkey in topics else None,
                       kind=p.get("kind") if p.get("kind") in KINDS else "proposal")
            if tkey not in topics or PERSON.search(stmt):
                tot["bad_topic"] += 1
                continue
            if len(quote.split()) < 5 or nq not in hay:
                tot["quote_not_found"] += 1
                _store(conn, row, "quote_not_found", "the quote is not in the page text", None)
                continue
            cands.append(row)
            stance = "" if p["stance"] == "neutral" else f' {p["stance"].replace("_", " ")}'
            sents.append(f'{cname}{stance} (proposal on {topics[tkey].split(":")[0]}): {stmt} Quote: "{quote}"')
        if cands:
            v = verify.judge(conn, sents, None, kind="position", ref=f"positions consult {sid}",
                             shared_evidence=f"{header}\nTEXT:\n{text}")
            tot["cost"] += v["cost_usd"]
            for row, vd in zip(cands, v["verdicts"]):
                verdict = {"supported": "supported", "partly": "partially_supported"}.get(vd["verdict"], "unsupported")
                tot["supported" if verdict == "supported" else "rejected"] += _store(conn, row, verdict, vd["reason"],
                                                                                     v["model"])
    print("REGULATOR PAGES:", json.dumps({k: round(v, 5) if isinstance(v, float) else v for k, v in tot.items()}))
    # 3. other organisations acting in consultation text: code picks sentences, model labels only those
    sids = {p[4] for p in _consult_pages(conn)}
    for (name,) in conn.execute("SELECT name FROM companies ORDER BY name").fetchall():
        if name.upper() in ("CREG", "ACER"):
            continue
        extract(conn, name, limit=500, mentions=True, source_ids=sids, quiet=True)
    return 0


POS_KEYS = ("id", "topic", "stance", "statement", "quote", "publisher", "title", "url", "published_at",
            "learned_at", "chunk_id", "verdict_reason", "topic_key", "topic_name", "kind", "own_source", "source_id")


def positions(conn, cid: int, topic: str | None = None) -> list[dict]:
    rows = [dict(zip(POS_KEYS, r)) for r in conn.execute(f"""
        SELECT {', '.join(POS_KEYS)} FROM approved_company_positions WHERE company_id = %s
        ORDER BY published_at DESC NULLS LAST, id DESC""", (cid,))]
    if topic and any(r["topic_key"] == topic for r in rows):           # a Topics key: exact
        return [r for r in rows if r["topic_key"] == topic]
    if topic:
        words = [w for w in re.findall(r"\w{3,}", topic.lower())]
        rows = [r for r in rows if any(w in f"{r['topic']} {r['statement']} {r['quote']}".lower() for w in words)] \
            or rows        # nothing on that topic: show everything, the page says so
    return rows


def by_topic(conn, cid: int) -> list[dict]:
    """Verified positions grouped by Topics key, each group newest first, with the latest stance and whether
    the stance changed over time (oldest -> newest)."""
    groups: dict = {}
    for p in positions(conn, cid):
        groups.setdefault(p["topic_key"] or "unsorted", []).append(p)
    out = []
    for key, rows in groups.items():
        dated = sorted((r for r in rows if r["published_at"]), key=lambda r: (r["published_at"], r["id"]))
        # the same rule as the detector's position_change: 'neutral' is no stance; one day is one moment
        path, changes, last = [], 0, None
        for r in dated:
            if r["stance"] == "neutral":
                continue
            if last and r["stance"] != last["stance"] and r["published_at"].date() != last["published_at"].date():
                changes += 1
            if not path or path[-1]["stance"] != r["stance"]:
                path.append({"stance": r["stance"], "from": r["published_at"].date(), "position_id": r["id"]})
            last = r
        out.append({"topic_key": key, "topic": rows[0]["topic_name"] or key, "count": len(rows),
                    "latest_stance": next((r["stance"] for r in rows if r["stance"] != "neutral"), rows[0]["stance"]),
                    "latest_at": rows[0]["published_at"], "stance_path": path, "changed": changes > 0,
                    "positions": rows})
    return sorted(out, key=lambda g: (g["latest_at"] is None, -(g["latest_at"].timestamp() if g["latest_at"] else 0)))


def timeline(conn, cid: int, start: str | None = None, end: str | None = None) -> list[dict]:
    """Everything dated about one company, oldest first: its verified positions and statements, verified graph
    facts (fines, decisions, consultations ... with it as a party), and alerts about it. Each item has its source."""
    items = [{"date": p["published_at"].date() if p["published_at"] else None, "type": p["kind"],
              "topic_key": p["topic_key"], "stance": p["stance"], "text": p["statement"], "quote": p["quote"],
              "publisher": p["publisher"], "title": p["title"], "url": p["url"], "chunk_id": p["chunk_id"],
              "own_source": p["own_source"], "learned_at": p["learned_at"], "ref": f"position:{p['id']}"}
             for p in positions(conn, cid)]
    for r in conn.execute("""
        SELECT g.id, coalesce(g.published_at, s.published_at)::date, sub.name, g.predicate, obj.name, g.quote,
               s.publisher, s.title, s.url, g.chunk_id, g.learned_at
        FROM graph_lines g JOIN entities sub ON sub.id = g.subject_cid JOIN entities obj ON obj.id = g.object_cid
        JOIN approved_sources s ON s.id = g.source_id
        WHERE %s IN (g.subject_cid, g.object_cid) AND g.verdict = 'supported'
          AND g.predicate NOT IN ('mentions', 'about_product') AND sub.kind <> 'document' AND obj.kind <> 'document'
        """, (cid,)):
        items.append({"date": r[1], "type": "fact", "topic_key": None, "stance": None,
                      "text": f"{r[2]} {r[3].replace('_', ' ')} {r[4]}", "quote": r[5], "publisher": r[6],
                      "title": r[7], "url": r[8], "chunk_id": r[9], "own_source": False, "learned_at": r[10],
                      "ref": f"line:{r[0]}"})
    for r in conn.execute("""
        SELECT id, happened_from::date, rule, severity, summary FROM approved_changes
        WHERE rule IN ('position_change', 'company_statement') AND (baseline->>'company_id')::bigint = %s""", (cid,)):
        items.append({"date": r[1], "type": "alert", "topic_key": None, "stance": None, "text": r[4], "quote": None,
                      "publisher": None, "title": f"{r[2]} ({r[3]})", "url": None, "chunk_id": None,
                      "own_source": False, "learned_at": None, "ref": f"change:{r[0]}"})
    try:                                        # outages of this company's units (Outages agent, migration 34)
        for r in conn.execute("""
            SELECT id, starts_at::date, asset_name, unavailable_mw, planned, starts_at, ends_at, state, publisher, url,
                   learned_at, version
            FROM current_outages WHERE company_id = %s""", (cid,)):
            mw = f"{float(r[3]):,.0f} MW unavailable" if r[3] is not None else "unavailable"
            items.append({"date": r[1], "type": "outage", "topic_key": "outages", "stance": None,
                          "text": f"{'Planned' if r[4] else 'Forced'} outage of {r[2]}: {mw}, {r[5]:%d %b %Y %H:%M} to "
                                  + (f"{r[6]:%d %b %Y %H:%M} UTC" if r[6] else "open end")
                                  + (" (cancelled)" if r[7] == "cancelled" else f" (version {r[11]})"),
                          "quote": None, "publisher": r[8], "title": "outage message", "url": r[9], "chunk_id": None,
                          "own_source": False, "learned_at": r[10], "ref": f"outage:{r[0]}"})
    except Exception:
        conn.rollback()
    lo = dt.date.fromisoformat(start) if start else dt.date.min
    hi = dt.date.fromisoformat(end) if end else dt.date.max
    items = [i for i in items if i["date"] is None or lo <= i["date"] <= hi]
    seen, out = set(), []
    for i in sorted(items, key=lambda i: (i["date"] or dt.date.max, i["ref"])):
        k = (i["date"], i["text"], i["url"])
        if k not in seen:                       # the same fact read in two parts of one document: once
            seen.add(k)
            out.append(i)
    return out


# ---------------------------------------------------------------- pre-meeting briefing

def _q(s: str, n: int = 25) -> str:
    w = s.split()
    return " ".join(w[:n]) + (" …" if len(w) > n else "")


def brief(conn, owner: str, name: str, topic: str | None) -> dict:
    from . import companies
    from .__main__ import log, spent_today
    c = _company(conn, name)
    if not c:
        raise LookupError(f"no tracked company '{name}'")
    cid, cname, desc, country, otype = c
    prof = companies.profile(conn, cid)
    pos_all = positions(conn, cid)
    pos = positions(conn, cid, topic)
    sents: list[dict] = []          # {"text", "section", "verdict", "reason"}

    def add(section, text, verdict="supported", reason="verified when it was stored"):
        sents.append({"section": section, "text": text, "verdict": verdict, "reason": reason})

    who = f"{cname}: {otype.replace('_', ' ')}" + (f", {country}" if country else "")
    if desc:
        who += f". {desc}"
    add("Who they are", who + (f". Also known as: {', '.join(prof['other_names'][:4])}" if prof["other_names"] else ""),
        "by_code", "from the company record")
    srcs = conn.execute("""SELECT kind, start_url FROM company_source_links
                           WHERE company_id = %s AND status = 'approved'""", (cid,)).fetchall()
    if srcs:
        add("Who they are", "We follow its own pages: " + "; ".join(f"{k} ({u})" for k, u in srcs), "by_code",
            "approved company sources")

    sec = f"Latest positions on {topic}" if topic else "Latest positions"
    if topic and pos is pos_all and pos_all:
        add(sec, f"No verified position on \"{topic}\" yet; these are its latest positions on other topics.",
            "by_code", "no matching topic")
    for p in pos[:5]:
        when = f"{p['published_at']:%d %b %Y}" if p["published_at"] else "undated"
        add(sec, f"{p['statement']} ({p['stance'].replace('_', ' ')}, {when}): \"{_q(p['quote'])}\" [doc:{p['chunk_id']}]",
            "supported", p["verdict_reason"])
    if not pos:
        add(sec, "No verified positions yet: add its press or position pages, or wait for the next collection.",
            "by_code", "nothing collected yet")

    news, seen_ev = [], set()
    for l in prof["lines"]:
        ev = (l["subject"], l["predicate"], l["object"], l.get("title"))
        if l["predicate"] in ("fines", "decides_on", "approves", "consults_on", "applies_to") and l["chunk_id"] \
                and ev not in seen_ev:
            seen_ev.add(ev)         # one line per event, however many parts of the document repeat it
            when = f"{l['published']:%d %b %Y}" if l.get("published") else ""
            news.append(f"{l['subject']} {l['predicate'].replace('_', ' ')} {l['object']}"
                        + (f", {when}" if when else "") + f": \"{_q(l['quote'], 25)}\" [doc:{l['chunk_id']}]")
    for t in news[:4]:
        add("Recent news, fines and consultations", t, "supported", "verified graph line")
    alerts = [a for a in prof["alerts"] if a["severity"] in ("major", "notable")
              and not a["summary"].startswith("Duplicate of") and a["rule"] != "graph_fact"]   # graph facts: above
    for a in alerts[:3]:
        add("Recent news, fines and consultations",
            f"Alert ({a['severity']}, {a['happened_from']:%d %b %Y}): {_q(a['summary'], 30)}", "by_code",
            f"change {a['id']}")
    if not news and not alerts:
        add("Recent news, fines and consultations", "Nothing verified in the last collections.", "by_code", "empty")

    # The model only writes CHANGE + QUESTIONS, from the verified items above; then the verifier checks them.
    cost, dropped = 0.0, []
    items = [s["text"] for s in sents if "[doc:" in s["text"]]
    if items and spent_today(conn) < llm.DAILY_BUDGET - SAFETY_USD:
        run_id = uuid.uuid4()
        resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=1200, reasoning_effort="minimal",
                                  messages=[{"role": "user", "content": MEETING.format(
                                      company=cname, topic=topic or "their current positions",
                                      items="\n".join(f"- {i}" for i in items))}])
        u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
        log(conn, run_id, 1, f"meeting brief {cid}", u)
        cost += float(u.cost)
        text = resp.choices[0].message.content or ""
        gen, labels = [], []
        part = None
        for line in text.splitlines():
            line = line.strip()
            if line.upper().startswith("CHANGE"):
                part = "How their view changed"
            elif line.upper().startswith("QUESTIONS"):
                part = "Questions worth asking"
            elif part and line.startswith(("-", "•")) and len(line) > 12:
                if PERSON.search(line) or not citations.CITE.search(line):
                    dropped.append({"text": line.lstrip("-• "), "removed_by": "code",
                                    "reason": "no citation" if not PERSON.search(line) else "names a person"})
                    continue
                gen.append(line.lstrip("-• ").strip())
                labels.append(part)
        # Questions are not facts: they only need a cited item (code check above). CHANGE sentences are claims
        # about the record, so the verifier checks them.
        for q, lab in zip(gen, labels):
            if lab == "Questions worth asking":
                add(lab, q, "question", "a question to ask, based on the cited source (not a fact)")
        claims = [(q, lab) for q, lab in zip(gen, labels) if lab != "Questions worth asking"]
        if claims:
            v = verify.judge(conn, [q for q, _ in claims], None, kind="meeting", ref=f"meeting {cid}",
                             shared_evidence="\n".join(items), labels=["interpretation"] * len(claims))
            cost += v["cost_usd"]
            for (q, lab), vd in zip(claims, v["verdicts"]):
                if vd["verdict"] in ("supported", "partly"):
                    add(lab, q, vd["verdict"], vd["reason"])
                else:
                    dropped.append({"text": q, "removed_by": "verifier", "reason": vd["reason"]})

    if not any(s["section"] == "How their view changed" for s in sents):
        dated = sorted({p["published_at"].date() for p in pos if p["published_at"]})
        add("How their view changed", f"Too early to tell: {len(dated)} dated position(s) on record"
            + (f", from {dated[0]:%d %b %Y} to {dated[-1]:%d %b %Y}." if len(dated) > 1 else "."), "by_code", "count")

    # Render with clickable sources (same structure as answers and digests).
    order = ["Who they are", sec, "Recent news, fines and consultations", "How their view changed",
             "Questions worth asking"]
    built = evidence.build(conn, [s["text"] for s in sents],
                           {s["text"]: {"verdict": "partly" if s["verdict"] == "partly" else "supported",
                                        "reason": s["reason"]} for s in sents
                            if s["verdict"] not in ("by_code", "question")},
                           verify.MODEL, [s["section"] for s in sents])
    for b, s in zip(built, sents):
        b["citations"] = list({c["url"]: c for c in b["citations"]}.values())   # one chip per document
        b["kind"] = {"by_code": "record", "question": "question"}.get(s["verdict"], "verified")
    md = [f"# Before your meeting with {cname}" + (f": {topic}" if topic else ""),
          f"_Prepared {dt.datetime.now(dt.timezone.utc):%d %b %Y %H:%M} UTC for {owner}. Every line links its "
          f"source; ✓ = checked against the source text._"]
    for o in order:
        rows = [b for b in built if b["section"] == o]
        if rows:
            md.append(f"\n## {o}")
            md += [evidence.render(b, bullet=True).replace("⚠ not verified", "· a question, based on this source")
                   if b["kind"] == "question" else evidence.render(b, bullet=True) for b in rows]
    if dropped:
        md.append(f"\n<details><summary>Removed by the checks ({len(dropped)})</summary>\n")
        md += [f"- {d['text']} — {d['reason']}" for d in dropped]
        md.append("</details>")
    page = "\n".join(md)
    with conn.transaction():
        bid = conn.execute("""INSERT INTO meeting_briefs (owner, company_id, topic, markdown, sentences, dropped, cost_usd)
                              VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                           (owner, cid, topic, page, json.dumps(built, default=str), json.dumps(dropped),
                            round(cost, 6))).fetchone()[0]
    return {"id": bid, "company_id": cid, "company": cname, "topic": topic, "markdown": page, "sentences": built,
            "dropped": dropped, "cost_usd": round(cost, 6)}


def show(conn, name: str, topic: str | None) -> int:
    c = _company(conn, name)
    if not c:
        print(f"no tracked company '{name}'")
        return 1
    rows = positions(conn, c[0], topic)
    for p in rows:
        when = f"{p['published_at']:%Y-%m-%d}" if p["published_at"] else "undated"
        print(f"- [{p['topic']}] {p['stance']}: {p['statement']}\n    \"{_q(p['quote'], 30)}\"  ({p['publisher']}, {when}) {p['url']}")
    print(f"{len(rows)} verified positions")
    return 0


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    ap = argparse.ArgumentParser(prog="agent positions")
    ap.add_argument("cmd", choices=["extract", "show", "brief", "timeline", "topics", "consultations"])
    ap.add_argument("company", nargs="?", default="all")
    ap.add_argument("--estimate", action="store_true", help="consultations: print the cost estimate, call nothing")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--mentions", action="store_true")
    ap.add_argument("--topic")
    ap.add_argument("--as", dest="by", default="admin")
    a = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.cmd == "consultations":                         # CREG / ACER consultation pages (see above)
            sys.stdout.reconfigure(encoding="utf-8")
            return consultations(conn, a.limit if a.limit != 8 else 200, a.estimate)
        if a.cmd == "extract" and a.company == "all":        # daily pipeline: every company with approved pages
            names = [n for (n,) in conn.execute("""SELECT DISTINCT c.name FROM company_source_links l
                                                   JOIN companies c ON c.id = l.company_id WHERE l.status = 'approved'""")]
            if a.mentions:                                    # and every company that regulators' documents name
                names += [n for (n,) in conn.execute("SELECT name FROM companies WHERE org_type = 'company' "
                                                     "ORDER BY name") if n not in names]
            codes = [extract(conn, n, a.limit, a.mentions) for n in names]
            print(f"{len(names)} companies with approved pages")
            return 3 if 3 in codes else 0
        if a.cmd == "extract":
            return extract(conn, a.company, a.limit, a.mentions)
        if a.cmd == "show":
            return show(conn, a.company, a.topic)
        if a.cmd in ("timeline", "topics"):
            sys.stdout.reconfigure(encoding="utf-8")
            c = _company(conn, a.company)
            if not c:
                print(f"no tracked company '{a.company}'")
                return 1
            if a.cmd == "topics":
                for g in by_topic(conn, c[0]):
                    print(f"{g['topic']:36} {g['count']} positions, latest {g['latest_stance']}"
                          + (f", changed: {' -> '.join(p['stance'] for p in g['stance_path'])}" if g["changed"] else ""))
                return 0
            for i in timeline(conn, c[0]):
                print(f"{i['date'] or 'undated'}  {i['type']:22} {i['text'][:110]}  ({i['publisher'] or ''})")
            return 0
        r = brief(conn, a.by, a.company, a.topic)
        sys.stdout.reconfigure(encoding="utf-8")
        print(r["markdown"])
        print(f"\n(brief {r['id']}, ${r['cost_usd']})")
        return 0
