"""Self-check for the Companies agent: names, the sentence picker, and what is visible. No model calls ($0).
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_companies
"""
import os

import psycopg

from . import positions as po

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


# names and the sentence picker
pat = po.name_pattern(["Eustream", "APG"])
check("'Eustream proposes ...' is picked",
      po.acting_sentences("Eustream proposes to use a wide set of tariffs. The sky is blue.", pat)
      == ["Eustream proposes to use a wide set of tariffs."], po.acting_sentences("Eustream proposes x.", pat))
check("'than Eustream had proposed' is picked",
      len(po.acting_sentences("URSO approved lower tariffs than Eustream had proposed, from May.", pat)) == 1)
check("a regulator acting on the company is not picked",
      po.acting_sentences("ACER finds the Eustream proposal not aligned with EU rules.", pat) == [])
check("'Eustream, the Slovak TSO, requests ...' is picked",
      len(po.acting_sentences("Eustream, the Slovak TSO, requests a derogation.", pat)) == 1)
check("acronym APG matches only in capitals", not pat.search("the apg value") and bool(pat.search("APG argues")))
check("no name, no sentence", po.acting_sentences("Eustream proposes x.", None) == [])
check("a person-like statement is caught", bool(po.PERSON.search("Mr Smith, CEO of Eustream, says")))

# what is visible
rows = conn.execute("""SELECT p.id, p.quote, p.topic_key, p.verdict, s.title, c.text
                       FROM approved_company_positions p JOIN approved_sources s ON s.id = p.source_id
                       LEFT JOIN approved_chunks c ON c.id = p.chunk_id""").fetchall()
from .citations import _norm  # noqa: E402
check(f"{len(rows)} visible positions, each with its quote in the document",
      all(_norm(q) in _norm(f"{t} {x or ''}") for _, q, _, _, t, x in rows),
      [r[0] for r in rows if _norm(r[1]) not in _norm(f"{r[4]} {r[5] or ''}")])
check("each visible position has a topic from the Topics table",
      all(k for _, _, k, _, _, _ in rows) and not conn.execute(
          "SELECT 1 FROM approved_company_positions WHERE topic_key NOT IN (SELECT key FROM topics)").fetchone())
check("only supported positions are visible", all(v == "supported" for _, _, _, v, _, _ in rows))
hidden = conn.execute("""SELECT count(*) FROM positions p WHERE p.verdict <> 'supported'
                         AND p.id IN (SELECT id FROM approved_company_positions)""").fetchone()[0]
check("rejected and made-up quotes stay hidden", hidden == 0, hidden)
eu = conn.execute("SELECT id FROM companies WHERE name = 'Eustream'").fetchone()
if eu:
    tl = po.timeline(conn, eu[0])
    check(f"Eustream timeline: {len(tl)} items, dated and sourced",
          tl and all(i["date"] for i in tl) and all(i["url"] or i["ref"].startswith("change:") for i in tl), tl[:2])
    g = po.by_topic(conn, eu[0])
    check("Eustream grouped: tariffs, latest stance asks_for, not a change (same day, neutral is no stance)",
          any(x["topic_key"] == "tariffs" and x["latest_stance"] == "asks_for" and not x["changed"] for x in g), g)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
