"""Self-check for the Geopolitical agent: the rules, the code checks on signals, countries, severity, routing and the
visible signals. No model calls ($0).
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_geopolitics
"""
import os

import psycopg
from psycopg.rows import dict_row

from . import cards, geopolitics as geo, router, technology as tech, topics, tools

tconn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row)
keys = geo.theme_keys(tconn)
pats = geo._pats(tconn, keys)
results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def placed(title, text=""):
    return {k for k, _, _ in topics.rule_topics(pats, title, text)}


# the theme list
check("6 themes under 'geopolitics'", set(keys) == {"gas_supply", "sanctions_trade", "supply_chain",
                                                    "infrastructure_security", "conflict", "energy_security"}, keys)
check("every theme has a fixed 'why it matters'", set(geo.WHY) == set(keys), set(keys) - set(geo.WHY))

# rules
check("title 'Russian LNG' -> gas_supply", "gas_supply" in placed("EU bans Russian LNG from 2027"))
check("'LNG' acronym is case-sensitive", "gas_supply" not in placed("lng"))
check("CREG network tariffs are not trade tariffs", "sanctions_trade" not in placed("Tariff methodology",
                                                                                     "tariff tariff tariffs"))
check("French 'sanction' (a fine) is not sanctions", "sanctions_trade" not in placed("x", "sanction sanction sanction"))
check("domestic 'stockage de gaz' tariffs are not gas geopolitics",
      "gas_supply" not in placed("Méthodologie tarifaire pour le stockage de gaz"))
check("'subsea cable' in title -> infrastructure_security",
      "infrastructure_security" in placed("Subsea cable damaged in the Baltic"))
check("German 'Cyberangriff' -> infrastructure_security", "infrastructure_security" in placed("Cyberangriff auf Netz"))
check("'Strait of Hormuz' x3 -> conflict", "conflict" in placed("x", "Strait of Hormuz; Hormuz; Red Sea"))
check("'REPowerEU' in title -> energy_security", "energy_security" in placed("REPowerEU one year on"))

# countries and actors (code, not the model)
check("Elia + Russia -> BE, RU", {"BE", "RU"} <= set(geo.regions_of("Elia warns about Russian gas")))
check("'US' as a word -> US, 'us' the pronoun does not", "US" in geo.regions_of("US LNG exports rose")
      and "US" not in geo.regions_of("let us see the grid"))
check("Red Sea -> MIDEAST", "MIDEAST" in geo.regions_of("shipping in the Red Sea"))
check("Norwegian -> NO", "NO" in geo.regions_of("Norwegian gas flows"))

# code checks on a proposed signal
TEXT = ("The EU adopted its 20th sanctions package on 14 March 2026, banning Russian LNG imports. Russian LNG still "
        "made up 17% of EU LNG imports in 2025, the Commission said. The summit also discussed tourism.")
TITLE = "EU adopts sanctions package against Russian LNG"


def run(sig):
    return geo.check(sig, keys=keys, pats=pats, title=TITLE, text=TEXT, doc_themes=["sanctions_trade"])


good = {"kind": "measure", "theme": "sanctions_trade", "title": "EU bans Russian LNG imports in 20th package",
        "value": None, "unit": None, "date": "2026-03-14",
        "quote": "The EU adopted its 20th sanctions package on 14 March 2026, banning Russian LNG imports."}
row, verdict, reason = run(good)
check("a correct signal passes all code checks", verdict is None, (verdict, reason))
check("countries from code: EU, RU", {"EU", "RU"} <= set(row["regions"]), row["regions"])
check("the date written in the quote is kept", str(row["event_date"]) == "2026-03-14", row["event_date"])
check("a quote not in the text is refused",
      run({**good, "quote": "The EU adopted its 21st sanctions package today, banning all Russian gas."})[1]
      == "quote_not_found")
check("a number in the title that is not in the quote is refused",
      run({**good, "title": "EU bans 40 bcm of Russian LNG"})[1] == "number_not_in_quote")
sup = {"kind": "supply", "theme": "gas_supply", "title": "Russian LNG share of EU LNG imports", "value": 17,
       "unit": "%", "date": "2025",
       "quote": "Russian LNG still made up 17% of EU LNG imports in 2025, the Commission said."}
row, verdict, _ = run(sup)
check("a value written in the quote is kept (17 %)", verdict is None and row["value"] == 17, (verdict, row["value"]))
row, _, _ = run({**sup, "value": 0.17})
check("a converted value (0.17 for 17%) is dropped, never stored", row["value"] is None, row["value"])
row, _, _ = run({**sup, "date": "2025-06"})
check("a month not written in the quote is dropped", row["event_date"] is None, row["event_date"])
off = {**good, "theme": "sanctions_trade", "quote": "The summit also discussed tourism.", "title": "Summit on tourism"}
check("a quote without an energy link is refused (short/off-topic)", run(off)[1] in ("off_topic", "quote_not_found"))
check("a theme outside the list is refused", run({**good, "theme": "elections", "kind": "event"})[1] in (None, "bad")
      and run({**good, "kind": "opinion"})[1] == "bad")
check("LNG as ship fuel is refused", geo.check({**good, "theme": "gas_supply", "kind": "agreement",
      "quote": "The EU adopted its 20th sanctions package on 14 March 2026, banning Russian LNG imports.",
      "title": "LNG dual-fuel containership order"}, keys=keys, pats=pats, title=TITLE, text=TEXT)[1] == "off_topic")
check("bcm unit: 'billion cubic metres' holds bcm", geo.unit_in("bcm", "40 billion cubic metres of gas"))

# v3 code checks (late_check), from the review of the v2 signals
lc = geo.late_check
check("a cyber attack on a battery maker's offices is not grid security",
      lc("infrastructure_security", "event", "LG Energy Solution detected a cyberattack on its corporate systems",
         "Cyberattack on LG Energy Solution")[0] == "off_topic")
check("'vom Netz genommen' (taken offline) is not a grid",
      lc("infrastructure_security", "risk", "die LG-Gruppe habe Systeme vom Netz genommen", "network shutdown")[0]
      == "off_topic")
check("a subsea cable cut is grid security",
      lc("infrastructure_security", "event", "A subsea power cable between Finland and Estonia was damaged",
         "Baltic cable damaged") == (None, None))
check("a supply figure without a number is refused",
      lc("gas_supply", "supply", "Better use of interconnectors will strengthen our energy security", "x")[0]
      == "not_supported")
check("a year alone is not a supply figure",
      lc("gas_supply", "supply", "The EU-Russia LNG ban that takes effect in January 2027 matters", "x")[0]
      == "not_supported")
check("'two cargoes a day' is a supply figure",
      lc("gas_supply", "supply", "QatarEnergy has been loading two cargoes a day since December", "x") == (None, None))
check("an analyst forecast is not a supply figure",
      lc("gas_supply", "supply", "Analysts expect EU LNG imports to reach 150 bcm next year", "x")[0]
      == "not_supported")
check("the month 'May' is not a forecast word",
      lc("gas_supply", "supply", "Storage was 45% full in May, the operator said", "x") == (None, None))
check("a page breadcrumb is refused",
      lc("energy_security", "risk", "Home > Energy > Security of supply > Gas", "x")[0] == "not_supported")
check("an indicator definition is refused",
      lc("infrastructure_security", "event", "annual number of cyber-attacks with significant operational impact on "
         "the electricity sector", "x")[0] == "not_supported")
check("visible signals pass today's code checks (recheck applied)",
      all(geo.late_check(r["theme_key"], r["kind"], r["quote"], r["title"]) == (None, None)
          for r in conn.execute("SELECT * FROM approved_geo_signals").fetchall()))

# severity (code)
check("infrastructure event naming Belgium is major", geo.severity("infrastructure_security", "event", ["BE"]) == "major")
check("an EU measure is notable", geo.severity("sanctions_trade", "measure", ["EU", "RU"]) == "notable")
check("a far-away supply figure is info", geo.severity("gas_supply", "supply", ["US", "QA"]) == "info")

# routing
for q in ("How do EU sanctions against Russia affect gas supply?", "Any sabotage of subsea cables in the North Sea?",
          "What is the geopolitical risk for Elia?"):
    intents, _ = router.by_rules(q, [], [])
    check(f"'{q[:40]}...' routes to geopolitics", "geopolitics" in intents, intents)
intents, _ = router.by_rules("What was the imbalance price at 14:00 yesterday?", [], [])
check("a price question does not route to geopolitics", "geopolitics" not in intents, intents)
check("the Ask tool is registered", "geopolitical_signals" in tools.RUNNERS
      and any(t["function"]["name"] == "geopolitical_signals" for t in tools.SCHEMAS))

# visible signals: supported, latest version, code checks hold
rows = conn.execute("SELECT * FROM approved_geo_signals").fetchall()
check(f"{len(rows)} visible signals, each value written in its quote",
      all(r["value"] is None or tech.number_in(r["value"], r["quote"]) for r in rows),
      [r["id"] for r in rows if r["value"] is not None and not tech.number_in(r["value"], r["quote"])])
check("each visible date is written in its quote",
      all(r["event_date"] is None or tech.date_in_quote(r["event_date"], r["date_precision"], r["quote"])
          for r in rows))
check("each visible quote touches energy", all(geo.energy_relevant(r["quote"], r["title"]) for r in rows))
bad = conn.execute("""SELECT count(*) AS n FROM geo_signals WHERE verdict <> 'supported'
                      AND id IN (SELECT id FROM approved_geo_signals)""").fetchone()["n"]
check("rejected signals are never visible", bad == 0, bad)
cs = cards.geopolitics(tconn, 200)
check("one card per visible signal, all verified, each with why it matters",
      len(cs) == min(len(rows), 200) and all(c["status"] == "verified" and c["ref"]["why_it_matters"] for c in cs),
      (len(cs), len(rows)))

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
