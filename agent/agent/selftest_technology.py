"""Self-check for the Technology agent: the rules, the code checks on signals, the regions and the visible signals.
No model calls ($0).
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_technology
"""
import datetime as dt
import os

import psycopg
from psycopg.rows import dict_row

from . import cards, router, technology as tech, topics

tconn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row)
keys = tech.tech_keys(tconn)
pats = {k: v for k, v in topics._patterns(tconn).items() if k in keys}
results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def placed(title, text=""):
    return {k for k, _, _ in topics.rule_topics(pats, title, text)}


# the technology list
check("7 technologies under 'technology'", set(keys) == {"storage", "hydrogen", "offshore_hvdc", "solar",
                                                         "electrification", "grid_tech", "nuclear"}, keys)

# rules
check("title 'battery storage' -> storage", "storage" in placed("Belgium's largest battery storage plant opens"))
check("'gas storage' is not energy storage", "storage" not in placed("x", "gas storage, gas storage, gas storage"))
check("German 'Wasserstoff' in title -> hydrogen", "hydrogen" in placed("Netz für Wasserstoff genehmigt"))
check("'HVDC' in title -> offshore_hvdc", "offshore_hvdc" in placed("New HVDC link to Denmark"))
check("lower-case 'hvdc' does not match the acronym", "offshore_hvdc" not in placed("hvdc"))
check("'heat pumps' x3 -> electrification",
      "electrification" in placed("x", "heat pumps; heat pump sales; heat pumps"))
check("'SMR' in title -> nuclear", "nuclear" in placed("First SMR licence"))

# code checks on a proposed signal
TEXT = ("Elia connected the 200 MW battery storage site in Ruien on 3 March 2026. The grid project cost EUR 120 million. "
        "Germany plans 10 GW of electrolysers by 2030, said the ministry.")
TITLE = "Battery storage news"


def run(sig):
    return tech.check(sig, keys=keys, pats=pats, title=TITLE, text=TEXT)


good = {"kind": "milestone", "tech": "storage", "stage": "operational", "project": None, "value": 200, "unit": "MW",
        "title": "Elia connects 200 MW battery site", "date": "2026-03-03",
        "quote": "Elia connected the 200 MW battery storage site in Ruien on 3 March 2026."}
row, verdict, reason = run(good)
check("a correct signal passes all code checks", verdict is None, (verdict, reason))
check("regions from the quote: 'Elia' -> BE", row["regions"] == ["BE"], row["regions"])
check("a quote not in the text is refused",
      run({**good, "quote": "Elia connected the 300 MW battery storage site in Ruien today."})[1] == "quote_not_found")
row, verdict, _ = run({**good, "value": 250})
check("a value not in the quote is dropped, the signal stays", verdict is None and row["value"] is None, row["value"])
row, verdict, _ = run({**good, "value": 0.2, "unit": "GW"})
check("a converted value (200 MW -> 0.2 GW) is dropped", verdict is None and row["value"] is None, row["value"])
check("a number in the title not in the quote is refused",
      run({**good, "title": "Elia connects 250 MW battery"})[1] == "number_not_in_quote")
row, verdict, _ = run({**good, "date": "2026-03-04"})
check("a date not in the quote is dropped, the signal stays", verdict is None and row["event_date"] is None,
      (verdict, row["event_date"]))
h2 = {"kind": "policy", "tech": "hydrogen", "stage": "planned", "project": None, "value": 10, "unit": "GW",
      "title": "Germany plans 10 GW of electrolysers", "date": "2030",
      "quote": "Germany plans 10 GW of electrolysers by 2030, said the ministry."}
row, verdict, reason = run(h2)
check("a year written in the quote is accepted (precision year)",
      verdict is None and row["date_precision"] == "year", (verdict, reason))
check("regions: 'Germany' -> DE", row["regions"] == ["DE"], row["regions"])
check("a year not in the quote is dropped", run({**h2, "date": "2031"})[0]["event_date"] is None)
check("a wrong technology is replaced by the one the quote names",
      run({**h2, "tech": "nuclear"})[0]["tech_key"] == "hydrogen")
r = tech.check({**h2, "quote": "The grid project cost EUR 120 million.", "value": 120, "unit": "EUR million",
                "title": "Project cost", "date": None}, keys=keys, pats=pats, title="News", text=TEXT)
check("a technology named neither in quote nor title is refused", r[1] == "not_named", r[1:])
row, verdict, _ = run({**good, "project": "Ruien II"})
check("a project name not in the document is dropped", verdict is None and row["project"] is None, row["project"])
r = tech.check({**h2, "quote": "The grid project cost EUR 120 million.", "value": 120, "unit": "EUR million",
                "title": "Project cost", "date": None}, keys=keys, pats=pats, title="CREG annual report", text=TEXT,
               doc_techs=["nuclear"])
check("a fact in a nuclear-tagged report that names no technology is refused", r[1] == "not_named", r[1:])
check("a project name in the document is accepted", run({**good, "project": "Ruien"})[1] is None)
cost = {"kind": "cost", "tech": "storage", "value": 120, "unit": "EUR million", "title": "Project cost",
        "date": None, "quote": "The grid project cost EUR 120 million."}
check("'EUR 120 million' with unit 'EUR million' passes", run(cost)[1] is None, run(cost)[2])
check("an unknown kind is refused", run({**good, "kind": "rumour"})[1] == "bad")
pts = {"kind": "capacity", "tech": "storage", "value": 200, "unit": "sites", "title": "200 sites",
       "date": None, "quote": "Elia connected the 200 MW battery storage site in Ruien on 3 March 2026."}
check("a unit outside the list must be written in the quote", run(pts)[0]["value"] is None)

app = {"kind": "innovation", "tech": "electrification", "value": None, "unit": None, "date": None,
       "title": "Voice assistant in the app", "quote": "Elia connected the 200 MW battery storage site in Ruien"}
check("grid terms: a battery site in MW passes", tech.grid_relevant(good["quote"]))
check("grid terms: a car's 300 kW power output does not",
      not tech.grid_relevant("The BMW iX was available in three power outputs: 300, 400, and 485 kW."))
check("grid terms: a car model or an app feature does not",
      not tech.grid_relevant("BMW accelerates rollout of the Neue Klasse platform",
                             "Electra Voice will be available via Apple CarPlay and Android Auto"))
check("grid terms: 'safe storage of batteries' in a warehouse does not",
      not tech.grid_relevant("One key focus area is the safe storage and transportation of lithium-ion batteries."))
check("a job offer is skipped before the model", bool(tech.SKIP_TITLES.search("We are recruiting a Policy Officer")))
r = tech.check({"kind": "capacity", "tech": "hydrogen", "value": None, "unit": None, "date": None,
                "title": "Stadium solar", "quote": "the stadium adds solar panels and 3 MW of battery storage"},
               keys=keys, pats=pats, title="Commissioner discusses hydrogen",
               text="the stadium adds solar panels and 3 MW of battery storage")
check("the technology named in the quote wins over the title's", r[0]["tech_key"] in ("solar", "storage"), r[0]["tech_key"])
check("grid terms: German 'Netzanschluss' passes", tech.grid_relevant("Der Netzanschluss verzögert sich"))
check("grid terms: French 'raccordement' passes", tech.grid_relevant("le raccordement au réseau"))

# number formats
check("'1.038,5' holds 1038.5", tech.number_in(1038.5, "about 1.038,5 MWh"))
check("'2 000' holds 2000", tech.number_in(2000, "some 2 000 chargers"))
check("'1,5' holds 1.5", tech.number_in(1.5, "1,5 GW"))
check("'15' does not hold 1.5", not tech.number_in(1.5, "15 GW"))

# month dates
check("'March 2026' holds 2026-03 (month)", tech.date_in_quote(dt.date(2026, 3, 1), "month", "in March 2026 the"))
check("German 'März 2026' holds 2026-03", tech.date_in_quote(dt.date(2026, 3, 1), "month", "im März 2026"))
check("'May 2026' does not hold 2026-03", not tech.date_in_quote(dt.date(2026, 3, 1), "month", "in May 2026"))

# routing
intents, _ = router.by_rules("What is new in battery storage in Belgium?", [], [])
check("'battery storage' routes to technology", "technology" in intents, intents)
intents, _ = router.by_rules("What was the imbalance price at 14:00 yesterday?", [], [])
check("a price question does not route to technology", "technology" not in intents, intents)

# visible signals: supported, latest version, code checks hold
rows = conn.execute("SELECT * FROM approved_tech_signals").fetchall()
check(f"{len(rows)} visible signals, each value written in its quote",
      all(r["value"] is None or tech.number_in(r["value"], r["quote"]) for r in rows),
      [r["id"] for r in rows if r["value"] is not None and not tech.number_in(r["value"], r["quote"])])
check("each visible date is written in its quote",
      all(r["event_date"] is None or tech.date_in_quote(r["event_date"], r["date_precision"], r["quote"])
          for r in rows))
bad = conn.execute("""SELECT count(*) AS n FROM tech_signals WHERE verdict <> 'supported'
                      AND id IN (SELECT id FROM approved_tech_signals)""").fetchone()["n"]
check("rejected signals are never visible", bad == 0, bad)
cs = cards.technology(tconn, 200)
check("one card per visible signal, all verified", len(cs) == min(len(rows), 200)
      and all(c["status"] == "verified" for c in cs), (len(cs), len(rows)))

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
