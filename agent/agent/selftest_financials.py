"""Self-check for the Financial agent: the code checks on facts, periods, companies, routing and the visible facts.
No model calls ($0). Uses the saved Elia Group Q3 2026 statement (fixtures/) as the document text.
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_financials
"""
import os
import pathlib

import psycopg
from psycopg.rows import dict_row

from . import cards, financials as fin, router

tconn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row)
names = fin.company_names(tconn)
TEXT = (pathlib.Path(__file__).parent / "fixtures" / "elia_group_q3_2026_statement.txt").read_text(encoding="utf-8")
TITLE = "Quarterly statement: Elia Group Q3 2026"
results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def run(f, title=TITLE, text=TEXT):
    return fin.check(f, names=names, title=title, text=text)


capex = {"company": "Elia Group", "metric": "capex", "status": "guidance", "value": 1.7, "unit": "EUR billion",
         "value_text": None, "period": "2026", "title": "Belgium capex 2026",
         "quote": "planning to invest approximately €1.7 billion in 2026"}
check("the fixture holds the Q3 statement", "€1.7 billion" in TEXT and "€6.5bn" in TEXT)
row, verdict, reason = run(capex)
check("a correct fact passes all code checks", verdict is None, (verdict, reason))
check("'Elia Group' is linked to the tracked company Elia", row["company_id"] is not None
      and row["company_id"] == fin.link_company(names, "Elia"), row["company_id"])
check("a value not as written is refused (1.7 billion -> 1700 million)",
      run({**capex, "value": 1700, "unit": "EUR million"})[1] == "number_not_in_quote")
check("a wrong scale is refused (1.7 EUR million)", run({**capex, "unit": "EUR million"})[1] == "number_not_in_quote")
check("a wrong currency is refused (1.7 USD billion)", run({**capex, "unit": "USD billion"})[1] == "number_not_in_quote")
check("'€6.5bn' holds 6.5 EUR billion", fin.value_in(6.5, "EUR billion", "Progress towards the €6.5bn 2026 programme"))
check("'1.7 m' is not 1.7 billion", not fin.value_in(1.7, "EUR billion", "€1.7 m in 2026"))
check("a quote not in the text is refused",
      run({**capex, "quote": "planning to invest approximately €2.7 billion in 2026 and more"})[1] == "quote_not_found")
check("a period whose year is not written is refused", run({**capex, "period": "2027"})[1] == "period_not_written")
check("'Q3 2026' passes when the title says Q3 2026", fin.period_written("Q3 2026", "x", TITLE))
check("'H1 2026' needs H1 / first half written", not fin.period_written("H1 2026", "in 2026", TITLE))
check("'first half of 2026' holds H1 2026", fin.period_written("H1 2026", "in the first half of 2026"))
check("a company not named is refused", run({**capex, "company": "TenneT"})[1] == "company_not_named")
check("a metric outside the list is refused", run({**capex, "metric": "share_price"})[1] == "bad")
check("a revenue fact without a number is refused",
      run({**capex, "metric": "revenue", "value": None, "unit": None})[1] == "number_not_in_quote")
rng = {"company": "Elia Group", "metric": "net_profit", "status": "guidance", "value": 730, "unit": "EUR million",
       "value_text": "730-760", "period": "FY2026", "title": "Net profit guidance 2026",
       "quote": "Elia Group upgrades its full-year guidance and now expects net profit Elia Group share to be in a "
                "range of €730 million to €760 million"}
check("a range written as '€730 million to €760 million' passes", run(rng, text=TEXT + " " + rng["quote"])[1] is None,
      run(rng, text=TEXT + " " + rng["quote"])[1:])
check("the code finds the range written around a value", fin.written_range(730, rng["quote"]) == "730-760",
      fin.written_range(730, rng["quote"]))
check("a single value finds no range", fin.written_range(1.7, capex["quote"]) is None)
got = run({**rng, "value_text": None, "status": "reported"}, text=TEXT + " " + rng["quote"])
check("a range given as one end is kept as the whole range", got[1] is None and got[0]["value_text"] == "730-760",
      (got[1], got[0]["value_text"]))
check("'expects ... guidance' makes a 'reported' fact guidance", got[0]["status"] == "guidance", got[0]["status"])
check("the verifier is told it is a range", "a range of 730-760 EUR million" in fin.sentence("Elia Group", TITLE, got[0]),
      fin.sentence("Elia Group", TITLE, got[0]))
check("a range with a wrong end is refused",
      run({**rng, "value_text": "730-780"}, text=TEXT + " " + rng["quote"])[1] == "number_not_in_quote")
check("a number in the fact title not in the quote or document title is refused",
      run({**capex, "title": "Belgium capex of 2.1 billion"})[1] == "number_not_in_quote")

# documents and routing
check("financial terms are counted", fin.fin_hits("Revenue rose; EBITDA and net profit too; dividend kept") >= 4)
check("an ordinary article has few financial terms", fin.fin_hits("The heat pump was installed last week.") == 0)
intents, _ = router.by_rules("What was Elia Group's net profit guidance for 2026?", [], [])
check("'net profit guidance' routes to financial", "financial" in intents, intents)
intents, _ = router.by_rules("What was the imbalance price at 14:00 yesterday?", [], [])
check("a price question does not route to financial", "financial" not in intents, intents)

# visible facts
rows = conn.execute("SELECT * FROM approved_fin_facts").fetchall()
check(f"{len(rows)} visible facts, each value written in its quote",
      all(r["value"] is None or fin.value_in(r["value"], r["unit"], r["quote"]) for r in rows),
      [r["id"] for r in rows if r["value"] is not None and not fin.value_in(r["value"], r["unit"], r["quote"])])
bad = conn.execute("""SELECT count(*) AS n FROM fin_facts WHERE verdict <> 'supported'
                      AND id IN (SELECT id FROM approved_fin_facts)""").fetchone()["n"]
check("rejected facts are never visible", bad == 0, bad)
cs = cards.financial(tconn, 500)
check("one card per visible fact, all verified", len(cs) == len(rows) and all(c["status"] == "verified" for c in cs),
      (len(cs), len(rows)))

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
