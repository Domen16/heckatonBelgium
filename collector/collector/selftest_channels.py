"""Self-test of the delivery channels, rolled back (no data stays behind; only real HTTP to the webhook).

  python scripts/mock_teams.py      (in another window)
  docker compose run --rm -e TEAMS_WEBHOOK_URL=http://host.docker.internal:8765/webhook \
      --entrypoint python collector -m collector.selftest_channels

Adds two temporary instant watches (Ana on Teams for major graph facts, Bram on WhatsApp for major
price spikes), runs the normal delivery, shows what each channel did, then rolls everything back.
"""
from __future__ import annotations

import os

import psycopg

from . import watch


def main() -> int:
    ok = True
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:       # NOT autocommit: everything is rolled back
        try:
            conn.execute("""INSERT INTO watches (owner, name, rules, min_severity, channel, timing)
                            VALUES ('ana', 'TEST Teams: fines', '{graph_fact}', 'major', 'teams', 'instant'),
                                   ('bram', 'TEST WhatsApp: spikes', '{price_spike}', 'major', 'whatsapp', 'instant')""")
            first = conn.execute("SELECT coalesce(max(id), 0) FROM delivery_log").fetchone()[0]
            n = watch.deliver(conn)
            rows = conn.execute("""SELECT channel, owner, status, target, detail, payload IS NOT NULL
                                   FROM delivery_log WHERE id > %s ORDER BY id""", (first,)).fetchall()
            print(f"\n{n} notification(s), {len(rows)} delivery row(s):")
            for ch, owner, status, target, detail, has_payload in rows:
                print(f"  {ch:9} {owner:5} {status:10} {target:18} {detail}")
            teams = [r for r in rows if r[0] == "teams"]
            wa = [r for r in rows if r[0] == "whatsapp"]
            checks = {
                "Teams alert delivered (or skipped only because no URL is set)":
                    bool(teams) and all(r[2] in ("sent", "skipped") for r in teams),
                "WhatsApp alert simulated as an approved template":
                    bool(wa) and all(r[2] == "simulated" and "template" in r[4] for r in wa),
                "no secret webhook URL stored anywhere":
                    not conn.execute("""SELECT 1 FROM delivery_log WHERE id > %s AND
                                        (detail LIKE '%%://%%' OR target LIKE '%%://%%' OR payload::text ILIKE '%%sig=%%')""",
                                     (first,)).fetchone(),
            }
            for name, good in checks.items():
                print(f"{'PASS' if good else 'FAIL'}  {name}")
                ok &= good
        finally:
            conn.rollback()
            print("(rolled back: the test watches, notifications and log rows are gone)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
