"""Proves the revision and validation rules on real data, then rolls everything back.

  python -m collector.selftest_detect

Elia hasn't revised anything in our 5 days of data, so we pretend it did: inside one
transaction we add (1) a claim with a different value for an already-published
quarter-hour, and (2) one with the same value but status 'Validated'. Then we run the
rules and roll back, so nothing stays in the database.
"""
from __future__ import annotations

import datetime as dt

from . import detect, store


def main() -> int:
    with store.connect() as conn:
        cid, subj, pred, hap, val, unit, sid, q = conn.execute("""
            SELECT id, subject, predicate, happened_at, value_num, unit, source_id, qualifiers->>'quality_status'
            FROM approved_claims WHERE predicate = 'imbalance_price' AND happened_at = '2026-12-03 14:15+00'
            ORDER BY learned_at DESC LIMIT 1""").fetchone()
        print(f"real claim {cid}: {pred} {hap:%Y-%m-%d %H:%M} = {val} ({q})")
        later = dt.datetime.now(dt.timezone.utc)
        ins = """INSERT INTO claims (subject, predicate, object_value, value_num, unit, source_id, happened_at,
                                     published_at, learned_at, qualifiers)
                 VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)"""
        # 1) a revision: 780.8 -> 765.2, published 'tomorrow'
        conn.execute(ins, (subj, pred, "765.2", 765.2, unit, sid, hap, later, later,
                           '{"dataset":"ods134","quality_status":"NotValidated"}'))
        # 2) a validation on another quarter-hour: same value, new status
        cid2, hap2, val2 = conn.execute("""SELECT id, happened_at, value_num FROM approved_claims
            WHERE predicate='imbalance_price' AND happened_at = '2026-12-04 04:45+00'""").fetchone()
        conn.execute(ins, (subj, pred, str(val2), val2, unit, sid, hap2, later, later,
                           '{"dataset":"ods134","quality_status":"Validated"}'))

        found = detect.revision(conn, {}) + detect.validation(conn, {})
        for c in found:
            print(f"  [{c.severity}] {c.rule}: {c.summary}   cites claims {c.claim_ids}")
        conn.rollback()                                  # nothing stays
        left = conn.execute("SELECT count(*) FROM claims WHERE learned_at >= %s", (later,)).fetchone()[0]
    ok = {c.rule for c in found} == {"revision", "validation"} and left == 0
    print("PASS" if ok else "FAIL", f"(test claims left in database: {left})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
