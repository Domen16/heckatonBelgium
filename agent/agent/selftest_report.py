"""Self-check for the Reporting & Recommendation agent. No model calls ($0); builds a DRY-RUN edition (nothing stored)
and checks the register and append-only rules on the live database.
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_report
"""
import os

import psycopg

from . import report as rp

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


# keys and text
k1 = rp.rec_key("Procurement", "Review the HVDC timelines [card:x:1].")
check("the key ignores case and punctuation", k1 == rp.rec_key("procurement", "review the HVDC timelines  [card:x:1]"))
check("a different department is a different recommendation", k1 != rp.rec_key("Finance", "Review the HVDC timelines"))
check("citations are stripped for reading", rp.plain("Assess X [card:a:1][card:b:2].") == "Assess X.")
_, _, acts = rp.strategy(conn)
sql_keys = {k for (k,) in conn.execute("SELECT key FROM recommendation_status WHERE supported")}
check("Python key == SQL key (every action of the latest run is 'supported' in the view)",
      all(rp.rec_key(a["department"], a["action"]) in sql_keys for a in acts
          if conn.execute("SELECT 1 FROM recommendations WHERE key = %s",
                          (rp.rec_key(a["department"], a["action"]),)).fetchone()))

# a dry-run edition
n_before = conn.execute("SELECT count(*) FROM reports").fetchone()[0]
r = rp.build(conn, "week", dry=True)
check("a dry run stores nothing", conn.execute("SELECT count(*) FROM reports").fetchone()[0] == n_before)
check("every area is listed, with a note when empty",
      [s["key"] for s in r["areas"]] == list(rp.AREAS) and all(s["count"] or s["note"] for s in r["areas"]))
cards = [c for s in r["areas"] for c in s["cards"]] + r["top"] + r["coming_up"]
check(f"{len(cards)} cards shown, all verified", all(c["status"] == "verified" for c in cards))
check("every shown card has a source", all(c["sources"] for c in cards),
      [c["id"] for c in cards if not c["sources"]][:5])
import datetime as dt  # noqa: E402
start, end = dt.datetime.fromisoformat(r["period_start"]), dt.datetime.fromisoformat(r["period_end"])
check("area cards lie inside the period",
      all(start <= dt.datetime.fromisoformat(c["happened_at"]) <= end for s in r["areas"] for c in s["cards"]))
check("'coming up' lies after the period, within 30 days, in date order",
      all(end < dt.datetime.fromisoformat(c["happened_at"]) <= end + dt.timedelta(days=rp.AHEAD_DAYS)
          for c in r["coming_up"])
      and [c["happened_at"] for c in r["coming_up"]] == sorted(c["happened_at"] for c in r["coming_up"]))
check("top developments: at most 8, at most 2 per area",
      len(r["top"]) <= rp.TOP and all(sum(c["category"] == k for c in r["top"]) <= 2 for k in rp.AREAS))
check("strategy items are risks or opportunities, at most 3 each",
      all(i["kind"] in ("risk", "opportunity") for i in r["strategy"]["items"])
      and all(sum(i["kind"] == k for i in r["strategy"]["items"]) <= 3 for k in ("risk", "opportunity")))
check("recommendation text carries no raw citation", all("[card:" not in x["action"] for x in r["recommendations"]))
check("Markdown has every section", all(h in r["markdown"] for h in (
    "## Top developments", "## Coming up", "## Risks and opportunities", "## Recommendations", "## By area",
    "## Blind spots", "## How to read this")))
check("the report says it used no model and no money", r["stats"]["cost_usd"] == 0
      and any("no model" in c for c in r["caveats"]))

# register: append-only, status by events
rid = conn.execute("SELECT id FROM recommendations ORDER BY id LIMIT 1").fetchone()
if rid:
    try:
        conn.execute("UPDATE recommendations SET action = 'x' WHERE id = %s", rid)
        check("recommendations are append-only", False)
    except psycopg.Error:
        check("recommendations are append-only", True)
    try:
        rp.mark(conn, rid[0], "maybe", "selftest")
        check("an unknown status is refused", False)
    except ValueError:
        check("an unknown status is refused", True)
stored = conn.execute("SELECT id FROM reports ORDER BY id DESC LIMIT 1").fetchone()
if stored:
    try:
        conn.execute("UPDATE reports SET title = 'x' WHERE id = %s", stored)
        check("a stored edition is frozen (append-only)", False)
    except psycopg.Error:
        check("a stored edition is frozen (append-only)", True)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
