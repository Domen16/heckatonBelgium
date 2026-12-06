"""Self-check for the intel cards and the 'what this may mean for Elia' estimate checks. No model calls ($0).
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_estimate
"""
import os

import psycopg

from . import cards, estimate

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


KEYS = {"id", "category", "kind", "title", "headline", "trend", "text", "sources", "happened_at", "status",
        "severity", "tags", "ask_prompt", "ref"}
every = cards.cards(conn, None, 200)
check(f"every card has the one format ({len(every)} cards)", every and all(KEYS <= set(c) for c in every),
      [sorted(KEYS - set(c)) for c in every if not KEYS <= set(c)][:2])
check("every verified card has at least one source with a link",
      all(c["sources"] and all(s["url"] for s in c["sources"]) for c in every if c["status"] == "verified"),
      [c["id"] for c in every if c["status"] == "verified" and not c["sources"]][:3])
check("every card has a ready question for Ask", all(c["ask_prompt"].endswith("?") for c in every))
check("card ids are unique", len({c["id"] for c in every}) == len(every))
cats = {c["key"]: c for c in cards.categories(conn)}
check("tabs: market, regulatory, companies, infrastructure, outages, summary", list(cats) == list(cards.CATEGORIES), list(cats))
check("infrastructure explains why it is empty before TED is approved",
      cats["infrastructure"]["count"] > 0 or "TED" in (cats["infrastructure"]["note"] or ""), cats["infrastructure"])
mine = cards.cards(conn, None, 200, {"topics": ["balancing"], "companies": [], "products": []})
check("mine=true keeps only cards about the watched topics",
      mine and all("balancing" in c["tags"]["topics"] or c["status"] == "estimate" for c in mine), len(mine))
t = cards.top(conn)
check("top cards mix categories (at most 3 each), all verified",
      t and all(c["status"] == "verified" for c in t)
      and max(sum(1 for c in t if c["category"] == k) for k in cards.CATEGORIES) <= 3, [c["id"] for c in t])

C = {"market:flag:3": {"title": "Imbalance price: unusually low day", "headline": "-1,000 EUR/MWh",
                       "text": "Lowest value -1000 at 04:45 UTC.", "sources": []},
     "regulatory:event:28": {"title": "Flexibility: ACER consultation", "headline": "in 11 days",
                             "text": "until 17 December 2026", "sources": []}}
ok = "Very negative prices may raise balancing costs for Elia [card:market:flag:3]."
check("a cautious estimate citing a given card passes", estimate.check(ok, ["market:flag:3"], C) is None,
      estimate.check(ok, ["market:flag:3"], C))
check("no citation -> not stored", estimate.check("Prices may rise.", [], C) is not None)
check("a card it was not given -> not stored",
      "not given" in (estimate.check(ok, ["market:flag:99"], C) or ""))
check("stated as a fact -> not stored",
      "fact" in (estimate.check("Balancing costs will rise [card:market:flag:3].", ["market:flag:3"], C) or ""))
bad = "Prices may cost Elia 45 million EUR [card:market:flag:3]."
check("a number that is not in the cited cards -> not stored",
      "numbers" in (estimate.check(bad, ["market:flag:3"], C) or ""), estimate.check(bad, ["market:flag:3"], C))
two = ("The ACER consultation closing on 17 December may matter for flexibility, and prices of -1,000 could "
       "weigh on balancing [card:regulatory:event:28][card:market:flag:3].")
check("numbers from two cited cards are allowed",
      estimate.check(two, ["regulatory:event:28", "market:flag:3"], C) is None,
      estimate.check(two, ["regulatory:event:28", "market:flag:3"], C))
check("the digest section says 'estimate, not a fact' and lists what it rests on",
      "estimate, not a fact" in estimate.markdown({"text": ok, "model": "m", "based_on": [
          {"title": "Imbalance price: unusually low day"}]}))
check("an estimate row cannot be changed (append-only)", conn.execute("""
    SELECT count(*) FROM pg_trigger WHERE tgname = 'intel_estimates_no_change'""").fetchone()[0] == 1)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
