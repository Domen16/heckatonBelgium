"""The Topics agent (2 of 4): which topics each document is about, and the dated events in it.

  python -m agent topics classify [--no-llm]          topics per current document (rules first, then the small model)
  python -m agent topics events [--limit N]           read each new document once for dated events
  python -m agent topics run [--no-llm]               classify + events (the daily step)
  python -m agent topics timeline aFRR [--from D] [--to D]
  python -m agent topics upcoming [--days 14]
  python -m agent topics list

classify: keyword rules on title + text ($0). Acronyms (aFRR, REMIT, CRM) match case-sensitively as whole words.
A topic counts when the title names it or the text names it at least 3 times. Documents that no rule places go to
the small model, which may only pick keys from the fixed list (or 'other').

events: the small model reads each current CREG / ACER / European Commission document once and lists dated
events: decision, consultation, deadline, effective_date, publication, each with an exact quote. Code checks:
  1. the quote is in the document text (and we find the part it is in, for the citation)
  2. the event date is written in the quote (17 December 2026, 17/12/2026, 2026-12-17, December 17 ...)
  3. the topic is one of the fixed keys
Then the verifier (gpt-5-mini) checks the meaning. Everything is stored with its verdict; only verified events
are visible (approved_topic_events). A document already read is never paid for twice.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import uuid
from decimal import Decimal

import litellm

from . import citations, llm, verify

PUBLISHERS = ("CREG", "ACER", "European Commission", "CWaPE", "EU DSO Entity", "Energy Storage Europe", "WindEurope", "smartEn", "Coreso")
EVENT_TYPES = ("decision", "consultation", "deadline", "effective_date", "publication")
SAFETY_USD = Decimal("0.02")
MONTHS = {1: "january janvier januari januar jan", 2: "february février fevrier februari februar feb",
          3: "march mars maart märz mar", 4: "april avril apr", 5: "may mai mei",
          6: "june juin juni jun", 7: "july juillet juli jul", 8: "august août aout augustus aug",
          9: "september septembre sept sep", 10: "october octobre oktober oct okt",
          11: "november novembre nov", 12: "december décembre decembre dezember dec dez"}

CLASSIFY = """Which topics is this energy-market document about? Pick ONLY keys from this list:
{topics}
A key fits only if the text is mainly ABOUT that topic and names it (e.g. network_codes only when a named
network code or guideline such as EB GL, SO GL or CACM is discussed). A general report, plan or market study that
merely touches many subjects is "other". When unsure, answer "other".
Return JSON only: {{"topics":[{{"key":"...","reason":"max 12 words"}}]}} with 1-2 keys."""

EVENTS = """You read ONE document published by {publisher} on {published}. List the DATED events it states:
- decision: something decided/approved/adopted/fined on a date
- consultation: a consultation opening or closing (give the closing date if stated)
- deadline: a date by which something must be done or submitted
- effective_date: a date from which a rule/decision applies
- publication: a planned publication or report date
Return JSON only: {{"events":[{{"type":"decision|consultation|deadline|effective_date|publication",
"date":"YYYY-MM-DD","topic":"one key from: {keys}","title":"one plain line, max 15 words, name the organisation",
"quote":"8-40 words copied EXACTLY from the text, containing the date as written"}}]}}
Rules: at most 5 events; only dates written in the text (never compute or guess a date); never name people.
No dated event: {{"events":[]}}."""


# ---------------------------------------------------------------- rules

def _patterns(conn) -> dict[str, list[tuple[str, re.Pattern]]]:
    out = {}
    for key, words in conn.execute("SELECT key, keywords FROM topics WHERE key <> 'other'"):
        pats = []
        for w in words:
            acronym = sum(ch.isupper() for ch in w) >= 2 and " " not in w
            pats.append((w, re.compile(rf"(?<![\w-]){re.escape(w)}(?![\w-])", 0 if acronym else re.I)))
        out[key] = pats
    return out


def rule_topics(pats, title: str, text: str) -> list[tuple[str, float, str]]:
    """(topic, confidence, evidence) for every topic the title names, or the text names at least 3 times."""
    found = []
    for key, ps in pats.items():
        in_title = [w for w, p in ps if p.search(title or "")]
        hits = sum(len(p.findall(text or "")) for _, p in ps)
        words = sorted({w for w, p in ps if p.search(text or "")})
        if in_title:
            found.append((key, 0.9, f"title names {', '.join(in_title[:3])}"))
        elif hits >= 3:
            found.append((key, 0.6 if hits < 6 else 0.75, f"text names {', '.join(words[:4])} ({hits}x)"))
    return found


def _docs(conn, publishers=PUBLISHERS):
    """Current approved documents with their full text (chunks joined)."""
    rows = conn.execute("""
        SELECT s.id, s.publisher, s.title, s.url, s.published_at,
               array_agg(c.text ORDER BY c.chunk_index) AS text   -- joined by citations.join_chunks (overlap removed)
        FROM approved_sources s JOIN approved_chunks c ON c.source_id = s.id
        WHERE s.publisher = ANY(%s)            -- approved_chunks holds only current document versions
        GROUP BY s.id, s.publisher, s.title, s.url, s.published_at
        ORDER BY s.published_at DESC NULLS LAST""", (list(publishers),)).fetchall()
    return [(*r[:-1], citations.join_chunks(r[-1])) for r in rows]


def classify(conn, use_llm: bool = True) -> int:
    from .__main__ import log, spent_today
    pats = _patterns(conn)
    keys = [k for (k,) in conn.execute("SELECT key FROM topics ORDER BY key")]
    listing = "\n".join(f"- {k}: {d}" for k, d in conn.execute("SELECT key, description FROM topics ORDER BY key"))
    done = {r[0] for r in conn.execute("SELECT DISTINCT source_id FROM document_topics")}
    asked = {r[0] for r in conn.execute("SELECT question FROM llm_usage WHERE question LIKE 'topics classify v3 doc %%'")}
    n_rule = n_llm = n_left = 0
    cost = 0.0
    run_id = uuid.uuid4()
    for sid, pub, title, url, published, text in _docs(conn):
        if sid in done:
            continue
        found = rule_topics(pats, title, text)
        for key, conf, ev in found:
            conn.execute("""INSERT INTO document_topics (source_id, topic_key, confidence, method, evidence)
                            VALUES (%s,%s,%s,'rule',%s) ON CONFLICT DO NOTHING""", (sid, key, conf, ev))
        if found:
            n_rule += 1
            continue
        if not use_llm or f"topics classify v3 doc {sid}" in asked:
            n_left += 1
            continue
        if spent_today(conn) >= llm.DAILY_BUDGET - SAFETY_USD:
            print("STOPPED classifying: daily budget nearly used; the rest waits for tomorrow")
            return 3
        resp = litellm.completion(model=llm.MODEL, timeout=60, max_tokens=600, reasoning_effort="minimal",
                                  response_format={"type": "json_object"},
                                  messages=[{"role": "system", "content": CLASSIFY.format(topics=listing)},
                                            {"role": "user", "content": f"TITLE: {title}\nTEXT:\n{(text or '')[:1500]}"}])
        u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
        log(conn, run_id, 1, f"topics classify v3 doc {sid}", u)
        cost += float(u.cost)
        try:
            picks = json.loads(resp.choices[0].message.content or "{}").get("topics") or []
        except (json.JSONDecodeError, AttributeError):
            picks = []
        picks = [p for p in picks if isinstance(p, dict) and p.get("key") in keys][:2]
        # Code check: a topic the model picks must be named in the text at least once (its keywords);
        # otherwise the pick is a guess and the document goes to "other".
        picks = [p for p in picks if p["key"] == "other"
                 or any(pt.search(f"{title} {text}") for _, pt in pats.get(p["key"], []))]             or [{"key": "other", "reason": "the model's pick is not named in the text"}]
        for p in picks:
            conn.execute("""INSERT INTO document_topics (source_id, topic_key, confidence, method, evidence, model)
                            VALUES (%s,%s,0.5,'llm',%s,%s) ON CONFLICT DO NOTHING""",
                         (sid, p["key"], str(p.get("reason", ""))[:200], llm.MODEL))
        n_llm += 1
    print(f"classified: {n_rule} documents by rules ($0), {n_llm} by the small model (${cost:.5f})"
          + (f", {n_left} left for the model" if n_left else ""))
    for key, n in conn.execute("""SELECT topic_key, count(*) FROM approved_document_topics GROUP BY 1 ORDER BY 2 DESC"""):
        print(f"  {key:14} {n} documents")
    return 0


# ---------------------------------------------------------------- events

def date_in_quote(day: dt.date, quote: str) -> bool:
    """Is this date written in the quote? Day + month name (any order, EN/FR/NL/DE) or a numeric form."""
    q = quote.lower()
    numeric = [day.isoformat(), f"{day.day:02d}/{day.month:02d}/{day.year}", f"{day.day}/{day.month}/{day.year}",
               f"{day.day:02d}.{day.month:02d}.{day.year}", f"{day.day}.{day.month}.{day.year}",
               f"{day.day:02d}-{day.month:02d}-{day.year}"]
    if any(n in q for n in numeric):
        return True
    for m in MONTHS[day.month].split():
        if re.search(rf"\b{day.day}(?:st|nd|rd|th|er)?\s+{re.escape(m)}\b", q) \
                or re.search(rf"\b{re.escape(m)}\.?\s+{day.day}(?:st|nd|rd|th)?\b", q):
            return True
    return False


def _chunk_of(conn, sid: int, quote: str):
    nq = citations._norm(quote)
    for cid, text in conn.execute("SELECT id, text FROM approved_chunks WHERE source_id = %s ORDER BY chunk_index",
                                  (sid,)):
        if nq in citations._norm(text):
            return cid
    return None


def _store(conn, row: dict) -> bool:
    r = conn.execute("""INSERT INTO topic_events (topic_key, source_id, chunk_id, event_type, event_date, title, quote,
                            verdict, verdict_reason, extractor_model, verifier_model, run_id, dedup_key)
                        VALUES (%(topic_key)s, %(source_id)s, %(chunk_id)s, %(event_type)s, %(event_date)s, %(title)s,
                                %(quote)s, %(verdict)s, %(verdict_reason)s, %(extractor_model)s, %(verifier_model)s,
                                %(run_id)s, %(dedup_key)s)
                        ON CONFLICT (dedup_key) DO NOTHING RETURNING id""", row).fetchone()
    return bool(r)


def events(conn, limit: int | None = None) -> int:
    from .__main__ import log, spent_today
    keys = [k for (k,) in conn.execute("SELECT key FROM topics ORDER BY key")]
    read = {r[0] for r in conn.execute("SELECT question FROM llm_usage WHERE question LIKE 'topics events doc %%'")}
    todo = [d for d in _docs(conn) if f"topics events doc {d[0]}" not in read][: limit or None]
    doc_topics: dict = {}
    for sid, key in conn.execute("SELECT source_id, topic_key FROM approved_document_topics"):
        doc_topics.setdefault(sid, []).append(key)
    print(f"documents to read for events: {len(todo)}")
    run_id = uuid.uuid4()
    tot = {"docs": 0, "proposed": 0, "quote_not_found": 0, "date_not_in_quote": 0, "bad": 0, "supported": 0,
           "rejected": 0, "extract_usd": 0.0, "verify_usd": 0.0}
    for sid, pub, title, url, published, text in todo:
        if spent_today(conn) >= llm.DAILY_BUDGET - SAFETY_USD:
            print(f"STOPPED: daily budget nearly used (${spent_today(conn):.4f} of ${llm.DAILY_BUDGET}); "
                  "the rest waits for the next run")
            return 3
        body = (text or "")[:5000]
        when = f"{published:%Y-%m-%d}" if published else "unknown date"
        resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=1500, reasoning_effort="minimal",
                                  response_format={"type": "json_object"},
                                  messages=[{"role": "system", "content": EVENTS.format(
                                      publisher=pub, published=when, keys=", ".join(keys))},
                                      {"role": "user", "content": f"TITLE: {title}\nTEXT:\n{body}"}])
        u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
        log(conn, run_id, 1, f"topics events doc {sid}", u)
        tot["docs"] += 1
        tot["extract_usd"] += float(u.cost)
        try:
            found = json.loads(resp.choices[0].message.content or "{}").get("events") or []
        except (json.JSONDecodeError, AttributeError):
            found = []
        hay = citations._norm(f"{title} {text}")
        cands, sents = [], []
        for e in found[:5]:
            if not isinstance(e, dict) or e.get("type") not in EVENT_TYPES:
                tot["bad"] += 1
                continue
            try:
                day = dt.date.fromisoformat(str(e.get("date", ""))[:10])
            except ValueError:
                tot["bad"] += 1
                continue
            if e["type"] == "publication" and published and abs((day - published.date()).days) <= 1:
                continue            # the document's own publication date is not an event
            tot["proposed"] += 1
            quote = str(e.get("quote", "")).strip()[:600]
            topic = e.get("topic") if e.get("topic") in keys else (doc_topics.get(sid) or ["other"])[0]
            row = {"topic_key": topic, "source_id": sid, "chunk_id": None, "event_type": e["type"], "event_date": day,
                   "title": str(e.get("title", ""))[:200] or title[:200], "quote": quote, "verdict": None,
                   "verdict_reason": None, "extractor_model": llm.MODEL, "verifier_model": None, "run_id": run_id,
                   "dedup_key": f"ev:{sid}:{e['type']}:{day}:{citations._norm(quote)[:60]}"}
            if len(quote.split()) < 5 or citations._norm(quote) not in hay:
                tot["quote_not_found"] += 1
                _store(conn, {**row, "verdict": "quote_not_found", "verdict_reason": "the quote is not in the text"})
                continue
            if not date_in_quote(day, quote):
                tot["date_not_in_quote"] += 1
                _store(conn, {**row, "verdict": "date_not_in_quote",
                              "verdict_reason": f"{day} is not written in the quote (dates are never computed)"})
                continue
            row["chunk_id"] = _chunk_of(conn, sid, quote)
            cands.append(row)
            sents.append(f'{pub} document "{title}": {e["type"].replace("_", " ")} on {day:%d %B %Y}: '
                         f'{row["title"]}. Quote: "{quote}"')
        if cands:
            v = verify.judge(conn, sents, None, kind="topic", ref=f"topics events doc {sid}",
                             shared_evidence=f"PUBLISHER: {pub}\nPUBLISHED: {when}\nTITLE: {title}\nTEXT:\n{body}")
            tot["verify_usd"] += v["cost_usd"]
            for row, vd in zip(cands, v["verdicts"]):
                new = _store(conn, {**row, "verdict": vd["verdict"], "verdict_reason": vd["reason"][:300],
                                    "verifier_model": v["model"]})
                tot["supported" if vd["verdict"] == "supported" else "rejected"] += new
    per_doc = (tot["extract_usd"] + tot["verify_usd"]) / tot["docs"] if tot["docs"] else 0
    print("TOTAL:", json.dumps({k: round(v, 6) if isinstance(v, float) else v for k, v in tot.items()}),
          f"\ncost per document: ${per_doc:.5f} (reading ${tot['extract_usd'] / max(tot['docs'], 1):.5f} "
          f"+ checking ${tot['verify_usd'] / max(tot['docs'], 1):.5f})")
    return 0


# ---------------------------------------------------------------- reading

def _key(conn, topic: str) -> str | None:
    r = conn.execute("""SELECT key FROM topics WHERE lower(key) = lower(%s) OR lower(name) = lower(%s)
                        OR %s ILIKE ANY (keywords) LIMIT 1""", (topic, topic, topic)).fetchone()
    return r[0] if r else None


def timeline(conn, topic: str, start: str | None = None, end: str | None = None, limit: int = 50) -> list[dict]:
    """Verified dated events for a topic (and its sub-topics), oldest first."""
    key = _key(conn, topic)
    if not key:
        raise ValueError(f"unknown topic '{topic}'")
    cols = ("id", "topic_key", "topic", "event_type", "event_date", "title", "quote", "source_id", "chunk_id",
            "publisher", "document", "url", "published_at", "learned_at")
    return [dict(zip(cols, r)) for r in conn.execute(f"""
        SELECT {', '.join(cols)} FROM approved_topic_events
        WHERE (topic_key = %(k)s OR topic_key IN (SELECT key FROM topics WHERE parent = %(k)s))
          AND (%(s)s::date IS NULL OR event_date >= %(s)s::date) AND (%(e)s::date IS NULL OR event_date <= %(e)s::date)
        ORDER BY event_date, id LIMIT %(n)s""", {"k": key, "s": start, "e": end, "n": limit})]


def upcoming(conn, days: int = 14, today: dt.date | None = None) -> list[dict]:
    today = today or dt.date.today()
    cols = ("id", "topic_key", "topic", "event_type", "event_date", "title", "quote", "source_id", "chunk_id",
            "publisher", "document", "url", "published_at", "learned_at")
    return [dict(zip(cols, r)) for r in conn.execute(f"""
        SELECT {', '.join(cols)} FROM approved_topic_events
        WHERE event_type IN ('deadline', 'consultation', 'effective_date', 'publication')
          AND event_date BETWEEN %s AND %s ORDER BY event_date, id""", (today, today + dt.timedelta(days=days)))]


def _print(rows):
    for r in rows:
        print(f"{r['event_date']}  [{r['topic_key']}] {r['event_type']:14} {r['title']}\n"
              f"      \"{r['quote'][:160]}\"  ({r['publisher']}, published {r['published_at']:%d %b %Y}) {r['url']}")
    print(f"{len(rows)} event(s)")


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="agent topics")
    ap.add_argument("cmd", choices=["classify", "events", "run", "timeline", "upcoming", "list"])
    ap.add_argument("topic", nargs="?")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--from", dest="start")
    ap.add_argument("--to", dest="end")
    ap.add_argument("--days", type=int, default=14)
    a = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.cmd == "classify":
            return classify(conn, not a.no_llm)
        if a.cmd == "events":
            return events(conn, a.limit)
        if a.cmd == "run":
            c = classify(conn, not a.no_llm)
            if a.no_llm or c == 3:
                return c
            return events(conn, a.limit)
        if a.cmd == "timeline":
            _print(timeline(conn, a.topic or "balancing", a.start, a.end))
            return 0
        if a.cmd == "upcoming":
            _print(upcoming(conn, a.days))
            return 0
        for k, name, n in conn.execute("""SELECT t.key, t.name, count(d.source_id) FROM topics t
                                          LEFT JOIN approved_document_topics d ON d.topic_key = t.key
                                          GROUP BY 1, 2 ORDER BY 3 DESC"""):
            print(f"{k:14} {name:36} {n} documents")
        return 0
