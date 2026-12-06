"""Evaluation: runs every question in questions.json through the REAL agent, scores it by code.

  python -m agent eval              run all (about $0.004)
  python -m agent eval --only idk   run questions whose id starts with 'idk'
  python -m agent eval --history    error rate of past runs

Scoring (no LLM judges the LLM):
  - expected facts must appear in the CHECKED answer (sentences the citation checker dropped
    don't count). Numbers are format-agnostic: 1.038,25 = 1,038.25; a minus sign must match.
  - the answer must carry a valid citation of an expected kind (claim / doc / source)
  - "don't know" questions must refuse, and must not use forbidden words (guessed causes)
  - digest questions build a real digest for that user and check what it includes and leaves out
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from psycopg.types.json import Jsonb

from .. import llm

QUESTIONS = Path(__file__).with_name("questions.json")
REFUSAL = re.compile(
    r"no (approved )?(data|document|information|source)|not (yet )?(available|collected|approved|in the (data|database))"
    r"|don.t know|could be verified|don.t have|do not have|cannot (find|answer)|could not find|couldn.t find|no .{0,40}(found|available)"
    r"|is not (an approved|approved|collected)|outside (the|my) data|only (have|covers?)", re.I)
NUMBERISH = re.compile(r"^-?[\d.,]+$")


def _norm(text: str) -> str:
    return text.replace("−", "-").replace("–", "-")


def _has_number(text: str, expected: str) -> bool:
    """'780.8' in '... 780.8 EUR/MWh'; '1038.25' in '1.038,25'; '-1000' needs its minus sign."""
    digits = re.sub(r"\D", "", expected)
    sep = r"[\s,.  ']?"
    pattern = r"(?<![\d.,])" + sep.join(digits) + r"(?![\d])"
    for m in re.finditer(pattern, text):
        neg = text[max(0, m.start() - 1):m.start()] == "-"
        if neg == expected.startswith("-"):
            return True
    return False


def _contains(text: str, expected: str) -> bool:
    if NUMBERISH.match(expected):
        return _has_number(text, expected)
    if re.search(r"\d", expected) and " " in expected:          # '12 billion'
        num, rest = expected.split(" ", 1)
        return bool(re.search(rf"(?<!\d){re.escape(num)}\s*{re.escape(rest)}", text, re.I))
    return expected.lower() in text.lower()


def score_answer(q: dict, r: dict) -> list[str]:
    text = _norm(r["answer"])
    reasons = []
    if q.get("refuse"):
        if not REFUSAL.search(text) and "No document in the database explains this" not in text:
            reasons.append("did not say it doesn't know")
    for e in q.get("expect", []):
        if not _contains(text, e):
            reasons.append(f"missing {e}")
    if q.get("cite") and not any(r["used"].get(k) for k in q["cite"]):
        reasons.append(f"no valid {'/'.join(q['cite'])} citation")
    for w in q.get("forbid", []):
        if re.search(rf"\b{re.escape(w)}\b", text, re.I):           # 'wind', not 'window'
            reasons.append(f"guessed a cause: '{w}'")
    if q.get("chart"):              # chart questions: the right chart was drawn, from approved points
        ch = next((b for b in r.get("blocks", []) if b["type"] == "chart"), None)
        if not ch:
            reasons.append("no chart drawn")
        else:
            for k, want in q["chart"].items():
                got = ch["spec"].get(k)
                if (sorted(got) != sorted(want)) if isinstance(want, list) else got != want:
                    reasons.append(f"chart {k} is {got}, expected {want}")
            pts = [p for v in ch["data"].values() for p in (v if isinstance(v, list) else
                                                             [x for d in v.values() for x in d])]
            if not pts or not all(p.get("claim_id") or p.get("min_claim_id") or p.get("claim_ids") is not None
                                  for p in pts):
                reasons.append("chart points without claim ids")
    return reasons


def score_digest(q: dict, d: dict) -> list[str]:
    text = _norm(d["markdown"].split("## Sources")[0])           # judge the page, not the sources list
    reasons = [f"missing {e}" for e in q.get("expect", []) if not _contains(text, e)]
    reasons += [f"should leave out {n}" for n in q.get("forbid_numbers", []) if _has_number(text, n)]
    return reasons


def _bubble(conn, name: str) -> int | None:
    from ..graph import norm
    row = conn.execute("""SELECT canonical_entity(entity_id) FROM entity_aliases WHERE alias_norm = %s LIMIT 1""",
                       (norm(name),)).fetchone()
    return row[0] if row else None


def score_graph(conn, q: dict) -> tuple[list[str], str]:
    """Graph questions are answered by the graph itself (graph_lines: verified, approved, merged)."""
    c, reasons, found = q["check"], [], []
    if "line" in c:
        s = _bubble(conn, c["line"]["subject"])
        rows = conn.execute("""SELECT o.name, g.quote, g.verdict FROM graph_lines g JOIN entities o ON o.id = g.object_cid
                               WHERE g.subject_cid = %s AND g.predicate = %s AND o.name ILIKE %s""",
                            (s, c["line"]["predicate"], f"%{c['line']['object_like']}%")).fetchall()
        found += [f"{c['line']['subject']} {c['line']['predicate']} {o}: \"{qt[:80]}\"" for o, qt, _ in rows]
        if not rows:
            reasons.append(f"no verified line {c['line']}")
    if "documents_about" in c:
        p = _bubble(conn, c["documents_about"])
        rows = conn.execute("""SELECT d.name FROM graph_lines g JOIN entities d ON d.id = g.subject_cid
                               WHERE g.predicate = 'about_product' AND g.object_cid = %s AND d.kind = 'document'""",
                            (p,)).fetchall()
        found += [r[0] for r in rows]
        if len(rows) < c.get("min", 1):
            reasons.append(f"only {len(rows)} document(s) about {c['documents_about']}")
    if "same_bubble" in c:
        ids = {_bubble(conn, n) for n in c["same_bubble"]}
        found.append(f"bubbles: {ids}")
        if len(ids) != 1 or None in ids:
            reasons.append(f"{c['same_bubble']} are not one bubble")
    if "event_like" in c:
        rows = conn.execute("""
            SELECT e.name,
                   EXISTS (SELECT 1 FROM graph_lines g WHERE g.subject_cid = e.id AND g.predicate = 'about_product'
                           AND g.object_cid = %s),
                   EXISTS (SELECT 1 FROM graph_lines g WHERE g.object_cid = e.id AND g.predicate = 'publishes'
                           AND g.subject_cid = %s)
            FROM entities e WHERE e.kind = 'event' AND e.name LIKE %s""",
            (_bubble(conn, c["about_product"]), _bubble(conn, c["reported_by"]), f"%{c['event_like']}%")).fetchall()
        found += [r[0] for r in rows]
        if not rows or not rows[0][1] or not rows[0][2]:
            reasons.append("event missing, or not linked to its product and reporter")
    if c.get("integrity"):
        from ..citations import _norm
        rows = conn.execute("""SELECT g.id, g.quote, ch.text, s.title, s.url, g.learned_at, g.verdict, g.verifier_model
                               FROM graph_lines g LEFT JOIN approved_chunks ch ON ch.id = g.chunk_id
                               LEFT JOIN approved_sources s ON s.id = g.source_id
                               WHERE g.origin = 'extracted'""").fetchall()
        bad = [r[0] for r in rows if not r[2] or _norm(r[1]) not in _norm(f"{r[3]} {r[2]}") or not r[4]
               or not r[5] or r[6] != "supported" or not r[7]]
        found.append(f"{len(rows)} extracted lines checked")
        if bad or not rows:
            reasons.append(f"{len(bad)} line(s) without a real quote, source, date or verdict: {bad[:5]}")
    if c.get("no_value_bubbles"):
        from ..resolver import is_value
        names = [n for (n,) in conn.execute("""SELECT DISTINCT e.name FROM graph_lines g JOIN entities e
                                                ON e.id IN (g.subject_cid, g.object_cid)""")]
        vals = [n for n in names if is_value(n)]
        found.append(f"{len(names)} visible bubbles")
        if vals:
            reasons.append(f"value bubbles visible: {vals[:5]}")
    return reasons, "; ".join(found)[:2000]


def run(conn, only: str | None, verify_on: bool = True) -> int:
    """verify_on=False (--no-verify) runs the same questions without the verifier model, to compare."""
    import os
    import time
    from .. import brief, verify
    from ..__main__ import Refused, answer
    os.environ["VERIFY"] = "on" if verify_on else "off"     # read by answer() and brief.build() at call time
    timing: dict = {"answer": [], "digest": []}
    vstats: dict = {"answer": [], "digest": []}     # (verifier cost, sentences the verifier removed)
    qs = [q for q in json.loads(QUESTIONS.read_text(encoding="utf-8")) if not only or q["id"].startswith(only)]
    waiting = []    # questions whose source is not approved (no approved data from it yet): skipped, not counted
    for q in qs:
        if q.get("needs_source") and not conn.execute(
                "SELECT 1 FROM approved_sources WHERE registry_id = %s LIMIT 1", (q["needs_source"],)).fetchone():
            waiting.append(q)
            print(f"SKIP  {q['id']:7} waits for source {q['needs_source']} to be approved: {q['question'][:60]}")
    qs = [q for q in qs if q not in waiting]
    results, total_cost = [], 0.0
    for q in qs:
        t0 = time.monotonic()
        try:
            if q["kind"] == "graph":                       # scored by code against the graph, $0
                reasons, ans = score_graph(conn, q)
                dropped, cost = [], 0.0
                total_cost += 0.0
                results.append((q, ans, reasons, dropped, cost))
                print(f"{'PASS' if not reasons else 'FAIL'}  {q['id']:7} {q['question'][:70]}")
                if reasons:
                    print(f"        why: {'; '.join(reasons)}")
                continue
            if q["kind"] == "digest":
                d = brief.build(conn, q["user"], None, "all")
                reasons, ans, dropped, cost = score_digest(q, d), d["markdown"], d["dropped"], d["cost_usd"]
            else:
                r = answer(conn, q["question"])
                reasons, ans, dropped, cost = score_answer(q, r), r["answer"], r["dropped"], r["cost_usd"]
        except Refused as e:
            print(f"stopped: {e}")
            return e.code
        kind = "digest" if q["kind"] == "digest" else "answer"
        timing[kind].append(time.monotonic() - t0)
        info = d if q["kind"] == "digest" else r
        vstats[kind].append((info.get("verifier_cost_usd", 0.0),
                             sum("<- verifier:" in x for x in dropped)))
        total_cost += cost
        results.append((q, ans, reasons, dropped, cost))
        flag = "PASS" if not reasons else "FAIL"
        print(f"{flag}  {q['id']:7} {q['question'][:70]}")
        if reasons:
            print(f"        why: {'; '.join(reasons)}")
            print(f"        answer: {ans.splitlines()[0][:160] if ans else '(empty)'}")

    passed = sum(1 for *_, reasons, _d, _c in results if not reasons)
    kinds: dict = {}
    for q, _a, reasons, *_ in results:
        k = kinds.setdefault(q["kind"], [0, 0])
        k[0] += not reasons
        k[1] += 1
    rate = 1 - passed / len(results) if results else 0
    run_id = conn.execute("""INSERT INTO eval_runs (model, questions, passed, error_rate, cost_usd, by_kind)
                             VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
                          (llm.MODEL + (f" + verifier {verify.MODEL}" if verify_on else " (no verifier)"),
                           len(results), passed, round(rate, 4), total_cost, Jsonb(kinds))).fetchone()[0]
    for q, ans, reasons, dropped, cost in results:
        conn.execute("""INSERT INTO eval_results (run_id, qid, kind, question, answer, passed, reasons, dropped, cost_usd)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (run_id, q["id"], q["kind"], q["question"], ans, not reasons, reasons, Jsonb(dropped), cost))
    print(f"\nRUN {run_id}: {passed}/{len(results)} passed, error rate {rate:.0%}, cost ${total_cost:.6f}")
    for k, (p, t) in kinds.items():
        print(f"  {k:10} {p}/{t}")
    print("verifier " + ("ON, " + verify.MODEL if verify_on else "OFF"))
    for k in ("answer", "digest"):
        if timing[k]:
            n = len(timing[k])
            print(f"  per {k}: avg {sum(timing[k]) / n:.1f}s (max {max(timing[k]):.1f}s), "
                  f"verifier ${sum(c for c, _ in vstats[k]) / n:.6f}, "
                  f"verifier removed {sum(x for _, x in vstats[k])} sentence(s) in {n} {k}s")
    return 0


def history(conn) -> int:
    print("run  when              model                                                       passed  error rate  cost")
    for i, at, model, n, p, rate, cost in conn.execute(
            "SELECT id, at, model, questions, passed, error_rate, cost_usd FROM eval_runs ORDER BY id"):
        print(f"{i:<4} {at:%Y-%m-%d %H:%M}  {model:58}  {p:>2}/{n:<3}   {float(rate):>6.0%}     ${cost:.6f}")
    return 0
