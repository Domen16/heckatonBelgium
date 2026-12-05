"""Company positions and pre-meeting briefings. Companies only: never people.

  python -m agent positions extract "smartEn" [--limit 8] [--mentions]
  python -m agent positions show "smartEn" [--topic flexibility]
  python -m agent positions brief "smartEn" --topic "aFRR" --as ana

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

PROMPT = """You read ONE text published by or about the organisation "{company}" (energy market).
List what "{company}" ITSELF wants, supports, opposes or worries about: its positions. Return JSON only:
{{"positions":[{{"topic":"2-4 words, e.g. aFRR, demand-side flexibility, network tariffs, cybersecurity",
"stance":"supports|opposes|asks_for|concerned|neutral",
"statement":"one plain sentence starting with {company}, e.g. {company} asks for ...",
"quote":"8-30 words copied EXACTLY from the text that shows this position"}}]}}
Rules: at most 4 positions. Only positions of {company} (not of regulators or others it quotes). If {company}
is not the publisher, the text must name {company} as holding the view; if it does not, return no positions.
Always name the organisation, never a person: if a person speaks for it, write "{company}".
Job ads, event notices and housekeeping are not positions. No position in the text: {{"positions":[]}}."""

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


def _chunks(conn, cid: int, name: str, mentions: bool):
    rows = conn.execute("""
        SELECT ch.id, s.id, s.publisher, s.title, s.published_at, ch.text
        FROM current_company_sources l JOIN approved_sources s ON s.registry_id = l.registry_id
        JOIN approved_chunks ch ON ch.source_id = s.id
        WHERE l.company_id = %s ORDER BY s.published_at DESC NULLS LAST, ch.chunk_index""", (cid,)).fetchall()
    if mentions:
        rows += conn.execute("""
            SELECT ch.id, s.id, s.publisher, s.title, s.published_at, ch.text
            FROM approved_chunks ch JOIN approved_sources s ON s.id = ch.source_id
            WHERE s.publisher IN ('CREG', 'ACER') AND ch.text ILIKE %s
            ORDER BY s.published_at DESC NULLS LAST""", (f"%{name}%",)).fetchall()
    return rows


def _done(conn) -> set[str]:
    return {r[0] for r in conn.execute(
        "SELECT question FROM llm_usage WHERE question LIKE 'positions %%'")}


def extract(conn, name: str, limit: int = 8, mentions: bool = False) -> int:
    from .__main__ import log, spent_today
    c = _company(conn, name)
    if not c:
        print(f"no tracked company '{name}' (see: agent companies list)")
        return 1
    cid, cname = c[0], c[1]
    done = _done(conn)
    todo = [ch for ch in _chunks(conn, cid, cname, mentions) if f"positions {cid} chunk {ch[0]}" not in done][:limit]
    print(f"{cname}: {len(todo)} new document parts to read")
    run_id = uuid.uuid4()
    tot = {"proposed": 0, "quote_not_found": 0, "person": 0, "supported": 0, "rejected": 0, "cost": 0.0}
    for ch in todo:
        if spent_today(conn) >= llm.DAILY_BUDGET - SAFETY_USD:
            print(f"STOPPED: daily budget nearly used (${spent_today(conn):.4f} of ${llm.DAILY_BUDGET}). "
                  "Run again tomorrow; done parts are skipped.")
            return 3
        chid, sid, publisher, title, published, text = ch
        header = f"PUBLISHER: {publisher}\nTITLE: {title}" + (f"\nPUBLISHED: {published:%Y-%m-%d}" if published else "")
        resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=1500, reasoning_effort="minimal",
                                  response_format={"type": "json_object"},
                                  messages=[{"role": "system", "content": PROMPT.format(company=cname)},
                                            {"role": "user", "content": f"{header}\nTEXT:\n{text[:3000]}"}])
        u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
        log(conn, run_id, 1, f"positions {cid} chunk {chid}", u)
        tot["cost"] += float(u.cost)
        try:
            found = json.loads(resp.choices[0].message.content or "{}").get("positions") or []
        except (json.JSONDecodeError, AttributeError):
            found = []
        hay = citations._norm(f"{title} {text}")
        cands, sents = [], []
        for p in found[:4]:
            if not isinstance(p, dict) or p.get("stance") not in STANCES:
                continue
            tot["proposed"] += 1
            topic = str(p.get("topic", "")).strip()[:60]
            stmt, quote = str(p.get("statement", "")).strip()[:300], str(p.get("quote", "")).strip()[:500]
            key = f"p:{cid}:{chid}:{citations._norm(topic)}:{p['stance']}"
            row = dict(company_id=cid, topic=topic, stance=p["stance"], statement=stmt, quote=quote, source_id=sid,
                       chunk_id=chid, published_at=published, extractor_model=llm.MODEL, run_id=run_id, dedup_key=key)
            if PERSON.search(stmt):         # companies only: a statement about a person is not kept
                tot["person"] += 1
                continue
            if not topic or len(quote.split()) < 5 or citations._norm(quote) not in hay:
                tot["quote_not_found"] += 1
                _store(conn, row, "quote_not_found", "the quote is not in the document text", None)
                continue
            cands.append(row)
            sents.append(f'{cname} {p["stance"].replace("_", " ")} on {topic}: {stmt} Quote: "{quote}"')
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
                                published_at, verdict, verdict_reason, extractor_model, verifier_model, run_id, dedup_key)
                            VALUES (%(company_id)s, %(topic)s, %(stance)s, %(statement)s, %(quote)s, %(source_id)s,
                                    %(chunk_id)s, %(published_at)s, %(verdict)s, %(reason)s, %(extractor_model)s,
                                    %(vmodel)s, %(run_id)s, %(dedup_key)s)
                            ON CONFLICT (dedup_key) DO NOTHING RETURNING id""",
                         {**row, "verdict": verdict, "reason": (reason or "")[:300], "vmodel": vmodel}).fetchone()
    return bool(r)


def positions(conn, cid: int, topic: str | None = None) -> list[dict]:
    keys = ("id", "topic", "stance", "statement", "quote", "publisher", "title", "url", "published_at",
            "learned_at", "chunk_id", "verdict_reason")
    rows = [dict(zip(keys, r)) for r in conn.execute(f"""
        SELECT {', '.join(keys)} FROM approved_positions WHERE company_id = %s
        ORDER BY published_at DESC NULLS LAST, id DESC""", (cid,))]
    if topic:
        words = [w for w in re.findall(r"\w{3,}", topic.lower())]
        rows = [r for r in rows if any(w in f"{r['topic']} {r['statement']} {r['quote']}".lower() for w in words)] \
            or rows        # nothing on that topic: show everything, the page says so
    return rows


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
    ap.add_argument("cmd", choices=["extract", "show", "brief"])
    ap.add_argument("company")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--mentions", action="store_true")
    ap.add_argument("--topic")
    ap.add_argument("--as", dest="by", default="admin")
    a = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.cmd == "extract" and a.company == "all":        # daily pipeline: every company with approved pages
            names = [n for (n,) in conn.execute("""SELECT DISTINCT c.name FROM company_source_links l
                                                   JOIN companies c ON c.id = l.company_id WHERE l.status = 'approved'""")]
            codes = [extract(conn, n, a.limit, a.mentions) for n in names]
            print(f"{len(names)} companies with approved pages")
            return 3 if 3 in codes else 0
        if a.cmd == "extract":
            return extract(conn, a.company, a.limit, a.mentions)
        if a.cmd == "show":
            return show(conn, a.company, a.topic)
        r = brief(conn, a.by, a.company, a.topic)
        sys.stdout.reconfigure(encoding="utf-8")
        print(r["markdown"])
        print(f"\n(brief {r['id']}, ${r['cost_usd']})")
        return 0
