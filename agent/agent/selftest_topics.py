"""Self-check for the Topics agent: the rules, the date-in-quote check and the visible events. No model calls ($0).
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_topics
"""
import datetime as dt
import os

import psycopg
from psycopg.rows import dict_row

from . import topics

tconn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)           # the module's own row style
conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row)
pats = topics._patterns(tconn)
results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def keys(title, text):
    return {k for k, _, _ in topics.rule_topics(pats, title, text)}


# rules
check("title 'aFRR' -> afrr", "afrr" in keys("New aFRR design note", ""), keys("New aFRR design note", ""))
check("lower-case 'afrr' in title does not match the acronym", "afrr" not in keys("afrr notes", ""))
check("2 text hits are not enough", "congestion" not in keys("x", "congestion and congestion"))
check("3 text hits -> congestion", "congestion" in keys("x", "congestion, redispatch and cross-zonal limits"))
check("'storage' alone is not flexibility", "flexibility" not in keys("x", "gas storage, storage, storage tanks"))
check("'battery storage' x3 -> flexibility",
      "flexibility" in keys("x", "battery storage; battery storage; battery storage"))
check("'REMIT' in a title -> remit", "remit" in keys("REMIT reporting update", ""))
check("'remit' as a verb does not match", "remit" not in keys("We remit the payment", ""))

# date written in the quote
d = dt.date(2026, 12, 17)
check("'until 17 December 2026' holds 17 Dec", topics.date_in_quote(d, "Stakeholders have until 17 December 2026"))
check("'December 17' holds 17 Dec", topics.date_in_quote(d, "comments are due by December 17, 2026"))
check("'17/12/2026' holds 17 Dec", topics.date_in_quote(d, "deadline 17/12/2026"))
check("French '17 décembre' holds 17 Dec", topics.date_in_quote(d, "jusqu'au 17 décembre 2026"))
check("Dutch '17 december' holds 17 Dec", topics.date_in_quote(d, "tot 17 december 2026"))
check("'7 December' does not hold 17 Dec", not topics.date_in_quote(d, "until 7 December 2026"))
check("'in two weeks' does not hold a date", not topics.date_in_quote(d, "within two weeks of publication"))

# visible events: every one is supported, has its date in the quote and is not the document's own publication
rows = conn.execute("SELECT * FROM approved_topic_events").fetchall()
check(f"{len(rows)} visible events, all with their date in the quote",
      all(topics.date_in_quote(r["event_date"], r["quote"]) for r in rows),
      [r["id"] for r in rows if not topics.date_in_quote(r["event_date"], r["quote"])])
hidden = conn.execute("""SELECT count(*) AS n FROM approved_topic_events e
                         WHERE e.event_type = 'publication'
                           AND abs(e.event_date - (e.published_at AT TIME ZONE 'Europe/Brussels')::date) <= 1""")\
    .fetchone()["n"]
check("no event is just the document's own publication date", hidden == 0, hidden)
bad = conn.execute("""SELECT count(*) AS n FROM topic_events WHERE verdict <> 'supported'
                      AND id IN (SELECT id FROM approved_topic_events)""").fetchone()["n"]
check("rejected events are never visible", bad == 0, bad)
up = topics.upcoming(tconn, days=14, today=dt.date(2026, 12, 6))
check("from 6 Dec 2026, the 17 Dec flexibility deadline is upcoming",
      any(r["topic_key"] == "flexibility" and str(r["event_date"]) == "2026-12-17" for r in up), up)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
