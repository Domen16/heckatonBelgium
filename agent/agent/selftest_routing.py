"""Self-check for Ask routing and the code fixes. Rules only, no model calls ($0).
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_routing
"""
import json
import os
from pathlib import Path

import psycopg

from . import fixes, router, tools

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


names = router._company_names(conn)


def tools_of(q):
    intents, _ = router.by_rules(q, names)
    return router.tools_for(intents[:router.MAX_INTENTS]), intents


cases = [
    ("What was the highest imbalance price on 3 December 2026, and at what time?", "top_values"),
    ("What was the median imbalance price on 4 December 2026, and the 95th percentile?", "market_stats"),
    ("Show me a chart of the imbalance price on 3 December.", "make_chart"),
    ("What deadlines are coming up on flexibility?", "topic_timeline"),
    ("What does Eustream propose for its gas transmission tariffs?", "company_positions"),
    ("Who was fined under REMIT, by whom, and how much?", "graph_lookup"),
    ("Why did the imbalance price spike on 3 December 2026?", "search_documents"),
    ("What was the imbalance price on 3 December 2026 at 14:15 UTC?", "value_at"),
    ("Which forced outages were active in Belgium on 6 December 2026?", "outages_active"),
    ("Why did the Belgian day-ahead price jump on 7 December 2026?", "gridintel_analyses"),
    ("What did Grid Intel's agents conclude about wind this week?", "gridintel_analyses"),
    ("Does the Doel 4 restart already show in the data?", "gridintel_analyses"),
]
for q, want in cases:
    t, i = tools_of(q)
    check(f"{want:18} <- {q[:60]}", want in t and len(t) <= 6, (i, t))
# Rulebook / procedure questions: the network-code text first, not graph facts (source 103: EB GL, SO GL, NC ER)
for q in ("What must a TSO do when frequency deviates outside the normal range and the system enters the alert "
          "or emergency state?",
          "What does the EB GL say about the activation of mFRR?",
          "What do we do if the system enters the blackout state?",
          "Which obligations does a BSP have under the terms and conditions?"):
    t, i = tools_of(q)
    check(f"rulebook question -> search_documents first <- {q[:50]}", t[:1] == ["search_documents"], (i, t))
t, i = tools_of("Why did the imbalance price spike on 3 December 2026?")
check("'why ... spike' routes to documents, not to extremes", "top_values" not in t, (i, t))
out, _ = tools.run(conn, "gridintel_analyses", '{"series": "price", "limit": 3}')
check("gridintel_analyses runs on the approved views (market_agent login)", '"rows"' in out, out[:200])
check("search_documents is always there", all("search_documents" in tools_of(q)[0] for q, _ in cases))
check("other country -> a note to refuse", bool(router.ELSEWHERE.search("What was the German day-ahead price?")))

qs = json.loads(Path(__file__).with_name("evals").joinpath("questions.json").read_text(encoding="utf-8"))
n_rules = sum(1 for q in qs if 0 < len(router.by_rules(q["question"], names)[0]) <= router.MAX_INTENTS)
sizes = [len(tools_of(q["question"])[0]) for q in qs]
print(f"      eval questions routed by rules: {n_rules}/{len(qs)}; tools per question: avg "
      f"{sum(sizes) / len(sizes):.1f}, max {max(sizes)} (was {len(tools.SCHEMAS) + 1} for every question)")
check("most eval questions are routed by rules alone", n_rules >= len(qs) * 0.8, n_rules)

# The 3 December case: the model said 286.082 at 23:45 was the highest (claim 769); the true highest is 780.8.
wrong = conn.execute("""SELECT id, value_num FROM approved_claims WHERE predicate = 'imbalance_price'
                        AND happened_at = '2026-12-03 23:45+00' ORDER BY learned_at DESC LIMIT 1""").fetchone()
top = conn.execute("""SELECT max(value_num) FROM approved_claims WHERE predicate = 'imbalance_price'
                      AND happened_at >= '2026-12-03' AND happened_at < '2026-12-04'""").fetchone()[0]
seen = tools.Seen({wrong[0]})
q = "What was the highest imbalance price on 3 December 2026, and at what time?"
text, dropped, fx = fixes.check_extremes(
    conn, f"The highest imbalance price on 3 December 2026 was {wrong[1]:g} EUR/MWh at 23:45 UTC [claim:{wrong[0]}].",
    q, seen)
check(f"a wrong 'highest' ({wrong[1]:g}) is corrected to the true one ({top:g})",
      f"{float(top):g}" in text and fx and fx[0]["fix"] == "extreme_corrected" and dropped, (text, fx))
right = [c for c in seen.claims if c != wrong[0]]
text2, d2, fx2 = fixes.check_extremes(conn, text, q, seen)
check("the corrected sentence passes the same check", text2 == text and not fx2, (text2, fx2))
_, _, fx3 = fixes.check_extremes(conn, f"The second highest was {wrong[1]:g} [claim:{wrong[0]}].", q, seen)
check("'second highest' is not checked as the extreme", not fx3, fx3)
_, _, fx4 = fixes.check_extremes(conn, f"At 23:45 the price was {wrong[1]:g} [claim:{wrong[0]}].", q, seen)
check("a sentence without highest/lowest is left alone", not fx4, fx4)

import datetime as _dt  # noqa: E402
for qq, want in [("highest price on 1 December 2026?", ("2026-12-01", "2026-12-01")),
                 ("highest price on December 3, 2026?", ("2026-12-03", "2026-12-03")),
                 ("between 30 November and 4 December 2026", ("2026-11-30", "2026-12-04")),
                 ("peak on 2026-12-02", ("2026-12-02", "2026-12-02"))]:
    got = tuple(str(d) for d in fixes._period(qq, _dt.date(2026, 12, 9)))
    check(f"period of '{qq}' is {want[0]}..{want[1]}", got == want, got)

def claim_of(pred, at):
    return conn.execute("""SELECT id FROM approved_claims WHERE predicate = %s AND happened_at = %s
                           ORDER BY learned_at DESC LIMIT 1""", (pred, at)).fetchone()[0]


mx, mn = claim_of("system_imbalance", "2026-12-03 02:45+00"), claim_of("system_imbalance", "2026-12-03 06:45+00")
s3 = tools.Seen({mx, mn})
_, _, fx5 = fixes.check_extremes(conn, "The system imbalance peaked at 196.229 MW at 02:45 UTC and showed a deficit "
                                       f"of -330.124 MW at 06:45 UTC [claim:{mx}][claim:{mn}].",
                                 "Chart the imbalance price together with the system imbalance on 3 December.", s3)
check("a true peak plus another value in one sentence is kept", not fx5, fx5)
t, i = router.by_rules("What did CREG decide on the capacity mechanism (CRM) in 2023, and when?", names,
                       router._topic_words(conn))
check("'what did CREG decide on the CRM' also gets the topic timeline", "topic" in t, (t, i))

# The median case: stats numbers cited as claims get their stats-row citation.
s = tools.Seen(stat_cites={311.1: "[source:4] [source:70]", 447.52: "[source:4] [source:70]"})
t, fx = fixes.repair_stat_citations("The median imbalance price on 4 December 2026 was 311.1 EUR/MWh [claim:849].", s)
check("median cited as a claim -> the stats row's source citation",
      "[source:4] [source:70]" in t and "claim" not in t and fx, t)
t, fx = fixes.repair_stat_citations("The 95th percentile was 447.52 EUR/MWh [claim:???].", s)
check("percentile with a made-up id -> the stats row's citation", "[source:4]" in t and fx, t)
t, fx = fixes.repair_stat_citations("The lowest price was -1000 EUR/MWh at 04:45 UTC [claim:849].", s)
check("a real min/max claim citation is left alone", not fx and "[claim:849]" in t, t)

# flagged extremes: an answer about an unusual day keeps the extreme the Markets agent flagged (code, after verifier)
FD = {"series": "imbalance_price", "day": "2026-12-04", "unit": "EUR/MWh", "flags": ["low_anomaly"], "min": -1000.0,
      "min_at": "2026-12-04T04:45:00+00:00", "min_claim_id": 1, "max": 450.2, "max_at": "2026-12-04T18:00:00+00:00",
      "max_claim_id": 2}
sf = tools.Seen(flagged_days=[FD])
out, fx, u = fixes.add_flagged_extremes("A volatile day [claim:2].", "Was 4 December 2026 an unusual day?", sf)
check("unusual day: the flagged low (-1,000) is added with its claim when the answer leaves it out",
      "-1,000" in out and "[claim:1]" in out and u["claim"] == {1} and fx, out)
check("unusual day: nothing added when the answer already has the flagged extreme",
      fixes.add_flagged_extremes("Lowest -1,000 EUR/MWh [claim:1].", "Was 4 December 2026 unusual?", sf)[1] == [])
check("not about an unusual day -> nothing added",
      fixes.add_flagged_extremes("x", "What was the median on 4 December 2026?", sf)[1] == [])

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
