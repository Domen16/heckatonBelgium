"""Self-check for the Newsletter agent: prompts, period, alert matching, tidying, the email, the schedule.
No model calls ($0). Uses the database (alert matching, schedule) inside a transaction that is rolled back.
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_newsletter
"""
import datetime as dt
import os
import sys

import psycopg

from . import newsletter as n

sys.stdout.reconfigure(encoding="utf-8")
UTC = dt.timezone.utc
results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


# ------------------------------------------------------------------ prompt -> question, keywords
start, end = dt.datetime(2026, 12, 2, 7, tzinfo=UTC), dt.datetime(2026, 12, 9, 7, tzinfo=UTC)
q = n.question_for("  Notify me about   new CREG decisions?  ", start, end)
check("question keeps the prompt", q.startswith("Notify me about new CREG decisions."), q)
check("question names the period", "from 2026-12-02 to 2026-12-09" in q, q)
kw = n.keywords("Please notify me about new CREG and ACER consultations this week")
check("keywords drop filler words", kw == ["creg", "acer", "consultations"], kw)
check("keywords join hyphenated names", "dayahead" in n.keywords("day-ahead prices"), n.keywords("day-ahead prices"))

# ------------------------------------------------------------------ tidy: list markers, "with citation", duplicates
cit = [{"type": "claim", "id": 1, "publisher": "Elia", "url": "https://x", "label": "c1"}]
raw = [{"text": "- Highest price 780 EUR/MWh, with citation [claim:1].", "citations": cit, "verification": None},
       {"text": "Highest price 780 EUR/MWh [claim:1].", "citations": cit, "verification": None},
       {"text": "Lowest price -1000 EUR/MWh [claim:2].", "citations": cit, "verification": None}]
t = n.tidy(raw)
check("tidy removes duplicates", len(t) == 2, [x["text"] for x in t])
check("tidy removes list markers and 'with citation'", t[0]["text"] == "Highest price 780 EUR/MWh [claim:1].", t[0]["text"])
check("plain drops the citation tags", n.plain(t[1]) == "Lowest price -1000 EUR/MWh.", n.plain(t[1]))
check("first_sentences keeps two", n._first_sentences("One. Two. Three.", 2) == "One. Two.")

# ------------------------------------------------------------------ the email
nl = {"id": 1, "title": "Ana's <letter>", "intro": "Hello & welcome", "cadence": "weekly"}
issue = {"period_from": start, "period_to": end, "sections": [
    {"title": "Prices", "prompt": "Tell me about prices", "empty": False, "removed": [],
     "sentences": [{**t[0], "verification": {"verdict": "supported", "reason": "", "model": "m"}}],
     "alerts": [{"change_id": 9, "rule": "negative_price", "severity": "major", "text": "Negative price -1000",
                 "title": None, "when": "", "matched": 2, "links": [{"label": "Elia", "url": "https://e", "title": None}]}]},
    {"title": "Regulation", "prompt": "CREG", "empty": True, "removed": [], "sentences": [], "alerts": []}]}
html = n.render_html(nl, issue)
check("email escapes the title", "Ana&#x27;s &lt;letter&gt;" in html, html[:400])
check("email shows the prompt", "You asked: Tell me about prices" in html)
check("email shows the checked sentence with its source link", "780 EUR/MWh" in html and 'href="https://x"' in html)
check("email shows the matching alert", "NEW THIS PERIOD" in html and "Negative price -1000" in html)
check("email says when a section is empty", n.NOTHING in html)
check("email has no citation tags left", "[claim:" not in html)

# ------------------------------------------------------------------ database: matching and schedule (rolled back)
conn = psycopg.connect(os.environ["DATABASE_URL"])
try:
    now = dt.datetime.now(UTC)
    week = now - dt.timedelta(days=7)
    al = n.matching_alerts(conn, "Tell me about the highest and lowest imbalance prices in Belgium", week, now)
    check("matching alerts are never source health or calm days",
          all(a["rule"] not in n.SKIP_RULES for a in al), [a["rule"] for a in al])
    check("matching alerts each carry at least two of the prompt's words", all(a["matched"] >= 2 for a in al),
          [a["matched"] for a in al])
    check("a prompt of only filler words matches nothing", n.matching_alerts(conn, "tell me about anything new", week, now) == [])

    # schedule: a weekly newsletter for Wednesdays 07:00 Brussels, and a daily one at 23:00. The agent may only
    # read newsletters, so the test uses temporary copies (they come first on the search path, gone at rollback).
    for tbl in ("newsletters", "newsletter_issues"):
        conn.execute(f"CREATE TEMP TABLE {tbl} (LIKE public.{tbl} INCLUDING DEFAULTS) ON COMMIT DROP")
    conn.execute("CREATE TEMP SEQUENCE nl_ids")
    conn.execute("ALTER TABLE pg_temp.newsletters ALTER COLUMN id SET DEFAULT nextval('nl_ids')")
    conn.execute("ALTER TABLE pg_temp.newsletter_issues ALTER COLUMN id SET DEFAULT nextval('nl_ids')")
    user = ("selftest",)
    if user:
        ids = []
        for cadence, hour, day in (("weekly", 7, 3), ("daily", 23, 1)):
            ids.append(conn.execute("""INSERT INTO newsletters (owner, title, cadence, send_hour, weekday, channel)
                                       VALUES (%s, 'selftest', %s, %s, %s, 'log') RETURNING id""",
                                    (user[0], cadence, hour, day)).fetchone()[0])
        wed_9 = dt.datetime(2026, 12, 9, 8, 30, tzinfo=UTC)     # Wednesday 09:30 Brussels
        wed_6 = dt.datetime(2026, 12, 9, 5, 30, tzinfo=UTC)     # Wednesday 06:30 Brussels
        thu_9 = dt.datetime(2026, 12, 10, 8, 30, tzinfo=UTC)
        due = lambda t: [x["id"] for x in n.due_list(conn, t) if x["id"] in ids]
        check("weekly is due after its hour on its day", due(wed_9) == [ids[0]], due(wed_9))
        check("weekly is not due before its hour", due(wed_6) == [], due(wed_6))
        check("weekly is not due on another day", ids[0] not in due(thu_9), due(thu_9))
        conn.execute("""INSERT INTO newsletter_issues (newsletter_id, owner, period_from, period_to, created_at,
                                                       trigger, title, sections, html, text_body)
                        VALUES (%s, %s, %s, %s, %s, 'schedule', 't', '[]', '', '')""",
                     (ids[0], user[0], wed_9 - dt.timedelta(days=7), wed_9, wed_9))
        check("weekly is not due twice the same day", due(wed_9 + dt.timedelta(hours=1)) == [],
              due(wed_9 + dt.timedelta(hours=1)))
        nl0 = {"id": ids[0], "cadence": "weekly"}
        f, _ = n.period(conn, nl0, wed_9 + dt.timedelta(days=7), "schedule")
        check("the next scheduled issue starts where the last one ended", f == wed_9, f)
        f, _ = n.period(conn, nl0, wed_9 + dt.timedelta(days=7), "manual")
        check("a preview always covers one whole cadence", f == wed_9, f)
finally:
    conn.rollback()
    conn.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
