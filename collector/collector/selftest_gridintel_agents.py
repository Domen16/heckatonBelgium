"""Self-check for Grid Intel's specialist agents in market-radar (adapter grid_intel_agents, rule gridintel_analysis).
No network, no writes, $0. Uses a made-up sample shaped like Grid Intel's GET /api/investigations.
Run: docker compose run --rm --entrypoint python collector -m collector.selftest_gridintel_agents
"""
import datetime as dt
import json
import os
from pathlib import Path

import psycopg

from . import collect, detect, gridintel

results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


UTC = dt.timezone.utc
items = json.loads(Path(__file__).with_name("fixtures").joinpath("gridintel_investigations_sample.json")
                   .read_text(encoding="utf-8"))["items"]
SRC = {"id": 0, "config": {"adapter": "grid_intel_agents", "base_url": "http://gridintel-api:8000",
                           "public_url": "http://localhost:8080", "days": 30}}

claims = gridintel.analysis_claims(items, SRC)
by = {c["qualifiers"]["investigation_id"]: c for c in claims}
check("a conclusion whose numbers failed Grid Intel's check is not taken", 42 not in by, sorted(by))
check("change and news conclusions are both taken", set(by) == {41, 43}, sorted(by))
c = by[41]
check("change: one subject per finding, predicate gridintel_analysis, dated on the peak day",
      c["subject"] == "Grid Intel analysis change 9001" and c["predicate"] == "gridintel_analysis"
      and c["happened_at"] == dt.datetime(2026, 12, 7, tzinfo=UTC), (c["subject"], c["happened_at"]))
check("Grid Intel's evidence markers [1] / [1, 2] are removed (they are not our citations)",
      "[" not in " ".join([c["object_value"], c["qualifiers"]["what_happened"], *c["qualifiers"]["watch_next"],
                           *(x["support"] for x in c["qualifiers"]["causes"])]),
      c["qualifiers"]["what_happened"])
check("the claim says it is model-written, by which model, with which confidence",
      c["qualifiers"]["generated_by"].startswith("Grid Intel specialist agents") and c["qualifiers"]["model"]
      and c["qualifiers"]["confidence"] == "medium", c["qualifiers"])
check("value = rarity (1 in N days); link opens the story in Grid Intel's pipeline",
      c["value_num"] == 120.0 and c["qualifiers"]["link"] == "http://localhost:8080/admin/pipeline?story=77",
      (c["value_num"], c["qualifiers"]["link"]))
check("a newer investigation of the same subject is a new version (quality_status carries the investigation id)",
      c["qualifiers"]["quality_status"] == "investigation 41")
n = by[43]
check("news: one subject per news item, dated when published, impact kept, link to the news trace",
      n["subject"] == "Grid Intel analysis news 5150" and n["happened_at"] == dt.datetime(2026, 12, 7, 8, tzinfo=UTC)
      and n["qualifiers"]["impact"] == "already visible"
      and n["qualifiers"]["link"] == "http://localhost:8080/admin/pipeline?view=news&item=312", n["qualifiers"])
check("kinds: ['change'] leaves news out",
      [x["qualifiers"]["kind"] for x in gridintel.analysis_claims(items, {**SRC, "config": {**SRC["config"],
                                                                                          "kinds": ["change"]}})]
      == ["change"])
check("require_checks_ok: false also takes the unchecked one",
      len(gridintel.analysis_claims(items, {**SRC, "config": {**SRC["config"], "require_checks_ok": False}})) == 3)
check("the collector knows the adapter", "grid_intel_agents" in collect.CUSTOM)


class FakeConn:
    """Returns the rows the rule's query would read from approved_claims."""
    def __init__(self, rows):
        self.rows = rows

    def execute(self, *_):
        return iter(self.rows)


rows = [(i, 1, cl["value_num"], cl["happened_at"], cl["qualifiers"]) for i, cl in enumerate(claims, 1)]
P = {"min_every_days": 30, "min_confidence": "medium", "max_age_days": 3650, "kinds": ["change", "news"]}
ch = detect.gridintel_analysis(FakeConn(rows), P)
check("rule: both conclusions become notable alerts", [x.severity for x in ch] == ["notable", "notable"], ch)
a = ch[0]
check("rule: the summary says whose reading it is and that it is not a measurement",
      "Grid Intel's agents" in a.summary and "not a measurement" in a.summary and "Low wind output" in a.summary,
      a.summary)
check("rule: dedup per finding, BE region from the series id, link kept",
      a.dedup_key == "gridintel_analysis:change:9001" and a.regions == ["BE"]
      and a.baseline["link"].endswith("story=77"), (a.dedup_key, a.regions, a.baseline))
check("rule: a change more common than 1 in min_every_days days is not raised",
      [x.rule for x in detect.gridintel_analysis(FakeConn(rows), {**P, "min_every_days": 365})]
      == ["gridintel_analysis"])
check("rule: below min_confidence nothing is raised",
      [x.title for x in detect.gridintel_analysis(FakeConn(rows), {**P, "min_confidence": "high"})]
      == [by[43]["qualifiers"]["headline"]])
none_seen = [(1, 1, None, n["happened_at"], {**n["qualifiers"], "impact": "none visible"})]
check("rule: news with no visible or expected effect is not raised",
      detect.gridintel_analysis(FakeConn(none_seen), P) == [])

if os.environ.get("DATABASE_URL"):
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        r = conn.execute("SELECT params FROM change_rules WHERE name = 'gridintel_analysis'").fetchone()
        check("rule gridintel_analysis is registered (migration 50)", r is not None and r[0]["min_every_days"] == 30, r)
        check("the rule reads only approved claims and runs on the live database",
              isinstance(detect.gridintel_analysis(conn, P), list))

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
