"""Proves the resolver review rules in ONE transaction that is rolled back (nothing is kept).

  docker compose run --rm --entrypoint python agent -m agent.selftest_resolver
"""
import os, psycopg
from agent import resolver
conn = psycopg.connect(os.environ['DATABASE_URL'])          # NOT autocommit: everything below is rolled back
q = lambda: [r[0] for r in conn.execute("SELECT id FROM resolver_queue ORDER BY id")]
print("queue before:", q())
print("-- bram (proposer) tries to accept #1:"); resolver.decide(conn, 1, "accept", "bram", "test")
print("-- ana (approver) accepts #1:"); resolver.decide(conn, 1, "accept", "ana", "same series, test")
a, b = conn.execute("SELECT entity_a, entity_b FROM resolver_proposals WHERE id = 1").fetchone()
print("canonical of A is now B:", conn.execute("SELECT canonical_entity(%s) = %s", (a, b)).fetchone()[0])
mid = conn.execute("SELECT max(id) FROM entity_merges WHERE proposal_id = 1").fetchone()[0]
print("-- ana undoes that merge:"); resolver.undo(conn, mid, "ana", "test undo")
print("A separate again:", conn.execute("SELECT canonical_entity(%s) = %s", (a, a)).fetchone()[0])
print("-- ana rejects #2:"); resolver.decide(conn, 2, "reject", "ana", "a person is not the company, test")
print("-- agent tries a review merge itself:")
try:
    with resolver._with_actor(conn, "resolver-agent"):
        conn.execute("INSERT INTO entity_merges (actor, action, from_id, into_id, method, reason) VALUES ('resolver-agent','merge',%s,%s,'review','x')", (a, b))
except Exception as e:
    print("REFUSED:", e.diag.message_primary)
print("-- delete a merge row:")
try:
    with conn.transaction():
        conn.execute("DELETE FROM entity_merges")
except Exception as e:
    print("REFUSED:", e.diag.message_primary)
print("queue during test:", q())
conn.rollback()
print("rolled back; queue after:", q())
