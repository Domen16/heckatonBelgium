"""Selftest for briefs.py (persona briefs in Ask's Outlook mode): no database, no model.

  docker compose run --rm --no-deps -T --entrypoint python agent -m agent.selftest_briefs
"""
from __future__ import annotations

import datetime as dt

from . import briefs as b

TODAY = dt.date(2026, 12, 10)          # a Thursday
PM = ("I am product manager of aFRR and mFRR. I am considering combining the capacity auction of these products. "
      "What will be the impact on electricity prices?")
KAM = ("What are the consequences of the big electricity event on Monday? I have a meeting with ENGIE, how should I "
       "prepare as a key account manager in Elia?")


def run() -> None:
    # the question decides first
    assert b.by_question(PM) == "impact" and b.choose(PM, None) == "impact"
    assert b.by_question(KAM) == "meeting" and b.company_in(KAM) == "ENGIE"
    assert b.by_question("I meet Luminus tomorrow about Ringvaart") == "meeting"
    assert b.by_question("What was the highest imbalance price on 3 December?") is None, "facts stay normal Ask"
    # the persona only tips hypothetical product questions; a plain look-ahead stays an outlook
    assert b.choose("What risks do you see for the next 2 weeks?", "market_product_manager") == "outlook"
    assert b.choose("What would happen to aFRR prices if the cap went up?", "market_product_manager") == "impact"
    assert b.choose("What risks do you see for the next 2 weeks?", "stakeholder_manager") == "outlook"
    assert "role" in b.persona_ask("stakeholder_manager") and b.persona_ask("nobody") == {}
    # days
    assert b.resolve_day(KAM, TODAY)[0] == dt.date(2026, 12, 7), "Monday = the most recent Monday"
    assert b.resolve_day("on Thursday", TODAY)[0] == TODAY, "today's weekday is today"
    assert b.resolve_day("on 7 Dec", TODAY)[0] == dt.date(2026, 12, 7)
    assert b.resolve_day("December 30", TODAY)[0] == dt.date(2025, 12, 30), "a future date means last year"
    assert b.resolve_day("2026-11-02", TODAY)[0] == dt.date(2026, 11, 2)
    assert b.resolve_day("yesterday", TODAY)[0] == dt.date(2026, 12, 9)
    assert b.resolve_day("next weeks", TODAY) == (None, "")
    # reference list
    assert b.unit_of("COO 1 T")["group"] == "ENGIE" and b.unit_of("DOEL 2")["group"] == "ENGIE"
    assert b.unit_of("EDF Luminus Seraing GT1")["group"] == "Luminus"
    assert b.unit_of("PLATTE TAILLE 1") is None, "units without a confirmed operator are left out"
    assert b.unit_of("Flémalle NEW")["group"] == "ENGIE", "Flémalle: confirmed by the 30 Sep 2026 decree and ENGIE"
    assert all(u.get("url", "").startswith("https://") for u in b.owners()["units"]), "every row has its source"
    h = b.headings("meeting", "ENGIE")
    assert h["ask"] == "Questions to ask ENGIE" and "{company}" not in "".join(h.values())
    print("selftest_briefs: OK")


if __name__ == "__main__":
    run()
