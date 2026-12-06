"""Tests tools + citation checking with no model call (costs $0).
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_offline
"""
import json
import os

import psycopg

from . import citations, tools

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
seen = tools.Seen()

out, s = tools.run(conn, "top_values", '{"predicate":"imbalance_price","start_date":"2026-12-03","order":"highest","limit":2}')
seen |= s
rows = json.loads(out)["rows"]
top, second = rows[0]["claim_id"], rows[1]["claim_id"]           # 780.8 and 700.0
print("top_values ->", out[:200])

out, s = tools.run(conn, "daily_stats",
                   '{"predicate":"imbalance_price","start_date":"2026-12-01","end_date":"2026-12-04"}')
seen |= s
print("bad args   ->", tools.run(conn, "top_values", '{"predicate":"nope"}')[0])

out, s = tools.run(conn, "search_documents", '{"query":"record day-ahead price Belgium June 2026"}')
seen |= s
docs = json.loads(out)["rows"]
print("search_documents ->")
for d in docs:
    print(f"   doc:{d['chunk_id']}  sim={d['similarity']}  {d['publisher']}  {d['published']}  {d['title'][:70]}")
doc = docs[0]["chunk_id"]

fake = (f"The highest price on Dec 3 was 780.8 EUR/MWh [claim:{top}].\n"
        "Prices were high because of wind.\n"                               # no number -> kept
        "The average was 999 EUR/MWh.\n"                                     # no cite -> dropped
        "It peaked at 14:00 [claim:99999999].\n"                             # invented id -> dropped
        f"Second highest was 780.8 EUR/MWh [claim:{second}].\n"              # swapped id -> dropped
        "The Dec 1 average was 202.16 EUR/MWh. [source:6]\n"                 # cite after period -> kept
        "The Dec 2 average was 333.33 EUR/MWh [source:6].\n"                 # not from a tool -> dropped
        f"CREG reports a record price of 1,038.25 EUR/MWh on 24 June 2026 [doc:{doc}].\n"  # in chunk -> kept
        f"CREG says the price reached 2,500 EUR/MWh [doc:{doc}].")           # not in chunk -> dropped
text, dropped, used = citations.check(conn, fake, seen)
print("\nKEPT:\n" + text)
print("\nDROPPED:\n" + "\n".join(dropped))
print("\nSOURCES:\n" + citations.sources_footer(conn, used))
