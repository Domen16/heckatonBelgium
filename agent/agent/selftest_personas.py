"""Self-check for personas and the personalised relevance engine. No model, no database writes, $0.
The cards below are SYNTHETIC test fixtures (clearly not real events); the registry is the real common/personas.json.
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_personas
"""
import copy
import datetime as dt
import sys

from common import personas as P

from . import relevance as R

results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


reg = P.registry()
NOW = dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone.utc)

# ---------------------------------------------------------------- the registry
check("the registry file is valid", P.validate(copy.deepcopy(reg)) == [], P.validate(copy.deepcopy(reg)))
keys = [p["key"] for p in reg["personas"]]
check("all seven personas are defined", set(keys) == {"market_engineer", "system_engineer", "c2rt_engineer", "market_analyst",
                                                     "market_product_manager", "stakeholder_manager", "regulatory_expert"}, keys)
check("Market Engineer, Market Analyst and Stakeholder Manager come first", keys[:3] == ["market_engineer", "market_analyst", "stakeholder_manager"], keys)
internal = [m for m, v in reg["metrics"].items() if v["availability"] == "requires_authorized_integration"]
check("internal EMS / SCADA metrics exist only as 'requires authorised integration', with no series",
      internal and all("series" not in reg["metrics"][m] for m in internal), internal)
shown = {mid for p in reg["personas"] for w in p["widgets"] for mid in (w.get("params") or {}).get("metrics", [])}
check("no widget shows a metric that is not published", all(reg["metrics"][m]["availability"] == "published" for m in shown))
for k in ("system_engineer", "c2rt_engineer"):
    p = P.persona(k)
    check(f"{k} lists its internal metrics as unavailable",
          any(reg["metrics"][m]["availability"] == "requires_authorized_integration" for m in p["unavailable_metrics"]))

bad = copy.deepcopy(reg)
bad["personas"][0]["default_metrics"].append("frequency_realtime")
check("the validator refuses an internal metric shown as data", any("frequency_realtime" in e for e in P.validate(bad)), P.validate(bad))
bad = copy.deepcopy(reg)
bad["personas"][0]["widgets"].append({"type": "scada_live"})
check("the validator refuses an unknown widget type", any("scada_live" in e for e in P.validate(bad)))
bad = copy.deepcopy(reg)
bad["personas"][1]["key"] = bad["personas"][0]["key"]
check("the validator refuses a duplicate persona key", any("duplicate" in e for e in P.validate(bad)))
bad = copy.deepcopy(reg)
bad["metrics"]["frce"]["series"] = "x"
bad["metrics"]["frce"]["availability"] = "requires_authorized_integration"
check("the validator refuses an internal metric that points at a series", any("frce" in e for e in P.validate(bad)))
check("no persona field grants a permission", all("permissions" not in p and "role" not in p for p in reg["personas"]))

# ---------------------------------------------------------------- relevance (synthetic cards)
ME, SM = P.persona("market_engineer"), P.persona("stakeholder_manager")
me_prof = {"markets": ["balancing_energy"], "countries": ["BE"], "products": ["imbalance"], "companies": [],
           "technologies": [], "topics": ["outages"]}
sm_prof = {"markets": [], "countries": ["BE", "EU"], "products": [], "companies": [42], "technologies": ["storage"],
           "topics": ["network_codes"]}


def card(**kw):
    base = {"id": "test:1", "category": "market", "title": "SYNTHETIC test card", "severity": "info", "status": "verified",
            "happened_at": NOW - dt.timedelta(hours=2), "tags": {"topics": [], "companies": [], "products": []},
            "sources": [], "ref": {}}
    base.update(kw)
    return base


afrr_spike = card(severity="major", tags={"topics": ["afrr"], "companies": [], "products": ["aFRR"]},
                  ref={"series": "entsoe_be_afrr_price_up"})
r = R.score(afrr_spike, ME, me_prof, reg, NOW)
check("a major Belgian aFRR flag is highly relevant to a Market Engineer (market includes aFRR)", r and r["level"] == "high", r)
check("... and says why: role, product, country, significance",
      r and {"responsibility", "products", "geography", "significance"} <= {x["factor"] for x in r["reasons"]}, r and r["reasons"])
check("the product reason names aFRR", r and any("aFRR" in x["text"] for x in r["reasons"] if x["factor"] == "products"))

company_card = card(category="companies", tags={"topics": ["network_codes"], "companies": [42], "products": []})
r_sm = R.score(company_card, SM, sm_prof, reg, NOW, labels={"companies": {42: "SYNTHETIC Co"}, "topics": {"network_codes": "Network codes"}})
r_me = R.score(company_card, ME, me_prof, reg, NOW)
check("a statement by a followed company ranks higher for the Stakeholder Manager than for the Market Engineer",
      r_sm and (r_me is None or r_sm["score"] > r_me["score"]), (r_sm, r_me))
check("the company reason uses the company's name", r_sm and any("SYNTHETIC Co" in x["text"] for x in r_sm["reasons"]))

fin = card(category="financial")
check("a category the role does not weigh, with no personal match, is left out", R.score(fin, ME, me_prof, reg, NOW) is None)

old = card(severity="major", tags={"topics": ["afrr"], "companies": [], "products": ["aFRR"]},
           happened_at=NOW - dt.timedelta(days=10), ref={"series": "entsoe_be_afrr_price_up"})
check("recency: the same event 10 days old scores lower", R.score(old, ME, me_prof, reg, NOW)["score"] < r["score"])
est = dict(afrr_spike, status="estimate")
check("data quality: an estimate scores lower than a verified card and says so",
      R.score(est, ME, me_prof, reg, NOW)["score"] < r["score"]
      and any("estimate" in x["text"] for x in R.score(est, ME, me_prof, reg, NOW)["reasons"]))
fr = card(severity="major", ref={"series": "entsoe_fr_afrr_price_up"}, tags={"topics": ["afrr"], "companies": [], "products": ["aFRR"]})
r_fr = R.score(fr, ME, me_prof, reg, NOW)
check("geography: a French-only card is weighted down and the reason says it is outside my countries",
      r_fr["score"] < r["score"] and any(x["effect"] == "-" and x["factor"] == "geography" for x in r_fr["reasons"]))
check("regions are read off a series key, a zone and a publisher",
      R.card_regions(card(ref={"series": "gi_nl_price_da"})) == {"NL"} and R.card_regions(card(ref={"zone": "BE"})) == {"BE"}
      and "EU" in R.card_regions(card(sources=[{"publisher": "ACER"}])))
due = card(category="regulatory", severity="notable", happened_at=NOW + dt.timedelta(days=3),
           tags={"topics": ["network_codes"], "companies": [], "products": []})
rd = R.score(due, SM, sm_prof, reg, NOW)
check("an upcoming deadline counts as current and reads 'due in 3 days'", rd and any("due in 3 days" in x["text"] for x in rd["reasons"]), rd)

many = [card(id=f"test:{i}", title=f"SYNTHETIC {i}", severity="major", tags={"topics": ["afrr"], "companies": [], "products": ["aFRR"]},
             ref={"series": "imbalance_price"}) for i in range(10)]
many.append(card(id="test:o", category="outages", title="SYNTHETIC outage", tags={"topics": ["outages"], "companies": [], "products": []},
                 ref={"zone": "BE"}))
ranked = R.rank(many, ME, me_prof, reg, NOW, limit=5)
check("rank: one busy category cannot fill the whole top (at most 4 per category first)",
      any(c["category"] == "outages" for c in ranked), [c["category"] for c in ranked])
check("rank: duplicates of the same event are shown once",
      len(R.rank([afrr_spike, dict(afrr_spike)], ME, me_prof, reg, NOW)) == 1)
check("rank: the score order is kept within the result", all(
    a["relevance"]["score"] >= b["relevance"]["score"] for a, b in zip(ranked[:4], ranked[1:4])))

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
