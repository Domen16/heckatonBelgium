"""Selftest: Strategic Impact Intelligence. No model calls, $0.

  python -m agent.selftest_strategy
Pure checks on fixed cards (impact rules, grouping, risk / opportunity, narrative checks), then one build() on the
live database: every item must rest on verified cards with sources, and say why it was rated as it was.
"""
from __future__ import annotations

import datetime as dt
import os
import sys

import psycopg

from . import strategy as S

NOW = dt.datetime(2026, 12, 8, 12, tzinfo=S.UTC)


def card(i, category, kind, title, text="", severity="notable", days=-3, topics=(), companies=(), pub="CREG",
         headline=None):
    return {"id": f"{category}:{kind}:{i}", "category": category, "kind": kind, "title": title, "headline": headline,
            "text": text, "severity": severity, "status": "verified", "happened_at": NOW + dt.timedelta(days=days),
            "tags": {"topics": list(topics), "companies": list(companies), "products": []},
            "sources": [{"publisher": pub, "url": f"https://example.org/{i}", "published_at": None}], "ref": {}}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    fails = 0

    def check(name, cond, detail=""):
        nonlocal fails
        fails += not cond
        print(f"{'ok  ' if cond else 'FAIL'} {name}" + (f": {detail}" if detail and not cond else ""))

    tender = card(1, "infrastructure", "procurement_cn-standard", "Belgium – Transformer substation",
                  "Elia: supply of 380 kV transformers. CPV 31170000.", headline="deadline in 5 days", pub="TED")
    areas, depts = S.impact_of(tender, set())
    check("tender -> procurement, CAPEX, project delivery, infrastructure",
          {"procurement", "capex_opex", "project_delivery", "infrastructure"} <= set(areas), str(areas))
    check("tender -> Procurement function", "Procurement" in depts)
    flag = card(2, "market", "market_flag", "aFRR price up: unusually high day", topics=["afrr"], pub="ENTSO-E")
    check("aFRR flag -> OPEX via balancing", "capex_opex" in S.impact_of(flag, {"afrr"})[0])
    check("routine daily statistic is not picked", not S.relevant(dict(flag, kind="market_day"), NOW, 45))
    check("old card is not picked", not S.relevant(dict(flag, happened_at=NOW - dt.timedelta(days=90)), NOW, 45))
    check("unverified card is not picked", not S.relevant(dict(tender, status="estimate"), NOW, 45))

    cons = card(3, "regulatory", "consultation_open", "ACER consultation on flexibility needs", days=9,
                topics=["flexibility"], pub="ACER")
    pos = card(4, "companies", "company_position", "smartEn on flexibility", "smartEn supports demand response",
               topics=["flexibility"], companies=[383], pub="smartEn", headline="supports")
    tech = card(5, "technology", "tech_capacity", "Storage: 2 GW battery fleet", topics=["flexibility"],
                pub="pv magazine", severity="info")
    picked = []
    for c in (tender, flag, cons, pos, tech):
        c["_topics"], c["_topics_kw"] = set(c["tags"]["topics"]), False
        c["_impact"], c["_depts"] = S.impact_of(c, c["_topics"])
        picked.append(c)
    groups = S.clusters(picked, NOW)
    flex = [g for g in groups if g["key"] == "topic:flexibility"]
    check("3 cards on one topic from 3 agents and publishers -> one pattern", len(flex) == 1)
    check("a grouping is labelled inferred, not a cause",
          flex and flex[0]["links"][0]["status"] == "inferred" and "not a cause" in flex[0]["links"][0]["why"])
    cl = S.classify([cons, pos, tech], NOW)
    check("open consultation + support -> opportunity", cl["kind"] == "opportunity", cl["kind"])
    check("deadline within 14 days -> horizon now", cl["horizon"] == "now", cl["horizon"])
    check("3 publishers, 3 agents -> high confidence", cl["confidence"] == "high", cl["confidence"])
    outage = card(6, "outages", "outage_forced", "COO 1 T: forced outage", "158 MW unavailable", pub="Elia")
    check("forced outage -> risk", S.classify([outage], NOW)["kind"] == "risk")
    check("every rating says why", all(cl["rationale"].get(k) for k in ("kind", "severity", "confidence", "horizon")))

    alias = {"C1": cons["id"], "C2": pos["id"]}
    by_id = {cons["id"]: cons, pos["id"]: pos}
    good = {"why": "This may shape how flexibility is assessed [C1].", "next": "Regulators could ask TSOs for data [C1].",
            "consider": [{"department": "Regulatory affairs", "action": "Review the consultation scope and deadline [C1]"}]}
    check("good narrative passes", S.check_narrative(good, alias, by_id, list(S.DEPARTMENTS)) is None,
          str(S.check_narrative(good, alias, by_id, list(S.DEPARTMENTS))))
    bad_num = dict(good, why="This may cost 40 million [C1].")
    check("new number is rejected", S.check_narrative(bad_num, alias, by_id, list(S.DEPARTMENTS)) is not None)
    bad_fact = dict(good, why="This will change flexibility rules [C1].")
    check("certain wording is rejected", S.check_narrative(bad_fact, alias, by_id, list(S.DEPARTMENTS)) is not None)
    bad_dept = dict(good, consider=[{"department": "Elia Board", "action": "Review the consultation scope [C1]"}])
    check("unknown department is rejected", S.check_narrative(bad_dept, alias, by_id, list(S.DEPARTMENTS)) is not None)
    no_cite = dict(good, consider=[{"department": "Regulatory affairs", "action": "Review the consultation scope now"}])
    check("uncited action is rejected", S.check_narrative(no_cite, alias, by_id, list(S.DEPARTMENTS)) is not None)
    check("bare card labels are bracketed, CO2 is not a label",
          S.bracket_labels("may matter (C3, C4 and C5); CO2 and C12") == "may matter [C3][C4][C5]; CO2 and [C12]",
          S.bracket_labels("may matter (C3, C4 and C5); CO2 and C12"))
    check("narrative key ignores card order", S.narrative_key(["a", "b"]) == S.narrative_key(["b", "a"]))

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        items, n = S.build(conn, 45)
        print(f"     live build: {n} cards -> {len(items)} items")
        check("live: every item has evidence with a source",
              all(i["evidence"] and all(e["sources"] for e in i["evidence"]) for i in items))
        check("live: every evidence card is verified", all(e["status"] == "verified" for i in items for e in i["evidence"]))
        check("live: every item names its impact rules", all(i["impact"] and all(i["impact"].values()) for i in items))
        check("live: items are best first", all(a["score"] >= b["score"] for a, b in zip(items, items[1:])))
        check("live: no duplicate evidence sets", len({frozenset(e["id"] for e in i["evidence"]) for i in items})
              == len(items))
        shown = conn.execute("""SELECT count(*) FROM current_strategy_items i JOIN strategy_narratives n
                                ON n.key = i.narrative_key WHERE n.status <> 'checked' AND i.why IS NOT NULL""").fetchone()[0]
        check("live: a rejected narrative is never shown", shown == 0)
    print("PASS" if not fails else f"{fails} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
