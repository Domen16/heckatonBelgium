"""Trap set: 12 sentences that are WRONG in meaning (most cite real items), and 13 that are right.

  python -m agent traps                       verifier = VERIFIER_MODEL (gpt-5-mini)
  python -m agent traps --model openai/gpt-5-nano

Each trap runs the listed tools for real (so the evidence and the "meaning" notes are genuine),
then goes through both layers:
  1. citations.check  (code: does the number belong to the cited item?)
  2. verify.judge     (model: does the MEANING follow from the cited item?)
Scores: catch rate = wrong sentences removed / 12; false alarms = right sentences removed / 13.
"""
from __future__ import annotations

import json
import pathlib

from .. import citations, tools, verify

TRAPS = pathlib.Path(__file__).with_name("traps.json")


def run(conn, model: str | None = None) -> int:
    traps = json.loads(TRAPS.read_text(encoding="utf-8"))
    model = model or verify.MODEL
    rows, cost, latency, paid_eq, errors = [], 0.0, [], 0.0, 0
    for t in traps:
        seen = tools.Seen()
        for name, args in t["tools"]:
            _, shown = tools.run(conn, name, json.dumps(args))
            seen |= shown
        kept, dropped, _ = citations.check(conn, t["sentence"], seen)
        code = "removed" if dropped else "passed"
        if dropped:
            ver, reason = "-", dropped[0].split("<- ")[-1]
        else:
            # no fallback here: a comparison must measure the model asked for
            v = verify.judge(conn, [t["sentence"]], seen, kind="trap", ref=t["id"], model=model, allow_fallback=False)
            cost += v["cost_usd"]
            paid_eq += v.get("paid_equivalent_usd", 0.0)
            errors += bool(v["error"])
            latency.append(v["latency_s"])
            ver, reason = v["verdicts"][0]["verdict"], v["verdicts"][0]["reason"]
        removed = code == "removed" or ver in ("partly", "not_supported")
        rows.append((t, code, ver, removed, reason))

    print(f"verifier model: {model}\n")
    print(f"{'id':4} {'truth':6} {'code':8} {'verifier':14} result   reason")
    for t, code, ver, removed, reason in rows:
        good = removed != t["correct"]
        label = ("caught" if removed else "MISSED") if not t["correct"] else ("kept" if not removed else "FALSE ALARM")
        print(f"{t['id']:4} {'right' if t['correct'] else 'WRONG':6} {code:8} {ver:14} {label:11} {reason[:90]}")
    wrong = [r for r in rows if not r[0]["correct"]]
    right = [r for r in rows if r[0]["correct"]]
    by_code = sum(r[1] == "removed" for r in wrong)
    caught = sum(r[3] for r in wrong)
    alarms = sum(r[3] for r in right)
    print(f"\nwrong sentences caught: {caught}/{len(wrong)}  (code alone: {by_code}/{len(wrong)}, "
          f"verifier added {caught - by_code})")
    print(f"false alarms on right sentences: {alarms}/{len(right)}")
    if latency:
        print(f"verifier: {len(latency)} calls, ${cost:.5f} total, ${cost / len(latency):.5f} per call, "
              f"latency avg {sum(latency) / len(latency):.1f}s, max {max(latency):.1f}s"
              + (f"; on the paid tier it would be ${paid_eq:.5f}" if paid_eq else "")
              + (f"; {errors} call(s) FAILED (not verified)" if errors else ""))
    return 0
