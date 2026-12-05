"""Proves the revision path without leaving fake data behind.

Fetches a real day, pretends Elia then validated one quarter-hour and changed its
price, saves that "revised" fetch, shows what landed, then ROLLS BACK.
Run:  docker compose run --rm --entrypoint python collector -m collector.selftest_revision
"""
import copy
import datetime as dt

from . import elia, store

day = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=2)
url, records = elia.fetch_day("ods134", day)
revised = copy.deepcopy(records)
revised[40]["imbalanceprice"] = round(revised[40]["imbalanceprice"] + 10, 2)
revised[40]["qualitystatus"] = "Validated"

conn = store.connect()
conn.execute("SELECT 1")  # open an outer transaction, so save_fetch's becomes a savepoint
try:
    claims = [c for r in revised for c in elia.ods134_claims(r)]
    res = store.save_fetch(conn, url=url + "&selftest=1", publisher="Elia",
                           raw=store.canonical(revised), published_at=None, claims=claims)
    print(f"{day}: revised fetch -> {res['status']}, new claims {res['claims_new']} / {res['claims_seen']}")
    with conn.cursor() as cur:
        cur.execute("""SELECT id, predicate, value_num, qualifiers->>'quality_status', learned_at
                       FROM claims WHERE subject='BE imbalance' AND happened_at=%s
                         AND predicate IN ('imbalance_price','system_imbalance')
                       ORDER BY predicate, id""", (dt.datetime.fromisoformat(revised[40]["datetime"]),))
        print(f"history for {revised[40]['datetime']}:")
        for row in cur:
            print("  ", row[0], row[1], row[2], row[3], row[4].strftime("%H:%M:%S.%f"))
finally:
    conn.rollback()
    conn.close()
    print("rolled back, database unchanged")
