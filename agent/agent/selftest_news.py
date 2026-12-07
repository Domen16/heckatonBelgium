"""Self-check for the News agent: story grouping, the ranking rules, the brief checks, routing and what is visible.
No model calls ($0).
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_news
"""
import datetime as dt
import os

import psycopg

from . import cards, citations, news, router, tools

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def art(pub, title, text="", i=1):
    return {"id": i, "publisher": pub, "title": title, "clean": text, "text": text,
            "published": dt.datetime(2026, 12, 5, tzinfo=dt.timezone.utc), "url": ""}


# grouping: similarity rule on unit vectors (cosines chosen exactly)
import math  # noqa: E402


def vec(c):        # a unit vector whose cosine with (1, 0) is c
    return [c, math.sqrt(1 - c * c)]


a3 = [art("A", "x", i=1), art("B", "y", i=2), art("A", "z", i=3)]
g = news.group(a3, [[1, 0], vec(0.95), vec(0.0)])
check("0.95 similar, different publishers -> one story", sorted(map(sorted, g)) == [[0, 1], [2]], g)
g = news.group([art("A", "x", i=1), art("B", "y", i=2)], [[1, 0], vec(0.90)])
check("0.90 similar, different publishers -> one story (>= 0.89)", len(g) == 1, g)
g = news.group([art("A", "x", i=1), art("A", "y", i=2)], [[1, 0], vec(0.90)])
check("0.90 similar, same publisher -> two stories (needs >= 0.93)", len(g) == 2, g)
g = news.group([art("A", "x", i=1), art("A", "y", i=2)], [[1, 0], vec(0.94)])
check("0.94 similar, same publisher -> one story", len(g) == 1, g)

# ranking rules
names = [("TenneT", 6), ("Elia", 5), ("smartEn", 383)]
pts, why, tags = news.score_article(art("Energy Monitor", "Elia launches grid tender",
                                        "Elia, the Belgian TSO, opened a tender for 2 GW."), names, set())
check("Belgium / Elia named: +4, Elia tracked: +2, grid title: +1", pts == 7 and "BE" in tags["regions"], (pts, why))
pts, why, tags = news.score_article(art("smartEn", "Flexibility you can trust", "Our members agree. " * 200
                                        + "Rue d'Arlon, Brussels, Belgium"), names, set())
check("a Belgian address in the footer (past 150 words) does not count", "BE" not in tags["regions"], why)
check("a publisher is not a tracked company in its own page", 383 not in tags["company_ids"], why)
pts, why, _ = news.score_article(art("pv magazine", "Market grows", "Solar in Europe and across European markets."),
                                 names, set())
check("'Europe' / 'European' alone is not EU level", not any("EU" in w for w in why), why)
pts, why, _ = news.score_article(art("ACER", "ACER opinion", "ACER and the European Commission said."), names, set())
check("ACER / the Commission are EU level, and a regulator publisher gets +1",
      any("EU" in w for w in why) and any("published by" in w for w in why), why)
pts, why, _ = news.score_article(art("electrive", "New SUV with a range of 600 km", "The car is fast."), names, set())
check("consumer product news without grid terms: -3", pts < 0 and any("-3" in w for w in why), (pts, why))
check("EV charging alone is not a grid title", not news.GRID_TITLE.search("Allego migrates 32,000 charging points"))
check("an interconnector tariff is a grid title", bool(news.GRID_TITLE.search("tariff methodology for interconnection"))
      or bool(news.GRID_TITLE.search("interconnector tariffs")))
pts, why, _ = news.score_article(art("Energy Monitor", "TenneT signs HVDC deal", "TenneT signed with partners."),
                                 names, {"offshore_hvdc", "storage"})
check("topics +1 each, tracked company +2", pts == 2 + 2 + 1, (pts, why))

# brief checks
A = art("Energy Monitor", "Ofgem approves 16 LDES projects", "Ofgem has approved 16 long duration electricity storage "
        "projects under its cap-and-floor scheme, adding 7.65GW of capacity across Great Britain by 2033.")
ok = {"headline": "Ofgem approves 16 LDES projects adding 7.65GW", "what": "Ofgem approved 16 storage projects.",
      "quote": "Ofgem has approved 16 long duration electricity storage projects under its cap-and-floor scheme"}
check("a correct brief passes the code checks", news.check(ok, A)[1] is None, news.check(ok, A))
check("a quote not in the article is refused",
      news.check({**ok, "quote": "Ofgem approved sixteen projects for storage under a new scheme today"}, A)[1]
      == "quote_not_found")
check("a number written nowhere in the article is refused",
      news.check({**ok, "headline": "Ofgem approves 18 LDES projects"}, A)[1] == "number_not_in_quote")
check("a number from elsewhere in the article is accepted (the verifier reads the article)",
      news.check({**ok, "what": "The projects add 7.65GW by 2033."}, A)[1] is None)
check("a misspelt or invented name in the headline is refused ('OF GEm')",
      news.check({**ok, "headline": "OF GEm approves 16 LDES projects"}, A)[1] == "not_supported")
check("a brief without a headline is refused", news.check({**ok, "headline": ""}, A)[1] == "bad")

# routing
for q, want in [("What are the top news stories this week?", True), ("Any headlines about TenneT?", True),
                ("What was the imbalance price at 14:00 yesterday?", False)]:
    intents, _ = router.by_rules(q, [], [])
    check(f"'{q}' {'routes' if want else 'does not route'} to news", ("news" in intents) == want, intents)

# what is visible
rows = news.listing(conn, 50, min_score=-99)
check(f"the current ranking has stories ({len(rows)})", len(rows) > 0)
check("ranks are 1..n without gaps", [r["rank"] for r in rows] == list(range(1, len(rows) + 1))[:len(rows)],
      [r["rank"] for r in rows][:5])
vis = [r for r in rows if r["brief_id"]]
bad = conn.execute("""SELECT count(*) FROM news_briefs b JOIN approved_news n ON n.brief_id = b.id
                      WHERE b.verdict <> 'supported'""").fetchone()[0]
check("only verified briefs are visible", bad == 0, bad)
texts = {sid: f"{title} {citations.join_chunks(chunks)}" for sid, title, chunks in conn.execute(
    """SELECT s.id, s.title, array_agg(c.text ORDER BY c.chunk_index)
       FROM approved_sources s JOIN approved_chunks c ON c.source_id = s.id
       WHERE s.id = ANY(%s) GROUP BY s.id, s.title""", ([r["lead_source_id"] for r in vis],))}
check("joining chunks removes their overlap",
      citations.join_chunks(["one two three four five six seven", "three four five six seven eight"])
      == "one two three four five six seven eight")
check("chunks without overlap are joined with a line break", citations.join_chunks(["a b", "c d"]) == "a b\nc d")
check(f"every visible quote ({len(vis)}) is in its lead article",
      all(citations._norm(r["quote"]) in citations._norm(texts[r["lead_source_id"]]) for r in vis),
      [r["lead_source_id"] for r in vis if citations._norm(r["quote"]) not in citations._norm(texts[r["lead_source_id"]])])
check("every story has its reasons", all(r["reasons"] for r in rows if r["score"] > 0))
with conn.cursor() as cur:
    trows = [dict(zip([c.name for c in cur.description], r)) for r in tools.RUNNERS["news_stories"](cur, {})]
check("the Ask tool returns verified stories with a [doc:ID] citation",
      trows and all(tools._meaning("news_stories", {}, r)[0][0].startswith("doc:") for r in trows), len(trows))
cs = cards.news(conn, 10)
check("cards: one per verified top story, in rank order",
      [c["headline"] for c in cs] == [f"#{r['rank']}" for r in news.listing(conn, 10, verified_only=True)],
      [c["headline"] for c in cs])

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
