"""The News agent: the week's energy news, grouped into stories, ranked for Elia, one checked line per top story.

  python -m agent news rank [--days 7]          group and rank ($0: rules + the local embedding model)
  python -m agent news brief [--top 10]         write the checked line for the top stories not yet written (LLM)
  python -m agent news run                      the daily step: rank, then brief
  python -m agent news list                     the current top stories

Which articles: approved documents published in the last N days from news-like sources (TED tenders and data
excluded). The text is read without the site template (technology.strip_templates).

Stories: the local embedding model reads title + the first 120 words of each article. Two articles are the same
story when their similarity is >= SAME (0.93), or >= SAME_CROSS (0.89) and they come from different publishers
(an outlet rarely writes the same story twice; two outlets often do, also across languages). Groups are joined
transitively (union-find).

Score for Elia (rules; each point comes with its reason, stored and shown):
  +4 names Belgium or Elia                 +2 names a neighbour (NL, FR, DE, LU, GB)    +1 names an EU institution
  +2 per tracked company named (max 4)     +1 per grid topic tagged by the Topics agent (max 3)
  +1 grid terms in the title               +1 a regulator or EU institution published it
  Regions and companies count only in the title and the first 150 words (page footers and "also read" lists name
  countries and companies the story is not about); a publisher does not count as a company named in its own page.
  +1 per extra publisher carrying the story (max 3)
  -3 consumer product news without any grid term (a car model, an app, a charging card)
The top stories (score >= MIN_SCORE, at most TOP) get a brief: the model writes a headline (max 14 words) and one
"what happened" sentence with an exact quote from the lead article. Code checks: the quote is in the article, every
number in the headline and the sentence is in the quote. Then the verifier checks the meaning. Each lead article is
briefed once per agent version ("news v1 doc N" in the cost log).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import uuid
from decimal import Decimal

import litellm

from . import citations, financials, llm, technology, topics, verify

VERSION = "v4"
VERSION_NO = int(VERSION[1:])
LABEL = "news " + VERSION + " doc {}"
SAME, SAME_CROSS = 0.93, 0.89
LEAD_WORDS = 120
TOP, MIN_SCORE = 10, 3
SAFETY_USD = Decimal("0.02")
EXCLUDE_PUBLISHERS = ("TED",)
REGULATORS = {"ACER", "CREG", "European Commission", "JRC", "CWaPE", "EU DSO Entity", "ENTSO-E", "Elia"}

BE = re.compile(r"(?<![\w-])(?:belgi\w*|belgique|belge|belgië|belgien|flanders|flemish|vlaanderen|wallonia|wallonie|"
                r"elia|doel|tihange|princess elisabeth|prinses elisabeth|creg|cwape|vreg|brugel)(?![\w-])", re.I)
NEAR = {k: technology._REGION_PATS[k] for k in ("NL", "FR", "DE", "LU", "GB")}
EU = re.compile(r"(?<![\w-])(?:EU|European Union|European Commission|European Parliament|Council of the EU|ACER|"
                r"ENTSO-E|Commission européenne|Union européenne|Europäische Kommission|Europese Commissie)(?![\w-])")
# grid terms for a news title (stricter than the Technology agent's: EV charging alone is not grid news)
GRID_TITLE = re.compile(
    r"(?<![\w-])(?:grids?|power grid|electricity grid|TSOs?|DSOs?|transmission|interconnect\w*|balancing|"
    r"flexibilit\w*|congestion|tariffs?|capacity (?:market|mechanism|remuneration)|CRM|offshore|HVDC|"
    r"energy storage|batter(?:y|ies) storage|BESS|LDES|[MG]Wh?|auctions?|tenders?|network codes?|blackouts?|"
    r"outages?|electricity market|power market|day-ahead|intraday|réseau\w*|raccordement|Netz\w*|"
    r"Stromnetz\w*|stroomnet\w*|elektriciteitsnet\w*|hydrogen|Wasserstoff|hydrogène|waterstof|nuclear|"
    r"nucléaire|Kernkraft|kernenergie)(?![\w-])", re.I)
LEAD_SCORE_WORDS = 150      # regions and companies count only in the title and the opening (what the story is about)
CONSUMER = re.compile(r"(?<![\w-])(?:car|cars|SUV|sedan|hatchback|model year|test drive|app|charging card|"
                      r"e-bike|scooter|motorbike|range of \d+ km|Elektroauto|voiture)(?![\w-])", re.I)

PROMPT = """You read ONE news article published by {publisher} on {published}. Return JSON only:
{{"headline":"plain, factual, max 14 words, no hype","what":"ONE sentence: what happened, who did it, with the key
figure if there is one","quote":"10-45 words copied EXACTLY from the article that support the sentence"}}
Rules: only what the article states; numbers exactly as written; never name a person in the headline or the
sentence, not even a minister or a CEO: use the role and the organisation ("the EU Energy Commissioner", "TenneT's
CEO"); companies and institutions by name; no opinion, no "why it matters"."""


# ---------------------------------------------------------------- articles
def articles(conn, days: int = 7) -> tuple[list[dict], dict]:
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    rows = conn.execute("""
        SELECT s.id, s.publisher, s.title, s.url, s.published_at,
               array_agg(c.text ORDER BY c.chunk_index) AS text   -- joined by citations.join_chunks (overlap removed)
        FROM approved_sources s JOIN approved_chunks c ON c.source_id = s.id
        WHERE s.published_at >= %s AND NOT (s.publisher = ANY(%s)) AND s.kind IS DISTINCT FROM 'data'
        GROUP BY s.id, s.publisher, s.title, s.url, s.published_at
        ORDER BY s.published_at DESC""", (since, list(EXCLUDE_PUBLISHERS))).fetchall()
    rows = [(*r[:-1], citations.join_chunks(r[-1])) for r in rows]
    clean = technology.strip_templates(rows)
    arts = [{"id": r[0], "publisher": r[1], "title": r[2] or "", "url": r[3], "published": r[4], "text": r[5],
             "clean": clean[r[0]]} for r in rows]
    return arts, clean


def lead_text(a: dict) -> str:
    return f"{a['title']}. {' '.join(a['clean'].split()[:LEAD_WORDS])}"


# ---------------------------------------------------------------- stories (local embeddings, $0)
def group(arts: list[dict], vectors) -> list[list[int]]:
    """Indices of articles grouped into stories (union-find on the similarity rule)."""
    import numpy as np
    v = np.asarray(vectors, dtype=float)
    v = v / np.linalg.norm(v, axis=1, keepdims=True)
    sim = v @ v.T
    parent = list(range(len(arts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(arts)):
        for j in range(i + 1, len(arts)):
            s = sim[i, j]
            if s >= SAME or (s >= SAME_CROSS and arts[i]["publisher"] != arts[j]["publisher"]):
                parent[find(i)] = find(j)
    out: dict[int, list[int]] = {}
    for i in range(len(arts)):
        out.setdefault(find(i), []).append(i)
    return list(out.values())


# ---------------------------------------------------------------- score (rules, $0)
def score_article(a: dict, names: list[tuple[str, int]], doc_topics: set[str]) -> tuple[int, list[str], dict]:
    hay = f"{a['title']} {' '.join(a['clean'].split()[:LEAD_SCORE_WORDS])}"
    pts, why = 0, []
    tags = {"regions": [], "company_ids": [], "topics": sorted(doc_topics)}
    if BE.search(hay):
        pts += 4
        why.append("names Belgium / Elia")
        tags["regions"].append("BE")
    near = [k for k, p in NEAR.items() if p.search(hay)]
    if near:
        pts += 2
        why.append("names " + ", ".join(near))
        tags["regions"] += near
    if EU.search(hay):
        pts += 1
        why.append("EU level")
        tags["regions"].append("EU")
    seen = {}
    for n, cid in names:
        if n.lower() == a["publisher"].lower():          # a publisher does not make its own news relevant
            continue
        if cid not in seen and re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", hay, 0 if n.isupper() else re.I):
            seen[cid] = n
    if seen:
        pts += min(4, 2 * len(seen))
        why.append("tracked: " + ", ".join(sorted(seen.values())))
        tags["company_ids"] = sorted(seen)
    if doc_topics:
        pts += min(3, len(doc_topics))
        why.append("topics: " + ", ".join(sorted(doc_topics)))
    grid_title = bool(GRID_TITLE.search(a["title"]))
    if grid_title:
        pts += 1
        why.append("grid terms in the title")
    if a["publisher"] in REGULATORS:
        pts += 1
        why.append(f"published by {a['publisher']}")
    if CONSUMER.search(a["title"]) and not GRID_TITLE.search(hay):
        pts -= 3
        why.append("consumer product news (-3)")
    return pts, why, tags


def rank(conn, days: int = 7, *, store: bool = True, vectors=None) -> list[dict]:
    """Group and rank the week's articles. Returns the stories, best first (and stores them as a new run)."""
    arts, _ = articles(conn, days)
    if not arts:
        print("no articles in the window")
        return []
    if vectors is None:
        from common import embeddings
        vectors = embeddings.embed_passages([lead_text(a) for a in arts])
    names = financials.company_names(conn)
    tagged: dict[int, set[str]] = {}
    for sid, key in conn.execute("""SELECT t.source_id, t.topic_key FROM approved_document_topics t
                                    JOIN topics p ON p.key = t.topic_key
                                    WHERE t.source_id = ANY(%s) AND p.key NOT IN ('other', 'technology')""",
                                 ([a["id"] for a in arts],)):
        tagged.setdefault(sid, set()).add(key)
    stories = []
    for idx in group(arts, vectors):
        members = [arts[i] for i in idx]
        scored = [(score_article(a, names, tagged.get(a["id"], set())), a) for a in members]
        # the lead: highest score, then the earliest (the original report), then the lowest id
        (best, why, tags), lead = min(scored, key=lambda x: (-x[0][0], x[1]["published"], x[1]["id"]))
        pubs = sorted({a["publisher"] for a in members})
        extra = min(3, len(pubs) - 1)
        if extra:
            why = why + [f"carried by {len(pubs)} publishers"]
        regions = sorted({r for (s_, w_, t_), _ in scored for r in t_["regions"]})
        cids = sorted({c for (s_, w_, t_), _ in scored for c in t_["company_ids"]})
        tps = sorted({t for (s_, w_, t_), _ in scored for t in t_["topics"]})
        stories.append({"lead": lead, "members": members, "publishers": pubs, "score": best + extra, "reasons": why,
                        "regions": regions, "company_ids": cids, "topics": tps,
                        "first": min(a["published"] for a in members), "last": max(a["published"] for a in members)})
    stories.sort(key=lambda s: (-s["score"], -s["last"].timestamp(), s["lead"]["id"]))
    if store:
        run_id = uuid.uuid4()
        with conn.transaction():
            for n, s in enumerate(stories, 1):
                conn.execute("""INSERT INTO news_stories (run_id, lead_source_id, member_ids, publishers,
                                    first_published, last_published, score, reasons, regions, company_ids, topics,
                                    rank, agent_version)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                             (run_id, s["lead"]["id"], [a["id"] for a in s["members"]], s["publishers"], s["first"],
                              s["last"], s["score"], s["reasons"], s["regions"], s["company_ids"], s["topics"], n,
                              VERSION_NO))
    print(f"{len(arts)} articles -> {len(stories)} stories; "
          f"{sum(len(s['members']) > 1 for s in stories)} carried by more than one article")
    return stories


# ---------------------------------------------------------------- brief (LLM)
def check(f: dict, a: dict) -> tuple[dict, str | None, str | None]:
    head = " ".join(str(f.get("headline") or "").split())[:160]
    what = " ".join(str(f.get("what") or "").split())[:400]
    quote = " ".join(str(f.get("quote") or "").split())[:700]
    row = {"headline": head, "what": what, "quote": quote}
    if not head or not what:
        return row, "bad", "headline or sentence missing"
    if len(quote.split()) < 6 or citations._norm(quote) not in citations._norm(f"{a['title']} {a['text']}"):
        return row, "quote_not_found", "the quote is not in the article"
    words = set(re.findall(r"\w+", f"{a['title']} {a['text']}".lower()))
    # oddly cased words ('GEm', 'TenneT', 'eMobility': a capital after the first letter, and lower case) are names;
    # each must be in the article (a plural 's' allowed). Catches typos like 'OF GEm' that the verifier let through.
    odd = [w for w in re.findall(r"\w+", f"{head} {what}")
           if any(ch.isupper() for ch in w[1:]) and any(ch.islower() for ch in w)
           and not (w.endswith("s") and w[:-1].isupper())          # 'EVs', 'TSOs': a plural abbreviation
           and w.lower() not in words and w.lower().removesuffix("s") not in words]
    if odd:
        return row, "not_supported", f"{', '.join(dict.fromkeys(odd))} not written in the article"
    stray = [n for n in technology._numbers(f"{head} {what}")
             if not any(technology.tok_in(n, t) for t in (quote, a["title"], a["text"]))]
    if stray:
        return row, "number_not_in_quote", f"{', '.join(stray)} not written in the article"
    return row, None, None


def brief_one(conn, a: dict, run_id, *, log=None, store: bool = True) -> dict:
    when = f"{a['published']:%Y-%m-%d}" if a["published"] else "unknown date"
    resp = litellm.completion(model=llm.MODEL, timeout=120, max_tokens=1200, reasoning_effort="minimal",
                              response_format={"type": "json_object"},
                              messages=[{"role": "system", "content": PROMPT.format(publisher=a["publisher"],
                                                                                    published=when)},
                                        {"role": "user", "content": f"TITLE: {a['title']}\nTEXT:\n{a['clean'][:6000]}"}])
    u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
    if log:
        log(conn, run_id, 1, LABEL.format(a["id"]), u)
    msgs = [{"role": "system", "content": PROMPT.format(publisher=a["publisher"], published=when)},
            {"role": "user", "content": f"TITLE: {a['title']}\nTEXT:\n{a['clean'][:6000]}"}]
    for attempt in (1, 2):
        try:
            f = json.loads(resp.choices[0].message.content or "{}")
        except json.JSONDecodeError:
            f = {}
        row, verdict, reason = check(f if isinstance(f, dict) else {}, a)
        if verdict != "quote_not_found" or attempt == 2:
            break
        # one retry: tell the model its quote was not found word for word
        msgs += [{"role": "assistant", "content": resp.choices[0].message.content or "{}"},
                 {"role": "user", "content": "Your quote is not in the article word for word. Copy 10-45 CONSECUTIVE "
                                             "words exactly as they appear in the TEXT (no changes, no '...'). Same "
                                             "JSON."}]
        resp = litellm.completion(model=llm.MODEL, timeout=120, max_tokens=1200, reasoning_effort="minimal",
                                  response_format={"type": "json_object"}, messages=msgs)
        u2 = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
        if log:
            log(conn, run_id, 1, LABEL.format(a["id"]) + " retry", u2)
        u = llm.Usage(u.tokens_in + u2.tokens_in, u.tokens_out + u2.tokens_out)
    base = {**row, "source_id": a["id"], "chunk_id": None, "extractor_model": llm.MODEL, "verifier_model": None,
            "run_id": run_id, "agent_version": VERSION_NO, "verdict_reason": reason,
            "dedup_key": f"news{VERSION}:{a['id']}"}
    cost = float(u.cost)
    if verdict == "bad":
        return {"verdict": "bad", "cost": cost, "row": base}
    if not verdict:
        base["chunk_id"] = topics._chunk_of(conn, a["id"], row["quote"])
        v = verify.judge(conn, [f'{a["publisher"]} article "{a["title"]}": {row["what"]} Headline: {row["headline"]}.'],
                         None, kind="news", ref=LABEL.format(a["id"]),
                         shared_evidence=f"PUBLISHER: {a['publisher']}\nPUBLISHED: {when}\nTITLE: {a['title']}\n"
                                         f"TEXT:\n{a['clean'][:6000]}")
        cost += v["cost_usd"]
        vd = v["verdicts"][0] if v["verdicts"] else {"verdict": "not_verified", "reason": v.get("error") or "no verdict"}
        verdict, base["verdict_reason"], base["verifier_model"] = vd["verdict"], vd["reason"][:300], v["model"]
    base["verdict"] = verdict
    if store:
        conn.execute("""INSERT INTO news_briefs (source_id, chunk_id, headline, what, quote, verdict, verdict_reason,
                            extractor_model, verifier_model, run_id, agent_version, dedup_key)
                        VALUES (%(source_id)s, %(chunk_id)s, %(headline)s, %(what)s, %(quote)s, %(verdict)s,
                                %(verdict_reason)s, %(extractor_model)s, %(verifier_model)s, %(run_id)s,
                                %(agent_version)s, %(dedup_key)s)
                        ON CONFLICT (dedup_key) DO NOTHING""", base)
    return {"verdict": verdict, "cost": cost, "row": base}


def brief(conn, top: int = TOP) -> int:
    from .__main__ import log, spent_today
    # only the current top N by rank (a story further down is never briefed), each once per agent version
    leads = conn.execute("""SELECT lead_source_id, score FROM approved_news
                            WHERE rank <= %s AND score >= %s ORDER BY rank""", (top, MIN_SCORE)).fetchall()
    done = {r[0] for r in conn.execute("SELECT source_id FROM news_briefs WHERE agent_version = %s", (VERSION_NO,))}
    todo = [sid for sid, _ in leads if sid not in done]
    arts = {a["id"]: a for a in articles(conn, 30)[0]}
    print(f"top {top} stories: {len(leads)}; without a {VERSION} brief: {len(todo)}")
    run_id, tot, cost = uuid.uuid4(), {}, 0.0
    for sid in todo:
        if spent_today(conn) >= llm.DAILY_BUDGET - SAFETY_USD:
            print(f"STOPPED: daily budget nearly used (${spent_today(conn):.4f} of ${llm.DAILY_BUDGET})")
            return 3
        if sid not in arts:
            continue
        try:
            r = brief_one(conn, arts[sid], run_id, log=log)
        except Exception as e:                    # retried next run
            print(f"  doc {sid}: {type(e).__name__}: {str(e)[:120]}")
            continue
        tot[r["verdict"]] = tot.get(r["verdict"], 0) + 1
        cost += r["cost"]
        mark = "OK " if r["verdict"] == "supported" else "-- "
        print(f"  {mark}{r['verdict']:20} {arts[sid]['publisher'][:16]:16} {r['row']['headline'][:90]}"
              + ("" if r["verdict"] == "supported" else f"\n{'':24}-> {r['row']['verdict_reason']}"))
    print("TOTAL:", json.dumps(tot), f"cost ${cost:.4f}")
    return 0


# ---------------------------------------------------------------- reading
COLS = ("story_id", "rank", "score", "reasons", "regions", "company_ids", "topics", "member_ids", "publishers",
        "first_published", "last_published", "lead_source_id", "lead_title", "lead_publisher", "lead_url",
        "lead_published", "brief_id", "headline", "what", "quote", "chunk_id", "ranked_at")


def listing(conn, limit: int = 10, min_score: int = MIN_SCORE, verified_only: bool = False) -> list[dict]:
    return [dict(zip(COLS, r)) for r in conn.execute(f"""
        SELECT {', '.join(COLS)} FROM approved_news WHERE score >= %s AND (NOT %s OR brief_id IS NOT NULL)
        ORDER BY rank LIMIT %s""", (min_score, verified_only, limit))]


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="agent news")
    ap.add_argument("cmd", choices=["rank", "brief", "run", "list"])
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--top", type=int, default=TOP)
    a = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.cmd in ("rank", "run"):
            rank(conn, a.days)
        if a.cmd in ("brief", "run"):
            return brief(conn, a.top)
        if a.cmd == "list" or a.cmd == "rank":
            for s in listing(conn, a.top, min_score=-99 if a.cmd == "rank" else MIN_SCORE):
                print(f"#{s['rank']:<3} {s['score']:>3}  {(s['headline'] or s['lead_title'])[:85]}\n"
                      f"      {', '.join(s['publishers'])} | {'; '.join(s['reasons'])}"
                      + (f"\n      {s['what']}" if s["what"] else ""))
        return 0
