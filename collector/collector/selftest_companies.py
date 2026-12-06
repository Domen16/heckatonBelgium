"""Self-check for the Companies agent's alerts: when is a stance a change, and who gets it. $0, no writes.
Run: docker compose run --rm --entrypoint python collector -m collector.selftest_companies
"""
import datetime as dt

from .detect import stance_changes
from .watch import matches

results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def p(i, stance, day):
    return {"id": i, "stance": stance, "published_at": dt.datetime(2026, 1, day, tzinfo=dt.timezone.utc)}


pairs = stance_changes([p(1, "supports", 1), p(2, "opposes", 5)])
check("supports -> opposes on another day is a change", [(a["id"], b["id"]) for a, b in pairs] == [(1, 2)], pairs)
check("the same stance again is no change", stance_changes([p(1, "supports", 1), p(2, "supports", 9)]) == [])
check("neutral is no stance: supports, neutral, supports is no change",
      stance_changes([p(1, "supports", 1), p(2, "neutral", 3), p(3, "supports", 9)]) == [])
check("neutral in between does not hide a change",
      len(stance_changes([p(1, "supports", 1), p(2, "neutral", 3), p(3, "concerned", 9)])) == 1)
check("two stances on the same day are one document, no change",
      stance_changes([p(1, "asks_for", 3), p(2, "opposes", 3)]) == [])
check("three moves give two changes",
      len(stance_changes([p(1, "supports", 1), p(2, "opposes", 4), p(3, "supports", 8)])) == 2)

w = {"min_severity": "info", "publishers": [], "regions": [], "products": [], "rules": [], "companies": [115],
     "topic_keys": [], "topics": [], "overrides": {}}
c = {"rule": "position_change", "severity": "notable", "publisher": "ACER", "regions": [], "products": [],
     "new_value": None, "title": "x", "summary": "Eustream changed its stance on Network tariffs",
     "_entities": {115}, "_topics": {"tariffs"}}
check("a company watch gets that company's position change", matches(w, c, "") is None, matches(w, c, ""))
check("another company's watch does not", matches({**w, "companies": [5]}, c, "") is not None)
check("a tariffs topic watch gets it", matches({**w, "companies": [], "topic_keys": ["tariffs"]}, c, "") is None)
check("an aFRR topic watch does not", matches({**w, "companies": [], "topic_keys": ["afrr"]}, c, "") is not None)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
